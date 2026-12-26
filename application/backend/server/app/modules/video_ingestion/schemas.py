from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class VideoResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    original_filename: str
    object_key: str | None
    content_type: str
    file_size_bytes: int | None
    sha256: str | None
    duration_ms: int | None
    width: int | None
    height: int | None
    fps: Decimal | None
    upload_status: str
    created_at: datetime
    updated_at: datetime
    uploaded_at: datetime | None


class VideoListResponse(BaseModel):
    items: list[VideoResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class ProcessingSegmentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    processing_job_id: UUID
    segment_index: int
    start_time_ms: int
    end_time_ms: int
    status: str
    worker_id: str | None
    lease_generation: int
    lease_expires_at: datetime | None
    frame_count: int
    output_manifest_key: str | None
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime
    updated_at: datetime


class ProcessingSegmentListResponse(BaseModel):
    items: list[ProcessingSegmentResponse]
    total: int

class FrameResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    video_id: UUID
    processing_job_id: UUID
    segment_id: UUID
    frame_index: int
    timestamp_ms: int
    object_key: str
    sha256: str
    width: int
    height: int
    size_bytes: int | None
    created_at: datetime


class FrameListResponse(BaseModel):
    items: list[FrameResponse]
    total: int
    page: int
    page_size: int
    total_pages: int

class UploadInitiateRequest(BaseModel):
    original_filename: str
    content_type: str = "video/mp4"
    file_size_bytes: int


class UploadInitiateResponse(BaseModel):
    video_id: UUID
    upload_session_id: UUID
    object_key: str
    part_size_bytes: int
    expected_parts: int
    expires_at: datetime


class UploadPartUrlResponse(BaseModel):
    upload_session_id: UUID
    part_number: int
    upload_url: str
    expires_in_seconds: int


class UploadSessionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    video_id: UUID
    part_size_bytes: int
    expected_parts: int | None
    status: str
    expires_at: datetime
    completed_at: datetime | None


class UploadCompleteRequest(BaseModel):
    pass


class UploadCompleteResponse(BaseModel):
    video_id: UUID
    upload_session_id: UUID
    upload_status: str
    object_key: str
    file_size_bytes: int


class UploadAbortResponse(BaseModel):
    video_id: UUID
    upload_session_id: UUID
    upload_status: str