import uuid

from sqlalchemy import select

from planner.config import get_settings
from planner.database import get_session_factory
from planner.models import ProcessingJob, Video

def validate_upload_event(event: dict) -> tuple[uuid.UUID, str]:
    if not isinstance(event, dict):
        raise ValueError("Event must be a JSON object")

    if event.get("event_type") != "video.upload.completed":
        raise ValueError("Unsupported event type")

    if event.get("event_version") != 1:
        raise ValueError("Unsupported event version")

    if event.get("aggregate_type") != "video":
        raise ValueError("Invalid aggregate type")

    try:
        event_id = uuid.UUID(event["event_id"])
        aggregate_id = uuid.UUID(event["aggregate_id"])
        video_id = uuid.UUID(event["data"]["video_id"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("Invalid event identifiers") from exc

    if aggregate_id != video_id:
        raise ValueError("Aggregate ID does not match video ID")

    object_key = event["data"].get("object_key")
    if not isinstance(object_key, str) or not object_key.strip():
        raise ValueError("Invalid video object key")

    return video_id, object_key


async def process_upload_event(event: dict) -> str:
    settings = get_settings()
    video_id, object_key = validate_upload_event(event)

    session_factory = get_session_factory()

    async with session_factory() as session:
        async with session.begin():
            video = await session.scalar(
                select(Video)
                .where(Video.id == video_id)
                .with_for_update()
            )

            if video is None:
                raise ValueError(f"Video not found: {video_id}")

            if video.upload_status != "UPLOADED":
                raise ValueError(
                    f"Video is not uploaded: {video.upload_status}"
                )

            if video.object_key != object_key:
                raise ValueError(
                    "Event object key does not match video"
                )

            existing_job = await session.scalar(
                select(ProcessingJob).where(
                    ProcessingJob.video_id == video_id
                )
            )

            if existing_job:
                return "duplicate"

            job = ProcessingJob(
                video_id=video_id,
                status="QUEUED",
                segmentation_status="PENDING",
                config={
                    "segment_duration_ms": settings.segment_duration_ms,
                    "extraction_fps": str(settings.extraction_fps),
                    "segmentation_method": "ffmpeg_segment_muxer",
                    "segmentation_mode": "stream_copy",
                    "source_object_key": object_key,
                },
                extraction_fps=settings.extraction_fps,
                total_segments=0,
            )

            session.add(job)
            await session.flush()

    return "created"