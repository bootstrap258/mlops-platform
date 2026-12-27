from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from datetime import datetime
from uuid import UUID

from app.modules.video_ingestion.models import (
    Frame,
    ProcessingJob,
    OutboxEvent,
    ProcessingSegment,
    UploadPart,
    UploadSession,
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
    video_id: UUID,
    for_update: bool = False,
) -> Video | None:
    query = select(Video).where(Video.id == video_id)

    if for_update:
        query = query.with_for_update()

    result = await db.execute(query)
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

async def create_video(
    db: AsyncSession,
    original_filename: str,
    content_type: str,
    file_size_bytes: int,
) -> Video:
    video = Video(
        original_filename=original_filename,
        content_type=content_type,
        file_size_bytes=file_size_bytes,
        upload_status="INITIATED",
    )

    db.add(video)
    await db.flush()

    return video


async def create_upload_session(
    db: AsyncSession,
    video_id: UUID,
    rustfs_upload_id: str,
    object_key: str,
    part_size_bytes: int,
    expected_parts: int,
    expires_at: datetime,
) -> UploadSession:
    upload_session = UploadSession(
        video_id=video_id,
        rustfs_upload_id=rustfs_upload_id,
        object_key=object_key,
        part_size_bytes=part_size_bytes,
        expected_parts=expected_parts,
        status="INITIATED",
        expires_at=expires_at,
    )

    db.add(upload_session)
    await db.flush()

    return upload_session


async def get_upload_session(
    db: AsyncSession,
    video_id: UUID,
    upload_session_id: UUID,
    for_update: bool = False,
) -> UploadSession | None:
    query = select(UploadSession).where(
        UploadSession.video_id == video_id,
        UploadSession.id == upload_session_id,
    )

    if for_update:
        query = query.with_for_update()

    result = await db.execute(query)

    return result.scalar_one_or_none()


async def create_upload_parts(
    db: AsyncSession,
    upload_session_id: UUID,
    expected_parts: int,
) -> list[UploadPart]:
    parts = [
        UploadPart(
            upload_session_id=upload_session_id,
            part_number=part_number,
            status="PENDING",
        )
        for part_number in range(1, expected_parts + 1)
    ]

    db.add_all(parts)
    await db.flush()

    return parts


async def get_upload_part(
    db: AsyncSession,
    upload_session_id: UUID,
    part_number: int,
) -> UploadPart | None:
    result = await db.execute(
        select(UploadPart).where(
            UploadPart.upload_session_id == upload_session_id,
            UploadPart.part_number == part_number,
        )
    )

    return result.scalar_one_or_none()


async def update_upload_part(
    db: AsyncSession,
    upload_part: UploadPart,
    etag: str,
    size_bytes: int,
    uploaded_at: datetime,
) -> UploadPart:
    upload_part.etag = etag
    upload_part.size_bytes = size_bytes
    upload_part.status = "UPLOADED"
    upload_part.uploaded_at = uploaded_at

    await db.flush()

    return upload_part


async def update_upload_session_status(
    db: AsyncSession,
    upload_session: UploadSession,
    status: str,
    completed_at: datetime | None = None,
) -> UploadSession:
    upload_session.status = status
    upload_session.completed_at = completed_at

    await db.flush()

    return upload_session


async def update_video_upload_status(
    db: AsyncSession,
    video: Video,
    status: str,
    object_key: str | None = None,
    file_size_bytes: int | None = None,
    uploaded_at: datetime | None = None,
) -> Video:
    video.upload_status = status

    if object_key is not None:
        video.object_key = object_key

    if file_size_bytes is not None:
        video.file_size_bytes = file_size_bytes

    if uploaded_at is not None:
        video.uploaded_at = uploaded_at

    await db.flush()

    return video


async def list_upload_parts(
    db: AsyncSession,
    upload_session_id: UUID,
) -> list[UploadPart]:
    result = await db.scalars(
        select(UploadPart)
        .where(UploadPart.upload_session_id == upload_session_id)
        .order_by(UploadPart.part_number.asc())
    )

    return list(result.all())

async def create_outbox_event(
    db: AsyncSession,
    event_id: UUID,
    aggregate_type: str,
    aggregate_id: UUID,
    event_type: str,
    deduplication_key: str,
    payload: dict,
    event_version: int = 1,
) -> OutboxEvent:
    event = OutboxEvent(
        id=event_id,
        aggregate_type=aggregate_type,
        aggregate_id=aggregate_id,
        event_type=event_type,
        deduplication_key=deduplication_key,
        event_version=event_version,
        payload=payload,
    )

    db.add(event)
    await db.flush()

    return event