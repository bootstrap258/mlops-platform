
from functools import lru_cache

import boto3
from botocore.config import Config

from planner.config import get_settings


@lru_cache(maxsize=1)
def get_s3_client():
    settings = get_settings()

    return boto3.client(
        "s3",
        endpoint_url=settings.rustfs_endpoint_url,
        aws_access_key_id=settings.rustfs_access_key.get_secret_value(),
        aws_secret_access_key=settings.rustfs_secret_key.get_secret_value(),
        region_name=settings.aws_default_region,
        config=Config(
            signature_version="s3v4",
            s3={"addressing_style": "path"},
            retries={
                "max_attempts": 3,
                "mode": "standard",
            },
            connect_timeout=5,
            read_timeout=30,
        ),
    )


def download_object(object_key: str, destination: str) -> None:
    settings = get_settings()
    get_s3_client().download_file(
        settings.rustfs_bucket,
        object_key,
        destination,
    )


def upload_segment(local_path: str, object_key: str) -> None:
    get_s3_client().upload_file(
        local_path,
        get_settings().rustfs_bucket,
        object_key,
        ExtraArgs={"ContentType": "video/mp4"},
    )


def get_object_metadata(object_key: str) -> dict:
    settings = get_settings()
    return get_s3_client().head_object(
        Bucket=settings.rustfs_bucket,
        Key=object_key,
    )
