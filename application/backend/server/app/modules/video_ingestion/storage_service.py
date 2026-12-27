
import asyncio
from functools import partial
from typing import Any

from app.core.config import get_settings
from app.core.storage import get_s3_client


class VideoStorageService:
    def __init__(self) -> None:
        settings = get_settings()
        self.client = get_s3_client()
        self.bucket = settings.rustfs_bucket
        self.multipart_url_expiry_seconds = (
            settings.multipart_url_expiry_seconds
        )

    async def _run(self, operation: Any, **kwargs: Any) -> Any:
        return await asyncio.to_thread(
            partial(operation, **kwargs)
        )

    async def initiate_multipart_upload(
        self,
        object_key: str,
        content_type: str,
    ) -> str:
        response = await self._run(
            self.client.create_multipart_upload,
            Bucket=self.bucket,
            Key=object_key,
            ContentType=content_type,
        )
        return response["UploadId"]

    async def generate_part_upload_url(
        self,
        object_key: str,
        upload_id: str,
        part_number: int,
        expires_in_seconds: int | None = None,
    ) -> str:
        return await self._run(
            self.client.generate_presigned_url,
            ClientMethod="upload_part",
            Params={
                "Bucket": self.bucket,
                "Key": object_key,
                "UploadId": upload_id,
                "PartNumber": part_number,
            },
            ExpiresIn=(
                expires_in_seconds or self.multipart_url_expiry_seconds
            ),
            HttpMethod="PUT",
        )

    
    async def list_uploaded_parts(
        self,
        object_key: str,
        upload_id: str,
    ) -> list[dict[str, Any]]:
        parts: list[dict[str, Any]] = []
        marker = 0

        while True:
            response = await self._run(
                self.client.list_parts,
                Bucket=self.bucket,
                Key=object_key,
                UploadId=upload_id,
                PartNumberMarker=marker,
            )

            parts.extend(response.get("Parts", []))

            if not response.get("IsTruncated"):
                break

            marker = response["NextPartNumberMarker"]

        return parts

    async def complete_multipart_upload(
        self,
        object_key: str,
        upload_id: str,
        parts: list[dict[str, Any]],
    ) -> dict[str, Any]:
        return await self._run(
            self.client.complete_multipart_upload,
            Bucket=self.bucket,
            Key=object_key,
            UploadId=upload_id,
            MultipartUpload={
                "Parts": [
                    {
                        "PartNumber": part["PartNumber"],
                        "ETag": part["ETag"],
                    }
                    for part in parts
                ]
            },
        )

    async def abort_multipart_upload(
        self,
        object_key: str,
        upload_id: str,
    ) -> None:
        await self._run(
            self.client.abort_multipart_upload,
            Bucket=self.bucket,
            Key=object_key,
            UploadId=upload_id,
        )

    async def head_object(
        self,
        object_key: str,
    ) -> dict[str, Any]:
        return await self._run(
            self.client.head_object,
            Bucket=self.bucket,
            Key=object_key,
        )



video_storage_service = VideoStorageService()
