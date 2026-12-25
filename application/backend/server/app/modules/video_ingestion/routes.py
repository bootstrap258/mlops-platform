from math import ceil
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db

from app.modules.video_ingestion.repository import (
    get_video_by_id,
    list_video_frames,
    list_video_segments,
    list_videos,
)
from app.modules.video_ingestion.schemas import (
    FrameListResponse,
    ProcessingSegmentListResponse,
    VideoListResponse,
    VideoResponse,
)

router = APIRouter(prefix="/videos", tags=["Video Ingestion"])


@router.get("", response_model=VideoListResponse)
async def read_videos(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10, ge=1, le=100),
    search: str | None = Query(default=None, max_length=500),
    status: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
):
    videos, total = await list_videos(
        db=db,
        page=page,
        page_size=page_size,
        search=search,
        status=status,
    )

    return VideoListResponse(
        items=videos,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=ceil(total / page_size) if total else 0,
    )


@router.get("/{video_id}", response_model=VideoResponse)
async def read_video(
    video_id: UUID,
    db: AsyncSession = Depends(get_db),
):
    video = await get_video_by_id(db, video_id)

    if video is None:
        raise HTTPException(
            status_code=404,
            detail="Video not found",
        )

    return video


@router.get(
    "/{video_id}/segments",
    response_model=ProcessingSegmentListResponse,
)
async def read_video_segments(
    video_id: UUID,
    db: AsyncSession = Depends(get_db),
):
    video = await get_video_by_id(db, video_id)

    if video is None:
        raise HTTPException(
            status_code=404,
            detail="Video not found",
        )

    segments, total = await list_video_segments(
        db=db,
        video_id=video_id,
    )

    return ProcessingSegmentListResponse(
        items=segments,
        total=total,
    )

@router.get(
    "/{video_id}/frames",
    response_model=FrameListResponse,
)
async def read_video_frames(
    video_id: UUID,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=24, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
):
    video = await get_video_by_id(db, video_id)

    if video is None:
        raise HTTPException(
            status_code=404,
            detail="Video not found",
        )

    frames, total = await list_video_frames(
        db=db,
        video_id=video_id,
        page=page,
        page_size=page_size,
    )

    return FrameListResponse(
        items=frames,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=ceil(total / page_size) if total else 0,
    )