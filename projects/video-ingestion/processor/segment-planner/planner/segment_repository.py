
import uuid
from datetime import datetime, timezone

from sqlalchemy import func, select, update

from planner.database import get_session_factory
from planner.leases import SegmentationLease
from planner.models import (
    OutboxEvent,
    ProcessingJob,
    ProcessingSegment,
    VideoArtifact,
)


async def persist_ready_segment(
    lease: SegmentationLease,
    segment_index: int,
    start_time_ms: int,
    end_time_ms: int,
    object_key: str,
    size_bytes: int,
    sha256: str,
    metadata: dict,
) -> uuid.UUID:
    if segment_index < 0:
        raise ValueError("Segment index cannot be negative")

    if start_time_ms < 0 or end_time_ms <= start_time_ms:
        raise ValueError("Invalid segment time range")

    if size_bytes <= 0:
        raise ValueError("Segment size must be positive")

    if (
        not isinstance(sha256, str)
        or len(sha256) != 64
        or any(char not in "0123456789abcdefABCDEF" for char in sha256)
    ):
        raise ValueError("Invalid SHA-256 checksum")

    if not isinstance(object_key, str) or not object_key.strip():
        raise ValueError("Segment object key cannot be empty")

    if not isinstance(metadata, dict):
        raise ValueError("Segment metadata must be a dictionary")

    segment_id = uuid.uuid4()
    event_id = uuid.uuid4()
    occurred_at = datetime.now(timezone.utc)

    session_factory = get_session_factory()

    async with session_factory() as session:
        async with session.begin():
            job = await session.scalar(
                select(ProcessingJob)
                .where(ProcessingJob.id == lease.job_id)
                .with_for_update()
            )

            if (
                job is None
                or job.segmentation_status != "RUNNING"
                or job.segmentation_worker_id != lease.worker_id
                or job.segmentation_lease_generation != lease.generation
            ):
                raise RuntimeError("Segmentation lease ownership lost")

            lease_valid = await session.scalar(
                select(
                    ProcessingJob.segmentation_lease_expires_at
                    > func.clock_timestamp()
                ).where(ProcessingJob.id == lease.job_id)
            )

            if not lease_valid:
                raise RuntimeError("Segmentation lease expired")

            existing_segment = await session.scalar(
                select(ProcessingSegment).where(
                    ProcessingSegment.processing_job_id == lease.job_id,
                    ProcessingSegment.segment_index == segment_index,
                )
            )

            if existing_segment is not None:
                existing_artifact = await session.scalar(
                    select(VideoArtifact).where(
                        VideoArtifact.segment_id == existing_segment.id,
                        VideoArtifact.artifact_type == "VIDEO_SEGMENT",
                    )
                )

                existing_event = await session.scalar(
                    select(OutboxEvent).where(
                        OutboxEvent.aggregate_id == existing_segment.id,
                        OutboxEvent.event_type == "video.segment.ready",
                    )
                )

                if (
                    existing_artifact is None
                    or existing_artifact.sha256 != sha256
                    or existing_artifact.size_bytes != size_bytes
                    or existing_segment.start_time_ms != start_time_ms
                    or existing_segment.end_time_ms != end_time_ms
                    or existing_event is None
                ):
                    raise RuntimeError(
                        f"Conflicting or incomplete data for segment {segment_index}"
                    )

                return existing_segment.id

            segment = ProcessingSegment(
                id=segment_id,
                processing_job_id=lease.job_id,
                segment_index=segment_index,
                start_time_ms=start_time_ms,
                end_time_ms=end_time_ms,
                status="PENDING",
            )
            session.add(segment)
            await session.flush()

            artifact = VideoArtifact(
                video_id=lease.video_id,
                processing_job_id=lease.job_id,
                segment_id=segment_id,
                artifact_type="VIDEO_SEGMENT",
                object_key=object_key,
                content_type="video/mp4",
                size_bytes=size_bytes,
                sha256=sha256,
                metadata_=metadata,
            )
            session.add(artifact)

            event = OutboxEvent(
                id=event_id,
                aggregate_type="processing_segment",
                aggregate_id=segment_id,
                event_type="video.segment.ready",
                deduplication_key=f"video.segment.ready:{segment_id}",
                event_version=1,
                payload={
                    "event_id": str(event_id),
                    "event_type": "video.segment.ready",
                    "event_version": 1,
                    "aggregate_type": "processing_segment",
                    "aggregate_id": str(segment_id),
                    "occurred_at": occurred_at.isoformat(),
                    "data": {
                        "segment_id": str(segment_id),
                        "processing_job_id": str(lease.job_id),
                        "video_id": str(lease.video_id),
                        "segment_index": segment_index,
                        "start_time_ms": start_time_ms,
                        "end_time_ms": end_time_ms,
                        "segment_object_key": object_key,
                        "extraction_fps": str(job.extraction_fps),
                    },
                },
            )
            session.add(event)

            fence_result = await session.execute(
                update(ProcessingJob)
                .where(
                    ProcessingJob.id == lease.job_id,
                    ProcessingJob.segmentation_status == "RUNNING",
                    ProcessingJob.segmentation_worker_id == lease.worker_id,
                    ProcessingJob.segmentation_lease_generation == lease.generation,
                    ProcessingJob.segmentation_lease_expires_at
                    > func.clock_timestamp(),
                )
                .values(
                    total_segments=ProcessingJob.total_segments + 1,
                )
                .returning(ProcessingJob.id)
            )

            if fence_result.scalar_one_or_none() is None:
                raise RuntimeError(
                    "Segmentation lease lost before segment commit"
                )

            await session.flush()

    return segment_id
