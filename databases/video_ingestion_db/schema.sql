-- ============================================================
-- Database : video_ingestion_db
-- Project  : MLOps Platform
-- Purpose  : Database schema definition and management
-- ============================================================
--
-- This file will contain SQL schema definitions for video_ingestion_db.
--
-- Planned sections:
-- 1. Table definitions
-- 2. Primary and foreign key constraints
-- 3. Indexes
-- 4. Relationships and constraints
-- 5. Initial/reference data (if required)
--
-- IMPORTANT:
-- Schema changes will be added here as the database design
-- evolves. No tables or queries have been defined yet.
--
-- ============================================================


-- ============================================================
-- Project: Fault-Tolerant Video Ingestion Platform
-- Database: video_ingestion_db
-- PostgreSQL: 17+
--
-- Phase 1:
--   1. Video upload management
--   2. Distributed processing
--   3. Processing attempts and retries
--   4. Video artifacts
--   5. Extracted frame metadata
--
-- Binary files are stored in RustFS.
-- Structured metadata and workflow state are stored here.
-- ============================================================


-- ============================================================
-- 1. VIDEOS
-- Stores metadata about the original uploaded videos.
-- One record represents one logical video.
-- ============================================================

CREATE TABLE IF NOT EXISTS videos (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    original_filename VARCHAR(500) NOT NULL,
    object_key TEXT UNIQUE,

    content_type VARCHAR(100) NOT NULL DEFAULT 'video/mp4',
    file_size_bytes BIGINT,

    sha256 CHAR(64),

    duration_ms BIGINT,
    width INTEGER,
    height INTEGER,
    fps NUMERIC(10, 4),

    upload_status VARCHAR(30) NOT NULL DEFAULT 'INITIATED',

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    uploaded_at TIMESTAMPTZ,

    CONSTRAINT chk_videos_file_size
        CHECK (file_size_bytes IS NULL OR file_size_bytes > 0),

    CONSTRAINT chk_videos_duration
        CHECK (duration_ms IS NULL OR duration_ms >= 0),

    CONSTRAINT chk_videos_dimensions
        CHECK (
            (width IS NULL OR width > 0)
            AND
            (height IS NULL OR height > 0)
        ),

    CONSTRAINT chk_videos_fps
        CHECK (fps IS NULL OR fps > 0),

    CONSTRAINT chk_videos_upload_status
        CHECK (upload_status IN (
            'INITIATED',
            'UPLOADING',
            'UPLOADED',
            'FAILED',
            'ABORTED'
        ))
);

COMMENT ON TABLE videos IS
'Stores original video metadata and the lifecycle status of video uploads. Original video binaries are stored in RustFS.';

COMMENT ON COLUMN videos.object_key IS
'RustFS object key for the completed original video. NULL until upload completion.';

COMMENT ON COLUMN videos.sha256 IS
'SHA-256 checksum of the completed original video object.';

COMMENT ON COLUMN videos.upload_status IS
'Upload lifecycle state: INITIATED, UPLOADING, UPLOADED, FAILED or ABORTED.';


-- ============================================================
-- 2. UPLOAD SESSIONS
-- Tracks RustFS multipart upload sessions.
-- A video may have multiple sessions if an upload is restarted.
-- ============================================================

CREATE TABLE IF NOT EXISTS upload_sessions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    video_id UUID NOT NULL
        REFERENCES videos(id) ON DELETE RESTRICT,

    rustfs_upload_id TEXT UNIQUE NOT NULL,
    object_key TEXT NOT NULL,

    part_size_bytes BIGINT NOT NULL,
    expected_parts INTEGER,

    status VARCHAR(30) NOT NULL DEFAULT 'INITIATED',

    expires_at TIMESTAMPTZ NOT NULL,
    completed_at TIMESTAMPTZ,

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT chk_upload_sessions_part_size
        CHECK (part_size_bytes > 0),

    CONSTRAINT chk_upload_sessions_expected_parts
        CHECK (expected_parts IS NULL OR expected_parts > 0),

    CONSTRAINT chk_upload_sessions_status
        CHECK (status IN (
            'INITIATED',
            'UPLOADING',
            'COMPLETING',
            'COMPLETED',
            'FAILED',
            'ABORTED',
            'EXPIRED'
        ))
);

COMMENT ON TABLE upload_sessions IS
'Tracks individual RustFS multipart upload sessions for original videos.';

COMMENT ON COLUMN upload_sessions.rustfs_upload_id IS
'Multipart upload identifier returned by the S3-compatible storage API.';

COMMENT ON COLUMN upload_sessions.expected_parts IS
'Expected number of upload parts calculated from the original video size and configured part size.';


-- ============================================================
-- 3. UPLOAD PARTS
-- Tracks individual multipart upload parts and their ETags.
-- ============================================================

CREATE TABLE IF NOT EXISTS upload_parts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    upload_session_id UUID NOT NULL
        REFERENCES upload_sessions(id) ON DELETE CASCADE,

    part_number INTEGER NOT NULL,

    etag TEXT,
    size_bytes BIGINT,

    status VARCHAR(20) NOT NULL DEFAULT 'PENDING',

    uploaded_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_upload_parts_session_part
        UNIQUE (upload_session_id, part_number),

    CONSTRAINT chk_upload_parts_number
        CHECK (part_number > 0),

    CONSTRAINT chk_upload_parts_size
        CHECK (size_bytes IS NULL OR size_bytes > 0),

    CONSTRAINT chk_upload_parts_status
        CHECK (status IN ('PENDING', 'UPLOADED', 'FAILED'))
);

COMMENT ON TABLE upload_parts IS
'Stores upload-part tracking information, including part numbers, ETags, sizes and upload states.';

COMMENT ON COLUMN upload_parts.etag IS
'ETag returned by RustFS for the uploaded part. It is not assumed to be the whole-file checksum.';


-- ============================================================
-- 4. PROCESSING JOBS
-- Represents one complete processing run for a video.
-- A video may have multiple processing jobs with different
-- configurations or processor versions.
-- ============================================================

CREATE TABLE IF NOT EXISTS processing_jobs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    video_id UUID NOT NULL
        REFERENCES videos(id) ON DELETE RESTRICT,

    CONSTRAINT uq_processing_jobs_video
        UNIQUE (video_id),

    status VARCHAR(30) NOT NULL DEFAULT 'QUEUED',

    segmentation_status VARCHAR(30) NOT NULL DEFAULT 'PENDING',
    segmentation_worker_id VARCHAR(255),
    segmentation_lease_generation BIGINT NOT NULL DEFAULT 0,
    segmentation_lease_expires_at TIMESTAMPTZ,
    segmentation_started_at TIMESTAMPTZ,
    segmentation_completed_at TIMESTAMPTZ,
    segmentation_last_error TEXT,

    config JSONB NOT NULL DEFAULT '{}'::JSONB,

    processor_name VARCHAR(100) NOT NULL DEFAULT 'ffmpeg-opencv',
    processor_version VARCHAR(100),

    extraction_fps NUMERIC(10, 4),

    total_segments INTEGER NOT NULL DEFAULT 0,
    completed_segments INTEGER NOT NULL DEFAULT 0,
    failed_segments INTEGER NOT NULL DEFAULT 0,

    started_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ,

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT chk_processing_jobs_status
        CHECK (status IN (
            'QUEUED',
            'PROCESSING',
            'COMPLETED',
            'FAILED',
            'CANCELLED'
        )),

    CONSTRAINT chk_processing_jobs_segmentation_status
        CHECK (segmentation_status IN (
            'PENDING', 'RUNNING', 'COMPLETED', 'FAILED'
        )),

    CONSTRAINT chk_processing_jobs_segmentation_lease
        CHECK (
            (segmentation_worker_id IS NULL
                AND segmentation_lease_expires_at IS NULL)
            OR
            (segmentation_worker_id IS NOT NULL
                AND segmentation_lease_expires_at IS NOT NULL)
        ),

    CONSTRAINT chk_processing_jobs_counts
        CHECK (
            total_segments >= 0
            AND completed_segments >= 0
            AND failed_segments >= 0
            AND completed_segments <= total_segments
            AND failed_segments <= total_segments
        ),

    CONSTRAINT chk_processing_jobs_fps
        CHECK (extraction_fps IS NULL OR extraction_fps > 0)
);

CREATE INDEX idx_processing_jobs_segmentation_pending
    ON processing_jobs (created_at)
    WHERE segmentation_status = 'PENDING';

CREATE INDEX idx_processing_jobs_segmentation_expired
    ON processing_jobs (segmentation_lease_expires_at)
    WHERE segmentation_status = 'RUNNING';

COMMENT ON TABLE processing_jobs IS
'Represents an execution of the video processing pipeline for a specific video.';

COMMENT ON COLUMN processing_jobs.config IS
'JSONB snapshot of the processing configuration used for this job.';

COMMENT ON COLUMN processing_jobs.extraction_fps IS
'Target frame extraction rate used by the processing job.';


-- ============================================================
-- 5. PROCESSING SEGMENTS
-- Represents logical time-based video segments distributed
-- across Kafka consumers and worker containers.
-- ============================================================

CREATE TABLE IF NOT EXISTS processing_segments (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    processing_job_id UUID NOT NULL
        REFERENCES processing_jobs(id) ON DELETE RESTRICT,

    segment_index INTEGER NOT NULL,

    start_time_ms BIGINT NOT NULL,
    end_time_ms BIGINT NOT NULL,

    status VARCHAR(30) NOT NULL DEFAULT 'PENDING',

    worker_id VARCHAR(255),

    -- Incremented whenever a new worker acquires the segment.
    -- Prevents stale workers from committing results.
    lease_generation BIGINT NOT NULL DEFAULT 0,
    lease_expires_at TIMESTAMPTZ,

    frame_count INTEGER NOT NULL DEFAULT 0,

    output_manifest_key TEXT,

    started_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ,

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_processing_segments_job_index
        UNIQUE (processing_job_id, segment_index),

    CONSTRAINT chk_processing_segments_index
        CHECK (segment_index >= 0),

    CONSTRAINT chk_processing_segments_time
        CHECK (
            start_time_ms >= 0
            AND end_time_ms > start_time_ms
        ),

    CONSTRAINT chk_processing_segments_frame_count
        CHECK (frame_count >= 0),

    CONSTRAINT chk_processing_segments_lease
        CHECK (lease_generation >= 0),

    CONSTRAINT chk_processing_segments_status
        CHECK (status IN (
            'PENDING',
            'PROCESSING',
            'COMPLETED',
            'FAILED',
            'CANCELLED'
        ))
);

COMMENT ON TABLE processing_segments IS
'Stores logical time-based video segments assigned to distributed processing workers.';

COMMENT ON COLUMN processing_segments.start_time_ms IS
'Inclusive logical start timestamp of the segment in the original video, in milliseconds.';

COMMENT ON COLUMN processing_segments.end_time_ms IS
'Exclusive logical end timestamp of the segment in the original video, in milliseconds.';

COMMENT ON COLUMN processing_segments.lease_generation IS
'Monotonically increasing fencing token used to prevent stale worker attempts from committing results.';

COMMENT ON COLUMN processing_segments.output_manifest_key IS
'RustFS object key of the manifest describing the segment processing outputs.';


-- ============================================================
-- 6. PROCESSING ATTEMPTS
-- Keeps the history of each worker execution attempt.
-- Failed attempts are retained for debugging and auditing.
-- ============================================================

CREATE TABLE IF NOT EXISTS processing_attempts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    segment_id UUID NOT NULL
        REFERENCES processing_segments(id) ON DELETE RESTRICT,

    attempt_number INTEGER NOT NULL,

    worker_id VARCHAR(255),

    lease_generation BIGINT NOT NULL,

    status VARCHAR(30) NOT NULL DEFAULT 'RUNNING',

    error_code VARCHAR(100),
    error_message TEXT,

    frames_produced INTEGER NOT NULL DEFAULT 0,

    started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    completed_at TIMESTAMPTZ,

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_processing_attempts_segment_attempt
        UNIQUE (segment_id, attempt_number),

    CONSTRAINT chk_processing_attempts_number
        CHECK (attempt_number > 0),

    CONSTRAINT chk_processing_attempts_generation
        CHECK (lease_generation >= 0),

    CONSTRAINT chk_processing_attempts_frames
        CHECK (frames_produced >= 0),

    CONSTRAINT chk_processing_attempts_status
        CHECK (status IN (
            'RUNNING',
            'COMPLETED',
            'FAILED',
            'CANCELLED'
        ))
);

COMMENT ON TABLE processing_attempts IS
'Maintains an auditable history of worker execution attempts for every processing segment.';

COMMENT ON COLUMN processing_attempts.lease_generation IS
'Fencing token associated with the worker attempt. Must match the active segment lease when committing results.';


-- ============================================================
-- 7. VIDEO ARTIFACTS
-- Registry of binary and manifest artifacts stored in RustFS.
-- ============================================================

CREATE TABLE IF NOT EXISTS video_artifacts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    video_id UUID NOT NULL
        REFERENCES videos(id) ON DELETE RESTRICT,

    processing_job_id UUID
        REFERENCES processing_jobs(id) ON DELETE RESTRICT,

    segment_id UUID
        REFERENCES processing_segments(id) ON DELETE RESTRICT,

    artifact_type VARCHAR(40) NOT NULL,

    object_key TEXT NOT NULL UNIQUE,

    content_type VARCHAR(150),
    size_bytes BIGINT,
    sha256 CHAR(64),

    metadata JSONB NOT NULL DEFAULT '{}'::JSONB,

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT chk_video_artifacts_type
        CHECK (artifact_type IN (
            'RAW_VIDEO',
            'VIDEO_SEGMENT',
            'PROCESSING_MANIFEST',
            'FRAME_IMAGE',
            'FRAME_ARCHIVE'
        )),

    CONSTRAINT chk_video_artifacts_size
        CHECK (size_bytes IS NULL OR size_bytes >= 0)
);

CREATE UNIQUE INDEX uq_video_artifacts_segment
    ON video_artifacts (segment_id, artifact_type)
    WHERE artifact_type = 'VIDEO_SEGMENT';

COMMENT ON TABLE video_artifacts IS
'Catalogs binary files and manifests stored in RustFS, with their checksums and object locations.';

COMMENT ON COLUMN video_artifacts.object_key IS
'Unique RustFS object key. This table stores a reference, not the binary file itself.';

COMMENT ON COLUMN video_artifacts.metadata IS
'Additional artifact metadata such as codec, dimensions, extraction settings or producer information.';


-- ============================================================
-- 8. FRAMES
-- One row represents one extracted frame.
-- Actual image bytes are stored in RustFS.
-- ============================================================

CREATE TABLE IF NOT EXISTS frames (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    video_id UUID NOT NULL
        REFERENCES videos(id) ON DELETE RESTRICT,

    processing_job_id UUID NOT NULL
        REFERENCES processing_jobs(id) ON DELETE RESTRICT,

    segment_id UUID NOT NULL
        REFERENCES processing_segments(id) ON DELETE RESTRICT,

    frame_index INTEGER NOT NULL,

    timestamp_ms BIGINT NOT NULL,

    object_key TEXT NOT NULL UNIQUE,

    sha256 CHAR(64) NOT NULL,

    width INTEGER NOT NULL,
    height INTEGER NOT NULL,

    size_bytes BIGINT,

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_frames_segment_index
        UNIQUE (segment_id, frame_index),

    CONSTRAINT chk_frames_index
        CHECK (frame_index >= 0),

    CONSTRAINT chk_frames_timestamp
        CHECK (timestamp_ms >= 0),

    CONSTRAINT chk_frames_dimensions
        CHECK (width > 0 AND height > 0),

    CONSTRAINT chk_frames_size
        CHECK (size_bytes IS NULL OR size_bytes >= 0)
);

COMMENT ON TABLE frames IS
'Stores searchable metadata for individual extracted video frames. Image bytes are stored in RustFS.';

COMMENT ON COLUMN frames.frame_index IS
'Frame sequence number within its processing segment.';

COMMENT ON COLUMN frames.timestamp_ms IS
'Presentation timestamp of the extracted frame relative to the original video, in milliseconds.';

COMMENT ON COLUMN frames.object_key IS
'RustFS object key for the extracted image.';

COMMENT ON COLUMN frames.sha256 IS
'SHA-256 checksum of the stored frame image.';


-- ============================================================
-- 9. INDEXES
-- Supports dashboard queries, processing workers and
-- reconciliation jobs.
-- ============================================================

CREATE INDEX IF NOT EXISTS idx_videos_upload_status
    ON videos(upload_status);

CREATE INDEX IF NOT EXISTS idx_videos_created_at
    ON videos(created_at DESC);

CREATE INDEX IF NOT EXISTS idx_upload_sessions_video
    ON upload_sessions(video_id);

CREATE INDEX IF NOT EXISTS idx_upload_sessions_expiry
    ON upload_sessions(expires_at)
    WHERE status IN ('INITIATED', 'UPLOADING', 'COMPLETING');

CREATE INDEX IF NOT EXISTS idx_upload_parts_session_status
    ON upload_parts(upload_session_id, status);

CREATE INDEX IF NOT EXISTS idx_processing_jobs_video
    ON processing_jobs(video_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_processing_jobs_status
    ON processing_jobs(status);

CREATE INDEX IF NOT EXISTS idx_processing_segments_status
    ON processing_segments(status, lease_expires_at);

CREATE INDEX IF NOT EXISTS idx_processing_segments_job
    ON processing_segments(processing_job_id, segment_index);

CREATE INDEX IF NOT EXISTS idx_processing_attempts_segment
    ON processing_attempts(segment_id, attempt_number DESC);

CREATE INDEX IF NOT EXISTS idx_video_artifacts_video
    ON video_artifacts(video_id, artifact_type);

CREATE INDEX IF NOT EXISTS idx_frames_video_timestamp
    ON frames(video_id, timestamp_ms);

CREATE INDEX IF NOT EXISTS idx_frames_processing_job
    ON frames(processing_job_id);

CREATE INDEX IF NOT EXISTS idx_frames_segment
    ON frames(segment_id, frame_index);


-- ============================================================
-- END OF PHASE 1 SCHEMA
-- ============================================================
