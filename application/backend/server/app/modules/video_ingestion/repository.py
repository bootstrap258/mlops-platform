from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.video_ingestion.models import (
    Frame,
    ProcessingJob,
    ProcessingSegment,
    Video,
)

async def list_videos(
    db: AsyncSession,
    page: int = 1,
    page_size: int = 10,
    search: str | None = None,
    status: str | None = None,
) -> tuple[list[Video], int]:
    query = select(Video)
    count_query = select(func.count()).select_from(Video)

    if search:
        search_filter = Video.original_filename.ilike(f"%{search}%")
        query = query.where(search_filter)
        count_query = count_query.where(search_filter)

    if status:
        status_filter = Video.upload_status == status.upper()
        query = query.where(status_filter)
        count_query = count_query.where(status_filter)

    total = await db.scalar(count_query)

    query = (
        query.order_by(Video.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )

    result = await db.scalars(query)

    return list(result.all()), total or 0


async def get_video_by_id(
    db: AsyncSession,
    video_id,
) -> Video | None:
    result = await db.execute(
        select(Video).where(Video.id == video_id)
    )
    return result.scalar_one_or_none()



async def list_video_segments(
    db: AsyncSession,
    video_id,
) -> tuple[list[ProcessingSegment], int]:
    query = (
        select(ProcessingSegment)
        .join(
            ProcessingJob,
            ProcessingSegment.processing_job_id == ProcessingJob.id,
        )
        .where(ProcessingJob.video_id == video_id)
        .order_by(
            ProcessingJob.created_at.desc(),
            ProcessingSegment.segment_index.asc(),
        )
    )

    count_query = (
        select(func.count())
        .select_from(ProcessingSegment)
        .join(
            ProcessingJob,
            ProcessingSegment.processing_job_id == ProcessingJob.id,
        )
        .where(ProcessingJob.video_id == video_id)
    )

    total = await db.scalar(count_query)
    result = await db.scalars(query)

    return list(result.all()), total or 0

async def list_video_frames(
    db: AsyncSession,
    video_id,
    page: int = 1,
    page_size: int = 24,
) -> tuple[list[Frame], int]:
    query = select(Frame).where(Frame.video_id == video_id)

    count_query = (
        select(func.count())
        .select_from(Frame)
        .where(Frame.video_id == video_id)
    )

    total = await db.scalar(count_query)

    query = (
        query.order_by(
            Frame.timestamp_ms.asc(),
            Frame.segment_id.asc(),
            Frame.frame_index.asc(),
        )
        .offset((page - 1) * page_size)
        .limit(page_size)
    )

    result = await db.scalars(query)

    return list(result.all()), total or 0