
import asyncio
import hashlib
import logging
import socket
import tempfile
import uuid
from pathlib import Path

from sqlalchemy import func, select

from planner.config import get_settings
from planner.database import get_session_factory
from planner.leases import (
    SegmentationLease,
    claim_segmentation_job,
    complete_segmentation_job,
    fail_segmentation_job,
    monitor_segmentation_lease,
)
from planner.models import ProcessingJob, Video
from planner.segment_repository import persist_ready_segment
from planner.segmentation import run_progressive_segmentation
from planner.storage import (
    download_object,
    get_object_metadata,
    upload_segment,
)
from planner.video_probe import probe_video_file

logger = logging.getLogger(__name__)


def calculate_sha256(path: Path) -> str:
    digest = hashlib.sha256()

    with path.open("rb") as file:
        while chunk := file.read(1024 * 1024):
            digest.update(chunk)

    return digest.hexdigest()


async def update_video_metadata(
    lease: SegmentationLease,
    metadata: dict,
) -> None:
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

            video = await session.scalar(
                select(Video)
                .where(Video.id == lease.video_id)
                .with_for_update()
            )

            if video is None:
                raise RuntimeError("Video record not found")

            video.duration_ms = metadata["duration_ms"]
            video.width = metadata["width"]
            video.height = metadata["height"]
            video.fps = metadata["fps"]


async def process_segmentation_job(
    lease: SegmentationLease,
) -> None:
    lost_event = asyncio.Event()

    monitor_task = asyncio.create_task(
        monitor_segmentation_lease(lease, lost_event)
    )

    try:
        with tempfile.TemporaryDirectory(
            prefix=f"segment-{lease.job_id}-"
        ) as temporary_directory:
            work_dir = Path(temporary_directory)
            source_path = work_dir / "source.mp4"
            output_dir = work_dir / "segments"

            logger.info(
                "Downloading source video for job %s",
                lease.job_id,
            )

            await asyncio.to_thread(
                download_object,
                lease.object_key,
                str(source_path),
            )

            if lost_event.is_set():
                raise RuntimeError("Segmentation lease lost")

            metadata = await asyncio.to_thread(
                probe_video_file,
                source_path,
            )

            await update_video_metadata(lease, metadata)

            segment_duration_ms = lease.segment_duration_ms

            async def on_segment(
                segment_index: int,
                segment_path: Path,
                start_time_ms: int,
                end_time_ms: int,
            ) -> None:
                if lost_event.is_set():
                    raise RuntimeError("Segmentation lease lost")

                size_bytes = segment_path.stat().st_size

                if size_bytes <= 0:
                    raise RuntimeError("FFmpeg produced an empty segment")

                sha256 = await asyncio.to_thread(
                    calculate_sha256,
                    segment_path,
                )

                attempt_id = uuid.uuid4()

                object_key = (
                    f"videos/{lease.video_id}/processing/"
                    f"{lease.job_id}/segments/{segment_index:06d}/"
                    f"attempts/{lease.generation}/{attempt_id}/segment.mp4"
                )

                await asyncio.to_thread(
                    upload_segment,
                    str(segment_path),
                    object_key,
                )

                remote_metadata = await asyncio.to_thread(
                    get_object_metadata,
                    object_key,
                )

                if remote_metadata.get("ContentLength") != size_bytes:
                    raise RuntimeError(
                        f"RustFS size verification failed for segment "
                        f"{segment_index}"
                    )

                if lost_event.is_set():
                    raise RuntimeError("Segmentation lease lost")

                await persist_ready_segment(
                    lease=lease,
                    segment_index=segment_index,
                    start_time_ms=start_time_ms,
                    end_time_ms=end_time_ms,
                    object_key=object_key,
                    size_bytes=size_bytes,
                    sha256=sha256,
                    metadata={
                        "segmentation_method": "ffmpeg_segment_muxer",
                        "segmentation_mode": "stream_copy",
                        "segment_duration_target_ms": segment_duration_ms,
                        "lease_generation": lease.generation,
                        "sha256": sha256,
                    },
                )

                logger.info(
                    "Segment persisted: job=%s index=%s size=%s",
                    lease.job_id,
                    segment_index,
                    size_bytes,
                )

            total_segments = await run_progressive_segmentation(
                source_path=source_path,
                output_dir=output_dir,
                segment_duration_ms=segment_duration_ms,
                on_segment=on_segment,
                stop_event=lost_event,
            )

            if lost_event.is_set():
                raise RuntimeError("Segmentation lease lost")

            if total_segments == 0:
                raise RuntimeError("FFmpeg produced no segments")

            completed = await complete_segmentation_job(
                lease,
                total_segments,
            )

            if not completed:
                raise RuntimeError(
                    "Could not complete job: segmentation lease lost"
                )

            logger.info(
                "Segmentation completed: job=%s segments=%s",
                lease.job_id,
                total_segments,
            )

    except asyncio.CancelledError:
        raise

    except Exception as exc:
        if not lost_event.is_set():
            logger.exception(
                "Segmentation failed for job %s",
                lease.job_id,
            )

            try:
                await fail_segmentation_job(lease, str(exc))
            except Exception:
                logger.exception(
                    "Could not persist segmentation failure for job %s",
                    lease.job_id,
                )

        raise

    finally:
        lost_event.set()
        monitor_task.cancel()

        await asyncio.gather(
            monitor_task,
            return_exceptions=True,
        )


async def run_segmentation_worker() -> None:
    settings = get_settings()

    worker_id = f"{socket.gethostname()}-{uuid.uuid4()}"

    logger.info("Segmentation worker started: %s", worker_id)

    while True:
        lease = await claim_segmentation_job(worker_id)

        if lease is None:
            await asyncio.sleep(settings.segmentation_poll_seconds)
            continue

        try:
            await process_segmentation_job(lease)

        except Exception:
            logger.exception(
                "Worker could not process job %s",
                lease.job_id,
            )
