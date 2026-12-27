import logging
from datetime import datetime, timedelta, timezone
from math import ceil
from pathlib import PurePath
from uuid import UUID, uuid4

from botocore.exceptions import ClientError
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.config import get_settings
from app.modules.video_ingestion import repository
from app.modules.video_ingestion.schemas import (
    UploadCompleteResponse,
    UploadInitiateRequest,
    UploadInitiateResponse,
    UploadPartUrlResponse,
)
from app.modules.video_ingestion.storage_service import video_storage_service

logger = logging.getLogger(__name__)

settings = get_settings()

COMPLETION_LEASE_DURATION = timedelta(minutes=10)


async def initiate_video_upload(
    db: AsyncSession,
    request: UploadInitiateRequest,
) -> UploadInitiateResponse:
    filename = request.original_filename.strip()
    filename = PurePath(filename.replace("\\", "/")).name

    if not filename or len(filename) > 500:
        raise ValueError("Invalid video filename.")

    if request.content_type != "video/mp4":
        raise ValueError("Only video/mp4 files are supported.")

    if not 0 < request.file_size_bytes <= settings.max_video_size_bytes:
        raise ValueError(
            f"Video size must be between 1 byte and "
            f"{settings.max_video_size_bytes} bytes."
        )

    part_size = settings.multipart_part_size_bytes
    expected_parts = ceil(request.file_size_bytes / part_size)

    upload_id: str | None = None
    object_key: str | None = None

    try:
        async with db.begin():
            video = await repository.create_video(
                db=db,
                original_filename=filename,
                content_type=request.content_type,
                file_size_bytes=request.file_size_bytes,
            )

            object_key = f"videos/{video.id}/source.mp4"

            upload_id = await video_storage_service.initiate_multipart_upload(
                object_key=object_key,
                content_type=request.content_type,
            )

            expires_at = datetime.now(timezone.utc) + timedelta(
                seconds=settings.multipart_url_expiry_seconds
            )

            upload_session = await repository.create_upload_session(
                db=db,
                video_id=video.id,
                rustfs_upload_id=upload_id,
                object_key=object_key,
                part_size_bytes=part_size,
                expected_parts=expected_parts,
                expires_at=expires_at,
            )

            await repository.create_upload_parts(
                db=db,
                upload_session_id=upload_session.id,
                expected_parts=expected_parts,
            )

            await repository.update_video_upload_status(
                db=db,
                video=video,
                status="UPLOADING",
                object_key=object_key,
            )

        return UploadInitiateResponse(
            video_id=video.id,
            upload_session_id=upload_session.id,
            object_key=object_key,
            part_size_bytes=part_size,
            expected_parts=expected_parts,
            expires_at=expires_at,
        )

    except Exception:
        if upload_id is not None and object_key is not None:
            try:
                await video_storage_service.abort_multipart_upload(
                    object_key=object_key,
                    upload_id=upload_id,
                )
            except Exception:
                logger.exception(
                    "Failed to abort RustFS multipart upload after "
                    "database persistence failure. Upload ID: %s",
                    upload_id,
                )

        raise


async def generate_video_part_upload_url(
    db: AsyncSession,
    video_id: UUID,
    upload_session_id: UUID,
    part_number: int,
) -> UploadPartUrlResponse:
    upload_session = await repository.get_upload_session(
        db=db,
        video_id=video_id,
        upload_session_id=upload_session_id,
    )

    if upload_session is None:
        raise LookupError("Upload session not found.")

    if upload_session.status not in {"INITIATED", "UPLOADING"}:
        raise RuntimeError(
            f"Cannot upload parts when session status is "
            f"{upload_session.status}."
        )

    now = datetime.now(timezone.utc)

    remaining_seconds = int(
        (upload_session.expires_at - now).total_seconds()
    )

    if remaining_seconds <= 0:
        raise TimeoutError("Upload session has expired.")

    if (
        upload_session.expected_parts is None
        or not 1 <= part_number <= upload_session.expected_parts
    ):
        raise ValueError("Invalid upload part number.")

    upload_part = await repository.get_upload_part(
        db=db,
        upload_session_id=upload_session.id,
        part_number=part_number,
    )

    if upload_part is None:
        raise LookupError("Upload part not found.")

    expires_in_seconds = min(
        settings.multipart_url_expiry_seconds,
        remaining_seconds,
    )

    upload_url = await video_storage_service.generate_part_upload_url(
        object_key=upload_session.object_key,
        upload_id=upload_session.rustfs_upload_id,
        part_number=part_number,
        expires_in_seconds=expires_in_seconds,
    )

    return UploadPartUrlResponse(
        upload_session_id=upload_session.id,
        part_number=part_number,
        upload_url=upload_url,
        expires_in_seconds=expires_in_seconds,
    )

def _is_missing_object_error(exc: ClientError) -> bool:
    error = exc.response.get("Error", {})
    metadata = exc.response.get("ResponseMetadata", {})

    return (
        error.get("Code") in {
            "404",
            "NoSuchKey",
            "NotFound",
            "NoSuchObject",
        }
        or metadata.get("HTTPStatusCode") == 404
    )


def _build_upload_complete_response(
    video,
    upload_session,
) -> UploadCompleteResponse:
    return UploadCompleteResponse(
        video_id=video.id,
        upload_session_id=upload_session.id,
        upload_status=video.upload_status,
        object_key=video.object_key,
        file_size_bytes=video.file_size_bytes,
    )


async def _release_completion_claim(
    db: AsyncSession,
    video_id: UUID,
    upload_session_id: UUID,
    completion_token: UUID,
) -> None:
    async with db.begin():
        session = await repository.get_upload_session(
            db=db,
            video_id=video_id,
            upload_session_id=upload_session_id,
            for_update=True,
        )

        if (
            session is not None
            and session.status == "COMPLETING"
            and session.completion_token == completion_token
        ):
            session.status = "UPLOADING"
            session.completion_token = None
            session.completion_lease_expires_at = None

            await db.flush()

async def complete_video_upload(
    db: AsyncSession,
    video_id: UUID,
    upload_session_id: UUID,
) -> UploadCompleteResponse:
    # ---------------------------------------------------------
    # 1. Acquire a completion lease.
    # This must be the first database operation in this function.
    # ---------------------------------------------------------
    now = datetime.now(timezone.utc)
    completion_token = uuid4()

    async with db.begin():
        upload_session = await repository.get_upload_session(
            db=db,
            video_id=video_id,
            upload_session_id=upload_session_id,
            for_update=True,
        )

        if upload_session is None:
            raise LookupError("Upload session not found.")

        video = await repository.get_video_by_id(
            db=db,
            video_id=video_id,
            for_update=True,
        )

        if video is None:
            raise LookupError("Video not found.")

        if upload_session.status == "COMPLETED":
            return _build_upload_complete_response(
                video,
                upload_session,
            )

        if upload_session.status == "COMPLETING":
            lease_expiry = upload_session.completion_lease_expires_at

            if lease_expiry is not None and lease_expiry > now:
                raise RuntimeError(
                    "Another request is currently completing this upload."
                )

        elif upload_session.status not in {"INITIATED", "UPLOADING"}:
            raise RuntimeError(
                f"Cannot complete upload with session status "
                f"{upload_session.status}."
            )

        upload_session.status = "COMPLETING"
        upload_session.completion_token = completion_token
        upload_session.completion_lease_expires_at = (
            now + COMPLETION_LEASE_DURATION
        )

        if upload_session.completion_started_at is None:
            upload_session.completion_started_at = now

        await db.flush()

        # Capture values needed outside the transaction.
        object_key = upload_session.object_key
        rustfs_upload_id = upload_session.rustfs_upload_id
        expected_parts = upload_session.expected_parts
        part_size = upload_session.part_size_bytes
        expected_file_size = video.file_size_bytes

    # ---------------------------------------------------------
    # 2. Check whether RustFS already assembled the object.
    # This handles a crash after object completion but before
    # PostgreSQL was updated.
    # ---------------------------------------------------------
    object_exists = False
    actual_size = None

    try:
        head = await video_storage_service.head_object(
            object_key=object_key,
        )
        object_exists = True
        actual_size = head["ContentLength"]

    except ClientError as exc:
        if not _is_missing_object_error(exc):
            raise

    if object_exists:
        if actual_size != expected_file_size:
            raise RuntimeError(
                f"Existing object size mismatch. Expected "
                f"{expected_file_size}, received {actual_size}."
            )

    else:
        # -----------------------------------------------------
        # 3. Retrieve and validate the actual uploaded parts.
        # -----------------------------------------------------
        try:
            if expected_parts is None:
                raise ValueError(
                    "Expected upload part count is missing."
                )

            parts = await video_storage_service.list_uploaded_parts(
                object_key=object_key,
                upload_id=rustfs_upload_id,
            )

            parts.sort(key=lambda part: part["PartNumber"])

            actual_numbers = [
                part["PartNumber"] for part in parts
            ]

            expected_numbers = list(
                range(1, expected_parts + 1)
            )

            if actual_numbers != expected_numbers:
                raise ValueError(
                    "Uploaded parts are incomplete or have "
                    "invalid part numbers."
                )

            total_bytes = 0
            reconciled_parts = []

            for index, part in enumerate(parts):
                part_number = part["PartNumber"]
                size_bytes = part["Size"]
                etag = part.get("ETag")

                if not etag or size_bytes <= 0:
                    raise ValueError(
                        f"Part {part_number} has invalid metadata."
                    )

                is_final_part = index == len(parts) - 1

                if not is_final_part and size_bytes != part_size:
                    raise ValueError(
                        f"Part {part_number} must be exactly "
                        f"{part_size} bytes."
                    )

                if is_final_part and size_bytes > part_size:
                    raise ValueError(
                        "Final part exceeds the configured part size."
                    )

                reconciled_parts.append({
                    "PartNumber": part_number,
                    "ETag": etag,
                    "Size": size_bytes,
                })

                total_bytes += size_bytes

            if total_bytes != expected_file_size:
                raise ValueError(
                    f"Uploaded size mismatch. Expected "
                    f"{expected_file_size}, received {total_bytes}."
                )

        except (ValueError, LookupError):
            await _release_completion_claim(
                db,
                video_id,
                upload_session_id,
                completion_token,
            )
            raise

        # -----------------------------------------------------
        # 4. Persist reconciled part metadata.
        # Verify that this request still owns the lease.
        # -----------------------------------------------------
        async with db.begin():
            locked_session = await repository.get_upload_session(
                db=db,
                video_id=video_id,
                upload_session_id=upload_session_id,
                for_update=True,
            )

            if (
                locked_session is None
                or locked_session.status != "COMPLETING"
                or locked_session.completion_token != completion_token
            ):
                raise RuntimeError(
                    "Multipart completion lease was lost."
                )

            for part in reconciled_parts:
                upload_part = await repository.get_upload_part(
                    db=db,
                    upload_session_id=upload_session_id,
                    part_number=part["PartNumber"],
                )

                if upload_part is None:
                    raise LookupError(
                        f"Database record for part "
                        f"{part['PartNumber']} not found."
                    )

                await repository.update_upload_part(
                    db=db,
                    upload_part=upload_part,
                    etag=part["ETag"],
                    size_bytes=part["Size"],
                    uploaded_at=datetime.now(timezone.utc),
                )

        # -----------------------------------------------------
        # 5. Complete the multipart object.
        # If RustFS says NoSuchUpload, check whether another
        # request already completed it.
        # -----------------------------------------------------
        try:
            await video_storage_service.complete_multipart_upload(
                object_key=object_key,
                upload_id=rustfs_upload_id,
                parts=reconciled_parts,
            )

        except ClientError as exc:
            error_code = exc.response.get("Error", {}).get("Code")

            if error_code != "NoSuchUpload":
                raise

            logger.warning(
                "RustFS reported NoSuchUpload for video %s; "
                "checking whether the object was already completed.",
                video_id,
            )

        # Verify the completed object.
        head = await video_storage_service.head_object(
            object_key=object_key,
        )

        actual_size = head["ContentLength"]

        if actual_size != expected_file_size:
            raise RuntimeError(
                f"Final object size mismatch. Expected "
                f"{expected_file_size}, received {actual_size}."
            )

    # ---------------------------------------------------------
    # 6. Finalize PostgreSQL state.
    # The completion token prevents a stale worker from committing.
    # ---------------------------------------------------------
    uploaded_at = datetime.now(timezone.utc)

    async with db.begin():
        locked_session = await repository.get_upload_session(
            db=db,
            video_id=video_id,
            upload_session_id=upload_session_id,
            for_update=True,
        )

        locked_video = await repository.get_video_by_id(
            db=db,
            video_id=video_id,
            for_update=True,
        )

        if (
            locked_session is None
            or locked_video is None
            or locked_session.status != "COMPLETING"
            or locked_session.completion_token != completion_token
        ):
            raise RuntimeError(
                "Completion lease was lost; database finalization "
                "was rejected."
            )

        await repository.update_upload_session_status(
            db=db,
            upload_session=locked_session,
            status="COMPLETED",
            completed_at=uploaded_at,
        )

        locked_session.completion_token = None
        locked_session.completion_lease_expires_at = None

        await repository.update_video_upload_status(
            db=db,
            video=locked_video,
            status="UPLOADED",
            object_key=object_key,
            file_size_bytes=actual_size,
            uploaded_at=uploaded_at,
        )

        event_id = uuid4()

        await repository.create_outbox_event(
            db=db,
            event_id=event_id,
            aggregate_type="video",
            aggregate_id=locked_video.id,
            event_type="video.upload.completed",
            deduplication_key=(
                f"video.upload.completed:{locked_video.id}"
            ),
            event_version=1,
            payload={
                "event_id": str(event_id),
                "event_type": "video.upload.completed",
                "event_version": 1,
                "aggregate_type": "video",
                "aggregate_id": str(locked_video.id),
                "occurred_at": uploaded_at.isoformat(),
                "data": {
                    "video_id": str(locked_video.id),
                    "original_filename": locked_video.original_filename,
                    "object_key": object_key,
                    "file_size_bytes": actual_size,
                    "content_type": locked_video.content_type,
                },
            },
        )

        return _build_upload_complete_response(
            locked_video,
            locked_session,
        )

def _is_missing_object_error(exc: ClientError) -> bool:
    error = exc.response.get("Error", {})
    metadata = exc.response.get("ResponseMetadata", {})

    return (
        error.get("Code") in {
            "404",
            "NoSuchKey",
            "NotFound",
            "NoSuchObject",
        }
        or metadata.get("HTTPStatusCode") == 404
    )


def _build_upload_complete_response(
    video,
    upload_session,
) -> UploadCompleteResponse:
    return UploadCompleteResponse(
        video_id=video.id,
        upload_session_id=upload_session.id,
        upload_status=video.upload_status,
        object_key=video.object_key,
        file_size_bytes=video.file_size_bytes,
    )


async def _release_completion_claim(
    db: AsyncSession,
    video_id: UUID,
    upload_session_id: UUID,
    completion_token: UUID,
) -> None:
    async with db.begin():
        session = await repository.get_upload_session(
            db=db,
            video_id=video_id,
            upload_session_id=upload_session_id,
            for_update=True,
        )

        if (
            session is not None
            and session.status == "COMPLETING"
            and session.completion_token == completion_token
        ):
            session.status = "UPLOADING"
            session.completion_token = None
            session.completion_lease_expires_at = None

            await db.flush()