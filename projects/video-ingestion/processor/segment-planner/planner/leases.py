
import asyncio
import logging
import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import and_, func, or_, select, update

from planner.config import get_settings
from planner.database import get_session_factory
from planner.models import ProcessingJob, ProcessingSegment

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class SegmentationLease:
    job_id: uuid.UUID
    video_id: uuid.UUID
    worker_id: str
    generation: int
    object_key: str
    segment_duration_ms: int
    expires_at: datetime


async def claim_segmentation_job(
    worker_id: str,
) -> SegmentationLease | None:
    settings = get_settings()
    session_factory = get_session_factory()

    async with session_factory() as session:
        async with session.begin():
            job = await session.scalar(
                select(ProcessingJob)
                .where(
                    or_(
                        ProcessingJob.segmentation_status == "PENDING",
                        and_(
                            ProcessingJob.segmentation_status == "RUNNING",
                            ProcessingJob.segmentation_lease_expires_at
                            < func.clock_timestamp(),
                        ),
                    )
                )
                .order_by(ProcessingJob.created_at)
                .limit(1)
                .with_for_update(skip_locked=True)
            )

            if job is None:
                return None

            object_key = (
                job.config.get("source_object_key")
                if isinstance(job.config, dict)
                else None
            )

            if not isinstance(object_key, str) or not object_key.strip():
                raise ValueError(
                    f"Invalid source object key for job {job.id}"
                )

            segment_duration_ms = (
                job.config.get("segment_duration_ms")
                if isinstance(job.config, dict)
                else None
            )

            if (
                not isinstance(segment_duration_ms, int)
                or isinstance(segment_duration_ms, bool)
                or segment_duration_ms <= 0
            ):
                raise ValueError(
                    f"Invalid segment duration for job {job.id}"
                )

            result = await session.execute(
                update(ProcessingJob)
                .where(ProcessingJob.id == job.id)
                .values(
                    segmentation_status="RUNNING",
                    segmentation_worker_id=worker_id,
                    segmentation_lease_generation=(
                        ProcessingJob.segmentation_lease_generation + 1
                    ),
                    segmentation_lease_expires_at=(
                        func.clock_timestamp()
                        + func.make_interval(
                            0, 0, 0, 0, 0, 0,
                            settings.segmentation_lease_seconds,
                        )
                    ),
                    segmentation_started_at=func.coalesce(
                        ProcessingJob.segmentation_started_at,
                        func.clock_timestamp(),
                    ),
                    segmentation_last_error=None,
                    status="PROCESSING",
                )
                .returning(
                    ProcessingJob.id,
                    ProcessingJob.video_id,
                    ProcessingJob.segmentation_lease_generation,
                    ProcessingJob.segmentation_lease_expires_at,
                )
            )

            claimed = result.one()

            return SegmentationLease(
                job_id=claimed.id,
                video_id=claimed.video_id,
                worker_id=worker_id,
                generation=claimed.segmentation_lease_generation,
                object_key=object_key,
                expires_at=claimed.segmentation_lease_expires_at,
                segment_duration_ms=segment_duration_ms,
            )


async def renew_segmentation_lease(
    lease: SegmentationLease,
) -> datetime | None:
    settings = get_settings()
    session_factory = get_session_factory()

    async with session_factory() as session:
        async with session.begin():
            result = await session.execute(
                update(ProcessingJob)
                .where(
                    ProcessingJob.id == lease.job_id,
                    ProcessingJob.segmentation_status == "RUNNING",
                    ProcessingJob.segmentation_worker_id == lease.worker_id,
                    ProcessingJob.segmentation_lease_generation
                    == lease.generation,
                    ProcessingJob.segmentation_lease_expires_at
                    > func.clock_timestamp(),
                )
                .values(
                    segmentation_lease_expires_at=(
                        func.clock_timestamp()
                        + func.make_interval(
                            0, 0, 0, 0, 0, 0,
                            settings.segmentation_lease_seconds,
                        )
                    )
                )
                .returning(
                    ProcessingJob.segmentation_lease_expires_at
                )
            )

            return result.scalar_one_or_none()



async def complete_segmentation_job(
    lease: SegmentationLease,
    total_segments: int,
) -> bool:
    if total_segments <= 0:
        raise ValueError("Total segments must be positive")

    session_factory = get_session_factory()

    async with session_factory() as session:
        async with session.begin():
            # Lock the job and verify the current lease owner.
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
                return False

            lease_valid = await session.scalar(
                select(
                    ProcessingJob.segmentation_lease_expires_at
                    > func.clock_timestamp()
                ).where(ProcessingJob.id == lease.job_id)
            )

            if not lease_valid:
                return False

            persisted_count = await session.scalar(
                select(func.count(ProcessingSegment.id)).where(
                    ProcessingSegment.processing_job_id == lease.job_id
                )
            )

            if persisted_count != total_segments:
                raise RuntimeError(
                    f"Segment count mismatch for job {lease.job_id}: "
                    f"FFmpeg produced {total_segments}, "
                    f"database contains {persisted_count}"
                )

            job.segmentation_status = "COMPLETED"
            job.segmentation_worker_id = None
            job.segmentation_lease_expires_at = None
            job.segmentation_completed_at = func.clock_timestamp()
            job.segmentation_last_error = None
            job.total_segments = total_segments

            return True



async def fail_segmentation_job(
    lease: SegmentationLease,
    error: str,
) -> bool:
    session_factory = get_session_factory()

    async with session_factory() as session:
        async with session.begin():
            result = await session.execute(
                update(ProcessingJob)
                .where(
                    ProcessingJob.id == lease.job_id,
                    ProcessingJob.segmentation_status == "RUNNING",
                    ProcessingJob.segmentation_worker_id == lease.worker_id,
                    ProcessingJob.segmentation_lease_generation
                    == lease.generation,
                    ProcessingJob.segmentation_lease_expires_at
                    > func.clock_timestamp(),
                )
                .values(
                    segmentation_status="FAILED",
                    segmentation_worker_id=None,
                    segmentation_lease_expires_at=None,
                    segmentation_last_error=error[:4000],
                    status="FAILED",
                )
            )

            return result.rowcount == 1


async def monitor_segmentation_lease(
    lease: SegmentationLease,
    lost_event: asyncio.Event,
) -> None:
    settings = get_settings()

    while not lost_event.is_set():
        try:
            await asyncio.wait_for(
                lost_event.wait(),
                timeout=settings.segmentation_heartbeat_seconds,
            )
            return
        except asyncio.TimeoutError:
            pass

        try:
            expires_at = await renew_segmentation_lease(lease)
        except Exception:
            logger.exception(
                "Lease renewal failed for job %s",
                lease.job_id,
            )
            lost_event.set()
            return

        if expires_at is None:
            logger.warning(
                "Lease lost for job %s, generation %s",
                lease.job_id,
                lease.generation,
            )
            lost_event.set()
            return
