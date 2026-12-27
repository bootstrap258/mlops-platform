# Video Segment Planner

A study guide for the **video-ingestion segment-planner worker** in the MLOps platform.

This document explains the implementation in this directory: how upload-completed events become processing jobs, how the worker claims jobs using database leases, how FFmpeg produces physical video segments progressively, and how each durable segment is recorded and emitted through the transactional outbox.

> **Implementation scope:** This README is based on the supplied `segment-planner-source.zip` (`planner/*.py`, `Dockerfile`, and `requirements.txt`). The central outbox publisher, FastAPI upload service, database migrations, and project Docker Compose file live elsewhere in the repository. Their interactions are described as external contracts where relevant; their source code was not included in the archive.

---

## 1. What this worker does

The segment planner is a long-running service with two concurrent responsibilities:

1. **Kafka upload-event consumer:** receives `video.upload.completed`, validates the event, and creates one processing job for the uploaded video.
2. **Segmentation worker loop:** polls PostgreSQL for claimable jobs, downloads the original video from RustFS, probes its metadata, runs FFmpeg, and persists each completed physical segment.

The planner does **not** publish directly to Kafka. When a segment is ready, it writes a `video.segment.ready` event into PostgreSQL's `outbox_events` table in the same transaction as the segment and artifact records. The separate central outbox publisher later publishes that event to Kafka.

### High-level flow

```mermaid
flowchart TD
    A[Browser upload] --> B[FastAPI finalizes upload]
    B --> C[(PostgreSQL: video + upload outbox event)]
    C --> D[Central outbox publisher]
    D --> E{{Kafka: video.upload.completed}}
    E --> F[Segment planner consumer]
    F --> G[(PostgreSQL: processing_jobs)]
    G --> H[Segmentation worker polls DB]
    H --> I[Download original from RustFS]
    I --> J[FFprobe metadata]
    J --> K[FFmpeg segment muxer]
    K --> L[Closed segment + CSV manifest row]
    L --> M[Upload segment to RustFS]
    M --> N[HEAD object size verification]
    N --> O[(One PostgreSQL transaction)]
    O --> P[processing_segments row]
    O --> Q[video_artifacts row]
    O --> R[outbox_events row]
    R --> S[Central outbox publisher]
    S --> T{{Kafka: video.segment.ready}}
```

The key boundary is **segment durability**: a `video.segment.ready` event is created only after the segment object has been uploaded and the database transaction has recorded the segment and artifact.

---

## 2. Responsibilities and non-responsibilities

### The planner owns

- Consuming `video.upload.completed`.
- Validating the upload event envelope and checking it against the `videos` row.
- Creating one `processing_jobs` row per video.
- Claiming jobs using PostgreSQL row locks and time-limited leases.
- Downloading the original video from RustFS.
- Reading source metadata with FFprobe.
- Splitting the source into physical MP4 segment files with FFmpeg.
- Watching FFmpeg's CSV manifest so closed segments can be handled before the full input finishes.
- Uploading segment files to RustFS.
- Recording segment metadata, artifact metadata, and `video.segment.ready` outbox events transactionally.
- Marking segmentation complete only after reconciling the final segment count.

### The planner does not own

- Browser multipart upload.
- Upload-session completion and creation of the original upload outbox event.
- Publishing outbox rows to Kafka.
- Consuming `video.segment.ready`.
- Extracting frames from segments or running downstream ML inference.
- Creating or migrating the database schema.

Those responsibilities belong to other services or later pipeline stages.

---

## 3. Kafka event contracts

The event envelope used by the planner has these common fields:

| Field | Meaning |
|---|---|
| `event_id` | Unique identifier for this event. |
| `event_type` | Event name; the publisher uses this as the Kafka topic name. |
| `event_version` | Contract version. The current validator accepts version `1`. |
| `aggregate_type` | Type of entity the event concerns. |
| `aggregate_id` | Identifier of that aggregate. |
| `occurred_at` | Event creation timestamp. |
| `data` | Event-specific fields. |

### 3.1 `video.upload.completed`

**Topic:** `video.upload.completed`
**Producer:** FastAPI writes an outbox row; the central publisher sends it.
**Consumer group:** `video-segment-planner`
**Consumer:** `planner.main.consume_upload_events`

The planner expects an envelope equivalent to:

```json
{
  "event_id": "70461e76-7e4e-4a55-84b7-812c7b3e6f60",
  "event_type": "video.upload.completed",
  "event_version": 1,
  "aggregate_type": "video",
  "aggregate_id": "c5e1de93-221a-4a2d-a016-bd638c5a542a",
  "occurred_at": "2026-12-26T18:21:12.825066+00:00",
  "data": {
    "video_id": "c5e1de93-221a-4a2d-a016-bd638c5a542a",
    "object_key": "videos/c5e1de93-221a-4a2d-a016-bd638c5a542a/source.mp4",
    "content_type": "video/mp4",
    "file_size_bytes": 10850265,
    "original_filename": "test_video.mp4"
  }
}
```

The actual validator uses these fields:

- `event_type` must equal `video.upload.completed`.
- `event_version` must equal integer `1`.
- `aggregate_type` must equal `video`.
- `event_id`, `aggregate_id`, and `data.video_id` must parse as UUIDs.
- `aggregate_id` must equal `data.video_id`.
- `data.object_key` must be a non-empty string.

`event_id` is parsed and validated, but the current job-creation logic does not persist it as a processed-event record. Job-level idempotency is instead enforced by the unique `processing_jobs.video_id` constraint and the existing-job check.

### 3.2 `video.segment.ready`

**Topic:** `video.segment.ready`
**Logical producer:** segment planner
**Physical Kafka publisher:** central outbox publisher
**Downstream consumer:** not included in this source archive

The planner creates this event after a segment has been uploaded and its database records have been committed.

Example payload:

```json
{
  "event_id": "673ac943-d4c7-45b6-bccf-98404c13f475",
  "event_type": "video.segment.ready",
  "event_version": 1,
  "aggregate_type": "processing_segment",
  "aggregate_id": "91474056-517e-47bf-948b-025d24e95c0f",
  "occurred_at": "2026-12-27T18:12:46.044944+00:00",
  "data": {
    "segment_id": "91474056-517e-47bf-948b-025d24e95c0f",
    "processing_job_id": "63cc6bb9-761d-4c51-a498-a8b6a4654560",
    "video_id": "c4d32fcf-5d71-4ef8-b564-31f560c119f2",
    "segment_index": 0,
    "start_time_ms": 0,
    "end_time_ms": 19250,
    "segment_object_key": "videos/.../segment.mp4",
    "extraction_fps": "1.0000"
  }
}
```

Important distinctions:

- `aggregate_type` is `processing_segment`, not `video`.
- `aggregate_id` is the segment UUID.
- `segment_object_key` points to the physical MP4 object in RustFS.
- The event's existence means the planner's database transaction committed. It does not mean downstream frame extraction or inference has completed.
- `extraction_fps` is carried in the event for downstream use; this planner does not extract frames.

### 3.3 Topic routing through the central publisher

The planner inserts an outbox row with `event_type="video.segment.ready"`. The central publisher is a separate service. Its established contract is:

- Read eligible outbox rows from PostgreSQL.
- Publish the JSON payload unchanged.
- Use `event_type` as the Kafka topic.
- Use `aggregate_id` as the Kafka message key.
- Include event metadata in Kafka headers.
- Mark the outbox row published after Kafka acknowledges the send.

Therefore the planner does not need its own Kafka producer for segment events and does not need a second publisher container.

---

## 4. Kafka delivery and offset behavior

### 4.1 Consumer configuration

`planner.main.consume_upload_events()` creates an `AIOKafkaConsumer` with:

```python
AIOKafkaConsumer(
    settings.kafka_upload_completed_topic,
    bootstrap_servers=settings.kafka_bootstrap_servers,
    group_id=settings.kafka_consumer_group,
    enable_auto_commit=False,
    auto_offset_reset="earliest",
)
```

Meaning:

- `group_id="video-segment-planner"` identifies this logical consumer group.
- `enable_auto_commit=False` disables periodic automatic offset commits.
- `auto_offset_reset="earliest"` applies when the group has no valid committed offset for a partition. It starts from the earliest retained message.
- The consumer subscribes to the configured upload-completed topic and receives partition assignments from Kafka's group coordinator.

`auto_offset_reset` does **not** mean “always replay from the beginning.” Once committed offsets exist, Kafka resumes from those offsets.

### 4.2 Manual commit sequence

For each Kafka message, the code does this:

1. Decode `message.value` as UTF-8.
2. Parse JSON.
3. Call `process_upload_event(event)`.
4. Wait for that function's PostgreSQL transaction to finish.
5. Commit `message.offset + 1` for that topic partition.
6. Log the processing result and message coordinates.

The committed offset is the **next offset to read**, not the offset just processed.

The important ordering is:

```text
consume event
    |
    v
commit processing job to PostgreSQL
    |
    v
commit Kafka offset
```

This avoids acknowledging a message to Kafka before the corresponding job has been committed to PostgreSQL.

### 4.3 Delivery semantics: at least once

There is no distributed transaction spanning Kafka and PostgreSQL here. A crash can happen between the database commit and the Kafka offset commit:

```text
1. Kafka delivers upload event.
2. PostgreSQL commits processing_jobs row.
3. Planner crashes before committing Kafka offset.
4. Kafka redelivers the same event after restart.
5. Planner checks for an existing job and returns "duplicate".
6. Planner commits the offset.
```

This is **at-least-once delivery with idempotent job creation**, not exactly-once processing.

The database uniqueness constraint on `processing_jobs.video_id` is an important second line of defense. The current code checks for an existing job while holding a lock on the video row, and the unique constraint protects against duplicate job rows even if application-level assumptions fail.

### 4.4 Partition ordering and parallelism

Kafka orders messages within a partition, not across all partitions. A topic with three partitions can assign those partitions across consumer instances in the same group.

The current planner is one service instance. It receives the partitions assigned to its consumer group member. The segmentation work itself is not performed in the Kafka consumer loop: the consumer creates a DB job, and a separate coroutine polls PostgreSQL for jobs.

This separation keeps Kafka message handling short and lets segmentation run independently of Kafka polling.

### 4.5 Current failure-handling limitations

The current `main.py` has no dead-letter topic or explicit poison-message policy.

If JSON decoding, event validation, or database processing raises an exception:

- The current message is not committed.
- The exception exits `consume_upload_events()`.
- `asyncio.TaskGroup` propagates the task failure and cancels the other task, including the segmentation worker.
- The container's restart policy may restart the process.
- The same uncommitted message can be delivered again.

This is intentionally visible rather than silently committing an invalid event, but it is not a complete production poison-message strategy. A future improvement is a designed retry/DLQ policy with clear treatment of retryable infrastructure failures versus permanently invalid events.

---

## 5. PostgreSQL data model used by the planner

The planner maps existing database tables with SQLAlchemy in `planner.models`. It does not create tables at startup. Schema changes are managed by the repository's SQL schema and migrations.

### 5.1 Entity relationships

```mermaid
erDiagram
    VIDEOS ||--o| PROCESSING_JOBS : "has"
    PROCESSING_JOBS ||--o{ PROCESSING_SEGMENTS : "produces"
    VIDEOS ||--o{ VIDEO_ARTIFACTS : "owns"
    PROCESSING_JOBS ||--o{ VIDEO_ARTIFACTS : "produces"
    PROCESSING_SEGMENTS ||--o| VIDEO_ARTIFACTS : "has VIDEO_SEGMENT artifact"
    PROCESSING_SEGMENTS ||--o{ OUTBOX_EVENTS : "announced by aggregate"
```

The diagram is conceptual. `outbox_events.aggregate_id` is a polymorphic aggregate reference rather than a conventional foreign key.

### 5.2 `videos`

The planner reads:

- `id`
- `object_key`
- `upload_status`

It updates media metadata after FFprobe:

- `duration_ms`
- `width`
- `height`
- `fps`
- `updated_at`

The original uploaded video remains the source of truth.

### 5.3 `processing_jobs`

One job represents the segmentation work associated with one uploaded video.

Important fields:

| Field | Purpose |
|---|---|
| `id` | Processing job UUID. |
| `video_id` | Source video; unique constraint enforces one job per video. |
| `status` | Overall processing status, set to `QUEUED`, then `PROCESSING`, or `FAILED` by this planner. |
| `segmentation_status` | Segmentation lifecycle: `PENDING`, `RUNNING`, `COMPLETED`, `FAILED`. |
| `config` | JSONB configuration including source object key and segment duration. |
| `extraction_fps` | Requested downstream extraction FPS, stored as numeric. |
| `total_segments` | Number of persisted segments; incremented as segments are committed and reconciled at completion. |
| `segmentation_worker_id` | Current lease owner. |
| `segmentation_lease_generation` | Monotonically increasing fencing generation. |
| `segmentation_lease_expires_at` | Database-time expiry of the current lease. |
| `segmentation_started_at` | First segmentation start time. |
| `segmentation_completed_at` | Successful segmentation completion time. |
| `segmentation_last_error` | Last persisted segmentation failure detail. |

The job config created by `process_upload_event()` includes:

```json
{
  "segment_duration_ms": 60000,
  "extraction_fps": "1.0",
  "segmentation_method": "ffmpeg_segment_muxer",
  "segmentation_mode": "stream_copy",
  "source_object_key": "videos/<video-id>/source.mp4"
}
```

The default segment target in `config.py` is 60,000 ms (60 seconds). The actual target is captured in the job config when the job is created; changing the environment setting later does not rewrite existing jobs.

### 5.4 `processing_segments`

One row represents one logical physical segment produced by FFmpeg.

Important fields:

- `id`
- `processing_job_id`
- `segment_index`
- `start_time_ms`
- `end_time_ms`
- `status`
- `worker_id`
- `lease_generation`
- `lease_expires_at`
- `frame_count`
- `output_manifest_key`
- timestamps

Constraints include:

- Unique `(processing_job_id, segment_index)`.
- `start_time_ms >= 0`.
- `end_time_ms > start_time_ms`.

The planner creates each row with status `PENDING`. Downstream workers are expected to own later segment-processing state transitions.

### 5.5 `video_artifacts`

A `VIDEO_SEGMENT` artifact links a logical segment to its physical RustFS object.

Important fields:

- `video_id`
- `processing_job_id`
- `segment_id`
- `artifact_type`
- `object_key`
- `content_type`
- `size_bytes`
- `sha256`
- JSONB `metadata`

The object key is unique. A partial unique index on `(segment_id, artifact_type)` for `VIDEO_SEGMENT` ensures one authoritative segment artifact per logical segment.

The database artifact row is the authoritative pointer to the accepted object. The object may have been uploaded before the database transaction commits; if the transaction fails, an unreferenced object can remain in RustFS and require later garbage collection.

### 5.6 `outbox_events`

The planner inserts a row with:

- `aggregate_type = "processing_segment"`
- `aggregate_id = segment_id`
- `event_type = "video.segment.ready"`
- `deduplication_key = "video.segment.ready:<segment-id>"`
- `event_version = 1`
- `payload = complete event envelope`
- default status `PENDING`

The outbox row is committed in the same database transaction as the segment and artifact rows. This is the transactional outbox pattern: the database state and the intention to publish the event succeed or fail together.

The publisher's own claim/lease/retry lifecycle is outside this planner package.

---

## 6. Job creation: upload event to `processing_jobs`

### `planner/service.py`

#### `validate_upload_event(event)`

Input: decoded JSON value.

Returns:

```python
(video_id: uuid.UUID, object_key: str)
```

It validates the event envelope and identifiers before database work begins. It rejects unsupported event types and versions, wrong aggregate type, invalid UUIDs, aggregate/video ID mismatch, and missing object keys.

It does not verify Kafka headers and does not persist the event ID.

#### `process_upload_event(event)`

High-level sequence:

1. Load planner settings.
2. Validate the event.
3. Open an async SQLAlchemy session and transaction.
4. Lock the corresponding `videos` row with `SELECT ... FOR UPDATE`.
5. Confirm the video exists.
6. Confirm `upload_status == "UPLOADED"`.
7. Confirm the event's object key equals `videos.object_key`.
8. Check whether a processing job already exists for the video.
9. If one exists, return `"duplicate"`.
10. Otherwise insert a `QUEUED` job with segmentation status `PENDING`, config, extraction FPS, and `total_segments=0`.
11. Flush; the transaction context commits on successful exit.
12. Return `"created"`.

The function does not run FFmpeg. The separate worker loop discovers the newly created job by polling PostgreSQL.

---

## 7. Job claiming, leases, heartbeats, and fencing

### Why use a database lease?

A worker can crash while processing a video. If the job were simply marked “owned” with no expiry, it could remain stuck forever.

A lease gives ownership a time limit. A later worker can reclaim a job after the previous lease expires.

A lease alone is not enough: an old worker might pause, lose its lease, and later resume. A **fencing generation** prevents that stale worker from committing new database state.

### `SegmentationLease`

`planner.leases.SegmentationLease` is an immutable dataclass carrying:

- `job_id`
- `video_id`
- `worker_id`
- `generation`
- `object_key`
- `segment_duration_ms`
- `expires_at`

The worker passes this lease through its processing operations. The worker ID and generation identify the specific ownership claim.

### `claim_segmentation_job(worker_id)`

Within a database transaction:

1. Select the oldest job whose segmentation status is `PENDING`, or whose status is `RUNNING` with an expired lease.
2. Use `FOR UPDATE SKIP LOCKED` so concurrent planner instances do not claim the same row while another transaction holds its lock.
3. Read and validate `source_object_key` and `segment_duration_ms` from job config.
4. Set segmentation status to `RUNNING`.
5. Set the worker ID.
6. Increment `segmentation_lease_generation`.
7. Set lease expiry using PostgreSQL `clock_timestamp()` plus the configured lease duration.
8. Set the first start timestamp if it is not already present.
9. Clear the previous segmentation error.
10. Set overall job status to `PROCESSING`.
11. Return a `SegmentationLease` containing the new generation.

`SKIP LOCKED` is important for multiple replicas: a second worker can skip a job currently being claimed rather than block behind it.

**Current limitation:** invalid job config raises `ValueError` inside the claim transaction. The transaction rolls back, so the invalid job can be selected again on the next poll. A future hardening step should move invalid jobs into a durable failure state instead of repeatedly selecting them.

### `renew_segmentation_lease(lease)`

Extends the lease only if all ownership conditions still match:

- Job ID matches.
- Segmentation status is `RUNNING`.
- Worker ID matches.
- Lease generation matches.
- Existing lease has not already expired.

The expiry comparison uses database `clock_timestamp()`, not a worker machine's local clock.

If no row matches, the function returns `None`, meaning the lease is no longer valid for this worker.

### `monitor_segmentation_lease(lease, lost_event)`

Runs as a separate asyncio task while segmentation is active.

- Waits for the configured heartbeat interval.
- Attempts to renew the lease.
- If renewal returns no expiry, sets `lost_event`.
- If renewal raises an exception, logs it and sets `lost_event`.

The segmentation pipeline checks this event and stops work when ownership is lost.

The current policy is conservative: a transient database error during renewal is treated as lease loss rather than continuing without proof of ownership.

### Fencing generation

Example:

```text
Worker A claims job -> generation 1
Worker A pauses or crashes
Lease expires
Worker B reclaims job -> generation 2
Worker A wakes up
Worker A tries to persist with generation 1 -> rejected
Worker B persists with generation 2 -> accepted
```

The generation is checked in database writes. This is what protects database state from a stale worker. A lease timeout without a fencing token would not provide the same protection.

### `complete_segmentation_job(lease, total_segments)`

This function:

1. Locks the job row.
2. Verifies status, worker ID, and generation.
3. Verifies the lease has not expired.
4. Counts persisted `processing_segments`.
5. Requires the database count to equal FFmpeg's final segment count.
6. Marks segmentation `COMPLETED`.
7. Clears worker and lease fields.
8. Sets completion timestamp and final total.

The count comparison detects a mismatch between the FFmpeg manifest and durable database segment records.

### `fail_segmentation_job(lease, error)`

Marks segmentation and overall job status as `FAILED`, stores a bounded error message, and clears the lease only if the same worker still owns a non-expired lease.

A stale worker cannot mark a newer worker's job as failed.

---

## 8. Worker orchestration

### `planner/worker.py`

#### `calculate_sha256(path)`

Reads a file in 1 MiB chunks and returns its SHA-256 hex digest. Chunked reading avoids loading the entire segment into memory.

#### `update_video_metadata(lease, metadata)`

Within a transaction:

1. Locks the processing job.
2. Verifies the job is still `RUNNING` and owned by this worker and generation.
3. Verifies the lease has not expired.
4. Locks the video row.
5. Updates duration, width, height, and FPS from FFprobe.

The original source object remains unchanged.

#### `process_segmentation_job(lease)`

This is the main job orchestration function.

1. Creates a `lost_event`.
2. Starts `monitor_segmentation_lease()` in a background task.
3. Creates a temporary working directory.
4. Downloads the original object from RustFS to `source.mp4`.
5. Checks whether the lease was lost.
6. Runs FFprobe in a background thread.
7. Persists source video metadata under lease ownership.
8. Defines an asynchronous `on_segment()` callback.
9. Runs `run_progressive_segmentation()`.
10. Checks the lease and final segment count.
11. Calls `complete_segmentation_job()`.
12. Logs successful completion.

The `on_segment()` callback handles one closed FFmpeg segment:

1. Checks the lease-loss event.
2. Checks the local segment file exists and is non-empty.
3. Computes SHA-256 in a background thread.
4. Generates a unique attempt UUID.
5. Builds an immutable attempt-specific RustFS object key.
6. Uploads the segment in a background thread.
7. Calls RustFS `HEAD` and checks `ContentLength` against the local file size.
8. Checks lease ownership has not been lost.
9. Calls `persist_ready_segment()` with timestamps, object key, size, checksum, and metadata.
10. Logs the persisted segment.

If an exception occurs, the worker attempts to mark the job failed if it still owns a valid lease. If the lease was lost, it does not overwrite the new owner's state.

The `finally` block signals the lease monitor to stop, cancels it, and awaits its termination.

#### `run_segmentation_worker()`

This is the long-running polling loop:

1. Builds a unique worker ID from the container hostname and a UUID.
2. Calls `claim_segmentation_job(worker_id)`.
3. If no job is available, sleeps for `segmentation_poll_seconds`.
4. If a job is returned, calls `process_segmentation_job(lease)`.
5. Logs job-level exceptions and continues the loop.

The segmentation worker polls PostgreSQL. It does not consume a Kafka job topic.

---

## 9. Progressive FFmpeg segmentation

### `planner/segmentation.py`

The implementation uses FFmpeg's **segment muxer** with stream copy.

The generated command is equivalent to:

```bash
ffmpeg \
  -nostdin \
  -hide_banner \
  -loglevel warning \
  -y \
  -i source.mp4 \
  -map 0:v:0 \
  -map 0:a? \
  -c copy \
  -f segment \
  -segment_time 60 \
  -reset_timestamps 1 \
  -segment_format mp4 \
  -segment_list segments.csv \
  -segment_list_type csv \
  segment_%06d.mp4
```

The configured segment target is expressed in milliseconds and converted to seconds for FFmpeg.

### What the important options do

| Option | Purpose |
|---|---|
| `-nostdin` | Prevents FFmpeg from waiting for interactive input. |
| `-hide_banner` | Hides startup banner noise. |
| `-loglevel warning` | Keeps diagnostics at warning level. |
| `-y` | Allows output files to be overwritten in the temporary directory. |
| `-i` | Source video. |
| `-map 0:v:0` | Selects the first video stream. |
| `-map 0:a?` | Includes audio if an audio stream exists. |
| `-c copy` | Copies encoded streams without re-encoding. |
| `-f segment` | Uses the segment muxer. |
| `-segment_time` | Requested target segment duration. |
| `-reset_timestamps 1` | Resets timestamps for each output segment. |
| `-segment_format mp4` | Writes each segment as MP4. |
| `-segment_list` | Writes a manifest describing completed segments. |
| `-segment_list_type csv` | Uses CSV rows for segment metadata. |

### Keyframe boundary behavior

The requested segment duration is a target, not a guarantee of an exact cut time.

With `-c copy`, FFmpeg generally needs a suitable keyframe to start a segment cleanly. If the next keyframe occurs later than the requested target, the segment can be longer than the target.

For example, a five-second target may produce a first segment ending around 10.5 seconds if that is where the next usable keyframe occurs.

This behavior is an intentional trade-off:

- **Stream copy:** fast and avoids generational quality loss from re-encoding.
- **Keyframe-aligned cuts:** independently decodable segments.
- **Variable segment duration:** actual boundaries depend on source keyframe placement.

Re-encoding could provide more predictable cut points, but costs CPU and may change quality and encoding characteristics.

### How progressive detection works

`run_progressive_segmentation()` starts FFmpeg as an asynchronous subprocess and concurrently watches `segments.csv`.

The manifest watcher:

1. Reads the manifest periodically (250 ms interval).
2. Ignores an incomplete trailing CSV row because FFmpeg may still be writing it.
3. Parses complete rows.
4. Validates the expected sequential filename (`segment_000000.mp4`, etc.).
5. Converts start/end seconds to milliseconds.
6. Validates the time range.
7. Checks that the referenced file exists.
8. Calls `on_segment()` for that closed segment.
9. Marks the filename as seen and increments the segment index.

The callback uploads and persists that segment before the watcher advances to the next row. This creates backpressure: if RustFS or PostgreSQL is slow, manifest handling slows down rather than creating an unbounded number of concurrent segment uploads.

When FFmpeg exits, the watcher makes one final pass over the manifest so the last segment is not missed.

### Process shutdown and errors

- If the stop event is set, the watcher raises cancellation.
- FFmpeg is first asked to terminate.
- If it does not exit within 10 seconds, it is killed.
- FFmpeg stderr is captured and included in the error if FFmpeg exits unsuccessfully.
- The watcher and stderr tasks are cancelled/awaited during cleanup.

---

## 10. RustFS storage design

### `planner/storage.py`

This module wraps the S3-compatible RustFS API.

#### `get_s3_client()`

Creates and caches a boto3 S3 client. It uses:

- Configured endpoint URL.
- Access and secret keys from `SecretStr` settings.
- Configured region.
- S3 path-style addressing.
- Signature V4.
- Standard retries (three maximum attempts).
- Five-second connect timeout.
- Thirty-second read timeout.

The `lru_cache` means the client is reused within the process.

#### `download_object(object_key, destination)`

Downloads the original source video from the configured bucket to a local path.

#### `upload_segment(local_path, object_key)`

Uploads a segment as `video/mp4`.

#### `get_object_metadata(object_key)`

Calls S3 `HeadObject` and returns object metadata. The worker currently uses `ContentLength` to verify the uploaded object's size.

### Attempt-specific object keys

The worker creates keys in this form:

```text
videos/{video_id}/processing/{job_id}/segments/{segment_index}/
  attempts/{lease_generation}/{attempt_uuid}/segment.mp4
```

Example:

```text
videos/<video-id>/processing/<job-id>/segments/000003/
  attempts/2/<attempt-uuid>/segment.mp4
```

Why include both generation and attempt UUID?

- Segment index identifies the logical segment.
- Lease generation identifies the worker ownership generation.
- Attempt UUID makes each physical upload path unique.

A stale worker cannot overwrite the new worker's object by writing to the same key. The database artifact row determines which object is authoritative.

### Object upload is not a database transaction

RustFS upload and PostgreSQL commit cannot be made atomic by the current code.

Possible failure:

```text
upload segment object succeeds
        |
        v
worker loses lease or DB transaction fails
        |
        v
object exists in RustFS but no artifact row points to it
```

This can leave an orphan object. Attempt-specific paths make this safe from overwrite, but a future garbage collector is needed to identify and remove unreferenced attempts.

### Checksum verification limitation

The worker calculates SHA-256 locally and stores it in `video_artifacts`. It verifies remote `ContentLength`, but it does **not** download the object again or independently calculate a remote SHA-256. Do not interpret the current HEAD check as end-to-end checksum verification.

---

## 11. Transactional segment persistence

### `planner/segment_repository.py`

#### `persist_ready_segment(...)`

This function is the key durability boundary for a segment.

Before opening the transaction, it validates:

- Non-negative segment index.
- Valid start/end timestamps.
- Positive size.
- 64-character hexadecimal SHA-256.
- Non-empty object key.
- Dictionary metadata.

It generates a segment UUID, event UUID, and UTC occurrence timestamp.

Within one PostgreSQL transaction:

1. Lock the processing job row.
2. Verify segmentation status is `RUNNING`.
3. Verify worker ID and lease generation.
4. Verify lease expiry using database time.
5. Check whether `(processing_job_id, segment_index)` already exists.
6. If it exists, verify that its VIDEO_SEGMENT artifact, hash, size, time range, and ready outbox event are consistent. Return the existing segment ID if consistent; otherwise raise a conflict.
7. If it does not exist, insert `processing_segments`.
8. Insert `video_artifacts` with type `VIDEO_SEGMENT`.
9. Insert the `video.segment.ready` outbox event.
10. Increment `processing_jobs.total_segments` using a guarded update that checks status, worker, generation, and lease expiry again.
11. Flush and commit the transaction.

The final guarded update is a second fencing check immediately before the transaction completes. If it fails, the transaction raises and rolls back all three inserts.

### Why write the outbox event in the same transaction?

Consider the unsafe alternative:

```text
commit segment row
commit artifact row
publish Kafka event
```

A crash between the database commit and Kafka publish can leave a durable segment that downstream workers never hear about.

The transactional outbox changes the sequence:

```text
one DB transaction:
    insert segment
    insert artifact
    insert outbox event
commit

separate publisher:
    publish outbox event to Kafka
    mark outbox row published
```

The database transaction guarantees that the segment's durable metadata and the intent to announce it are committed together.

### Duplicate segment handling

The logical identity is `(processing_job_id, segment_index)`.

When a duplicate segment is encountered, the function checks the existing artifact's SHA-256 and size, the segment time range, and the existence of the corresponding ready event.

The current duplicate check does not compare the existing artifact object key with the newly uploaded attempt's object key. If a retry uploaded a second identical object, the existing artifact remains authoritative and the newly uploaded object may become an orphan.

---

## 12. FFprobe metadata

### `planner/video_probe.py`

#### `probe_video_file(video_path)`

Runs FFprobe with JSON output and requests:

- Format duration.
- Stream codec type.
- Width and height.
- Average frame rate.

It selects the first video stream and validates that duration exists, is finite, and is positive.

Duration is converted to milliseconds. Frame rate is parsed as a rational number (for example, `24000/1001`) and converted to a decimal value quantized to four decimal places.

Returned dictionary:

```python
{
    "duration_ms": 19178,
    "width": 1920,
    "height": 1080,
    "fps": Decimal("24.0000"),
}
```

The function uses a 120-second subprocess timeout. The worker invokes it through `asyncio.to_thread()` so the blocking subprocess call does not block the asyncio event loop.

---

## 13. Configuration reference

### `planner/config.py`

`PlannerSettings` reads environment variables using Pydantic Settings. `env_file=None` means it does not load a local `.env` file itself; Docker Compose supplies the environment.

| Setting / environment variable | Default | Purpose |
|---|---:|---|
| `POSTGRES_USER` | Required | PostgreSQL username. |
| `POSTGRES_PASSWORD` | Required | PostgreSQL password; represented as `SecretStr`. |
| `POSTGRES_HOST` | `postgres` | PostgreSQL hostname on Docker network. |
| `POSTGRES_PORT` | `5432` | PostgreSQL port. |
| `POSTGRES_DB` | `video_ingestion_db` | Database name. |
| `KAFKA_BOOTSTRAP_SERVERS` | `kafka:29092` | Kafka bootstrap address. |
| `KAFKA_UPLOAD_COMPLETED_TOPIC` | `video.upload.completed` | Topic consumed by planner. |
| `KAFKA_CONSUMER_GROUP` | `video-segment-planner` | Consumer group ID. |
| `SEGMENT_DURATION_MS` | `60000` | Requested FFmpeg segment duration. |
| `EXTRACTION_FPS` | `1.0` | FPS value stored on the job and passed in ready events. |
| `SEGMENTATION_LEASE_SECONDS` | `120` | Lease duration. |
| `SEGMENTATION_HEARTBEAT_SECONDS` | `30` | Lease renewal interval. |
| `SEGMENTATION_POLL_SECONDS` | `5` | Delay when no job is available. |
| `RUSTFS_ACCESS_KEY` | Required | RustFS access key; `SecretStr`. |
| `RUSTFS_SECRET_KEY` | Required | RustFS secret key; `SecretStr`. |
| `RUSTFS_ENDPOINT_URL` | `http://rustfs:9000` | RustFS endpoint. |
| `RUSTFS_BUCKET` | `mlops-datasets` | Bucket name. |
| `AWS_DEFAULT_REGION` | `us-east-1` | S3 signing region. |

`get_settings()` is cached with `lru_cache(maxsize=1)`.

The database URL is constructed with SQLAlchemy's `URL.create()` and the `postgresql+asyncpg` driver, avoiding manual URL string concatenation and correctly handling special characters in passwords.

---

## 14. Database connection lifecycle

### `planner/database.py`

#### `get_engine()`

Creates and caches an async SQLAlchemy engine:

- `pool_pre_ping=True` checks connections before use.
- `pool_size=5`.
- `max_overflow=2`.

#### `get_session_factory()`

Creates and caches an async session factory with:

- `AsyncSession`.
- `expire_on_commit=False`.

Functions that need database access obtain sessions from this factory and use `async with session.begin()` for transaction scope.

#### `close_database()`

Disposes the engine and clears both caches. `planner.main.main()` calls it in its `finally` block when the application exits.

---

## 15. Application lifecycle and concurrency

### `planner/main.py`

#### `consume_upload_events()`

Owns the Kafka consumer lifecycle:

- Builds the consumer.
- Starts it.
- Processes messages sequentially in its async iteration.
- Commits each message only after successful database processing.
- Stops the consumer in `finally`.

#### `main()`

Uses `asyncio.TaskGroup` to run two long-lived tasks:

- `consume_upload_events()`
- `run_segmentation_worker()`

The database engine is disposed in `finally`.

**Important consequence:** `TaskGroup` treats an unhandled exception in either task as a failure of the task group and cancels the sibling task. A Kafka poison message can therefore stop the segmentation loop too. This is a known current behavior and a candidate for a later resilience improvement.

---

## 16. Container build

### `Dockerfile`

The image:

1. Starts from `python:3.13-slim`.
2. Sets `PYTHONDONTWRITEBYTECODE=1`.
3. Sets `PYTHONUNBUFFERED=1`.
4. Sets `PYTHONPATH=/app`.
5. Installs the FFmpeg package from the base distribution.
6. Installs pinned Python dependencies.
7. Copies the `planner` package.
8. Starts `python -m planner.main`.

### `requirements.txt`

Pinned dependencies:

- `aiokafka==0.15.0`
- `SQLAlchemy==2.0.48`
- `asyncpg==0.31.0`
- `boto3==1.40.0`
- `pydantic-settings==2.13.0`

The project Compose file is outside the supplied archive. In the current repository setup, the planner joins the external `infrastructure_default` Docker network and reaches services using Docker DNS names such as `postgres`, `kafka`, and `rustfs`.

---

## 17. Failure scenarios and expected behavior

| Failure point | Expected/current behavior | Important caveat |
|---|---|---|
| Planner crashes before processing upload event | Kafka offset is not committed; event can be redelivered. | At-least-once delivery. |
| DB job commits, planner crashes before Kafka offset commit | Event is redelivered; existing job check returns `duplicate`. | Unique video/job constraint protects against duplicate jobs. |
| Two planner instances claim jobs | `FOR UPDATE SKIP LOCKED` allows them to claim different rows. | Invalid config currently rolls back and can be selected repeatedly. |
| Worker crashes during download/FFmpeg | Lease eventually expires; another worker can reclaim the job. | Local temporary files are lost. |
| Old worker resumes after another worker reclaims | Generation/worker checks reject stale DB writes. | Old worker may still leave an orphan RustFS object. |
| Lease renewal returns no matching row | Lease monitor sets `lost_event`; segmentation is stopped. | Worker does not continue without lease proof. |
| DB is unavailable during lease heartbeat | Current monitor treats renewal exception as lease loss. | Conservative fail-stop behavior. |
| Segment upload succeeds, DB transaction fails | Object can remain without an artifact row. | Requires future orphan cleanup. |
| Segment DB transaction succeeds, publisher is down | Outbox row remains pending for publisher recovery. | This is the purpose of the outbox. |
| Publisher sends event but crashes before marking row published | Publisher may send it again after recovery. | Downstream consumer must be idempotent. |
| Kafka upload event is malformed | Consumer raises; offset remains uncommitted. | Current TaskGroup/restart behavior can create a crash loop. |
| FFmpeg exits non-zero | Diagnostic stderr is included in an exception; worker attempts to mark job failed. | If lease was lost, stale worker cannot mark it failed. |
| FFmpeg produces zero segments | Worker fails the job. | No empty successful segmentation. |
| Persisted segment count differs from FFmpeg count | Completion raises and job is not marked complete. | Prevents false completion. |

---

## 18. Restart and recovery model

The current implementation does not resume FFmpeg at an arbitrary timestamp.

A reclaimed job starts segmentation again from the original source:

1. New worker claims the expired job.
2. Lease generation increments.
3. Original source is downloaded again.
4. FFprobe runs again.
5. FFmpeg starts again from the beginning in a fresh temporary directory.
6. Each segment is uploaded under a new attempt-specific object key.
7. `persist_ready_segment()` checks whether that logical segment index already exists.
8. If existing data matches, it returns the existing segment ID rather than inserting a second logical segment.

This is a simple restart-from-beginning strategy. It favors correctness and understandable recovery over efficient arbitrary checkpoint resume.

A future checkpoint/manifest design could avoid reprocessing already completed segments, but it must preserve deterministic segment identity and verify that the restarted segmentation output matches prior committed artifacts.

---

## 19. Operational commands

Run these from the repository root in PowerShell.

### Build the planner image

```powershell
docker compose --env-file .env `
  -f .\projects\video-ingestion\docker-compose.yml `
  build segment-planner
```

### Start the planner

```powershell
docker compose --env-file .env `
  -f .\projects\video-ingestion\docker-compose.yml `
  up -d segment-planner
```

### Stop the planner

```powershell
docker compose --env-file .env `
  -f .\projects\video-ingestion\docker-compose.yml `
  stop segment-planner
```

### Follow planner logs

```powershell
docker logs -f mlops-video-segment-planner
```

### Show recent planner logs

```powershell
docker logs --tail 100 mlops-video-segment-planner
```

### Inspect upload topic

```powershell
docker exec mlops-kafka /opt/kafka/bin/kafka-topics.sh `
  --bootstrap-server localhost:9092 `
  --describe `
  --topic video.upload.completed
```

### Inspect segment-ready topic

```powershell
docker exec mlops-kafka /opt/kafka/bin/kafka-topics.sh `
  --bootstrap-server localhost:9092 `
  --describe `
  --topic video.segment.ready
```

### Read segment-ready events

```powershell
docker exec mlops-kafka /opt/kafka/bin/kafka-console-consumer.sh `
  --bootstrap-server localhost:9092 `
  --topic video.segment.ready `
  --from-beginning `
  --max-messages 10
```

For repeated inspection, use a separate inspection consumer. Do not reset the production consumer group's offsets just to inspect messages.

### Inspect planner consumer group

```powershell
docker exec mlops-kafka /opt/kafka/bin/kafka-consumer-groups.sh `
  --bootstrap-server localhost:9092 `
  --group video-segment-planner `
  --describe
```

The group may not exist until the consumer has joined and established group metadata. A missing group before first successful startup is not necessarily a Kafka broker failure.

### Inspect job and segment rows

```sql
SELECT
    id,
    video_id,
    status,
    segmentation_status,
    segmentation_worker_id,
    segmentation_lease_generation,
    segmentation_lease_expires_at,
    total_segments,
    segmentation_last_error
FROM processing_jobs
ORDER BY created_at DESC;
```

```sql
SELECT
    processing_job_id,
    segment_index,
    id AS segment_id,
    start_time_ms,
    end_time_ms,
    status
FROM processing_segments
ORDER BY processing_job_id, segment_index;
```

### Inspect segment artifacts

```sql
SELECT
    video_id,
    processing_job_id,
    segment_id,
    object_key,
    size_bytes,
    sha256,
    created_at
FROM video_artifacts
WHERE artifact_type = 'VIDEO_SEGMENT'
ORDER BY created_at;
```

### Inspect outbox delivery state

```sql
SELECT
    event_type,
    status,
    COUNT(*)
FROM outbox_events
GROUP BY event_type, status
ORDER BY event_type, status;
```

### Inspect individual segment-ready outbox records

```sql
SELECT
    id,
    aggregate_id,
    event_type,
    status,
    attempt_count,
    published_at,
    payload
FROM outbox_events
WHERE event_type = 'video.segment.ready'
ORDER BY created_at;
```

---

## 20. How to run a meaningful end-to-end test

Use a valid MP4 uploaded through the UI. Avoid inserting synthetic `processing_jobs` rows for the primary end-to-end test; the real upload event should create the job.

Verify in this order:

1. UI reports upload success.
2. `videos.upload_status` is `UPLOADED`.
3. A `video.upload.completed` outbox row exists.
4. Publisher marks it `PUBLISHED`.
5. Kafka receives `video.upload.completed`.
6. Planner logs successful event processing.
7. One `processing_jobs` row exists for the video.
8. Job transitions to `segmentation_status = RUNNING`.
9. Video metadata is populated from FFprobe.
10. FFmpeg creates a closed segment and a complete manifest row.
11. RustFS contains that segment object.
12. `processing_segments` contains the corresponding logical segment.
13. `video_artifacts` contains its `VIDEO_SEGMENT` object pointer.
14. A `video.segment.ready` outbox row exists.
15. Publisher marks the outbox row `PUBLISHED`.
16. Kafka receives `video.segment.ready`.
17. Later segments appear while segmentation is still running, if the source is long enough and keyframe layout permits it.
18. Segmentation eventually becomes `COMPLETED`.
19. `processing_jobs.total_segments` equals the number of persisted segment rows.

### Test progressive behavior, not just final output

A final count of multiple events proves that multiple segments were announced. To prove **progressive** behavior, observe timestamps while the planner is still running:

- First `video.segment.ready` event appears.
- The processing job remains `RUNNING`.
- Additional segment-ready events appear later.
- Only after the final segment is persisted does the job become `COMPLETED`.

The current FFmpeg segmenter uses a manifest watcher and invokes the upload/persistence callback as each closed segment is listed. It does not wait for the entire source before beginning all uploads.

---

## 21. Design trade-offs to remember

### Database polling vs a Kafka job topic

The upload event is consumed from Kafka, but the segmentation worker polls PostgreSQL for jobs. This means PostgreSQL is the durable work queue for segmentation claims. Kafka is the event transport and notification mechanism, not the worker's ownership database.

### Stream copy vs re-encoding

Stream copy is efficient and avoids re-encoding, but cut points depend on keyframes. Exact target durations are not guaranteed.

### Lease vs fencing token

The lease allows abandoned work to be reclaimed. The generation token prevents an old owner from committing after a new owner takes over. Both are needed for robust ownership.

### Logical identity vs physical attempt

`(processing_job_id, segment_index)` is the logical segment identity. Attempt-specific RustFS keys represent physical upload attempts. The database artifact row selects the authoritative object.

### Transactional outbox vs direct Kafka send

The outbox avoids losing the notification when database state commits but Kafka is unavailable. It does not make Kafka delivery exactly once; duplicate publication remains possible and consumers must be idempotent.

### Progressive delivery vs full-video barrier

The manifest watcher lets downstream consumers learn about segment 0 while FFmpeg is still processing later segments. This reduces the wait before downstream work can start.

---

## 22. Current implementation gaps / future hardening

These are observations from the supplied source, not claims that the features are already implemented.

1. **Upload-event poison handling:** no DLQ or explicit retry policy. An invalid event can stop the TaskGroup and cause a restart loop.
2. **Task isolation:** a fatal Kafka consumer exception cancels the segmentation worker because both run in one `TaskGroup`.
3. **Invalid job configuration:** claim validation raises inside the transaction, so a bad pending job can be selected repeatedly.
4. **Remote checksum verification:** RustFS HEAD currently verifies size only; it does not verify remote content against the local SHA-256.
5. **Orphan-object cleanup:** uploads made before a failed/stale database commit can leave unreferenced attempt objects.
6. **Duplicate attempt cleanup:** when a duplicate logical segment is already persisted, the current code returns the existing segment ID but does not delete a newly uploaded duplicate object.
7. **Restart efficiency:** recovery restarts FFmpeg from the beginning rather than resuming from a durable segment checkpoint.
8. **Lease-loss behavior:** any heartbeat database exception is treated as lease loss. This is safe-conservative but can cause unnecessary restarts during brief DB interruptions.
9. **Subprocess/resource limits:** the current code has a 120-second FFprobe timeout and FFmpeg termination timeout, but no explicit CPU quota, disk quota, source-size limit, or per-job wall-clock deadline in the Python worker.
10. **Segment event consumer:** the downstream consumer and its idempotency rules are outside this planner package and still need their own design and tests.
11. **Observability:** structured logs exist, but metrics for queue age, lease renewals, segment latency, upload duration, outbox lag, and processing throughput are not part of this package.
12. **Event contract validation:** the upload consumer validates the JSON envelope but does not compare the event ID/type/version Kafka headers with the JSON body.

---

## 23. File-by-file index

| File | Responsibility | Main functions / types |
|---|---|---|
| `planner/main.py` | Application entry point and Kafka consumer | `consume_upload_events()`, `main()` |
| `planner/config.py` | Typed environment configuration | `PlannerSettings`, `get_settings()` |
| `planner/database.py` | Async SQLAlchemy engine and sessions | `get_engine()`, `get_session_factory()`, `close_database()` |
| `planner/models.py` | ORM mapping for existing DB tables | `Base`, `Video`, `ProcessingJob`, `ProcessingSegment`, `OutboxEvent`, `VideoArtifact` |
| `planner/service.py` | Upload event validation and job creation | `validate_upload_event()`, `process_upload_event()` |
| `planner/leases.py` | Job claim, lease, heartbeat, fencing and terminal state | `SegmentationLease`, `claim_segmentation_job()`, `renew_segmentation_lease()`, `complete_segmentation_job()`, `fail_segmentation_job()`, `monitor_segmentation_lease()` |
| `planner/worker.py` | End-to-end job orchestration | `calculate_sha256()`, `update_video_metadata()`, `process_segmentation_job()`, `run_segmentation_worker()` |
| `planner/segmentation.py` | FFmpeg process and progressive manifest watcher | `run_progressive_segmentation()` |
| `planner/segment_repository.py` | Transactional segment/artifact/outbox persistence | `persist_ready_segment()` |
| `planner/storage.py` | RustFS/S3 operations | `get_s3_client()`, `download_object()`, `upload_segment()`, `get_object_metadata()` |
| `planner/video_probe.py` | FFprobe metadata extraction | `probe_video_file()` |
| `planner/__init__.py` | Package marker | No runtime logic |
| `Dockerfile` | Container image and startup command | Installs FFmpeg and Python dependencies |
| `requirements.txt` | Pinned Python dependencies | Runtime package versions |

---

## 24. Suggested study order

For understanding the implementation without jumping between files randomly:

1. `main.py` — start with the two concurrent application tasks.
2. `service.py` — follow the upload event into a durable job.
3. `models.py` — understand the rows and constraints the code relies on.
4. `leases.py` — understand how multiple workers coordinate safely.
5. `worker.py` — follow one claimed job from download to completion.
6. `video_probe.py` — understand source metadata extraction.
7. `segmentation.py` — study FFmpeg and progressive manifest handling.
8. `storage.py` — follow object download/upload and verification.
9. `segment_repository.py` — study the transaction that makes a segment ready.
10. Return to `main.py` and trace how the central publisher eventually emits the outbox event.

A useful exercise is to trace one real `video_id` through the logs, `processing_jobs`, `processing_segments`, `video_artifacts`, `outbox_events`, and the two Kafka topics.

---

## 25. Core concepts checklist

After studying this worker, make sure you can explain:

- [ ] Why the Kafka upload event is committed only after the DB job transaction.
- [ ] Why this is at-least-once delivery rather than exactly-once.
- [ ] How the unique video/job constraint makes job creation idempotent.
- [ ] Why segmentation jobs are polled from PostgreSQL rather than consumed from Kafka.
- [ ] How `FOR UPDATE SKIP LOCKED` supports concurrent planner instances.
- [ ] Why a lease needs a monotonically increasing fencing generation.
- [ ] Why lease expiry and fencing checks use PostgreSQL time.
- [ ] How the FFmpeg CSV manifest enables progressive segment handling.
- [ ] Why stream-copy segmentation can produce segments longer than the target.
- [ ] Why each physical upload attempt has a unique object key.
- [ ] Why the segment, artifact, and outbox event must be committed together.
- [ ] Why the central publisher can publish duplicate events and downstream consumers must be idempotent.
- [ ] What happens if a worker crashes after object upload but before DB commit.
- [ ] How the planner verifies that final FFmpeg and database segment counts agree.
