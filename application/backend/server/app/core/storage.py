
from functools import lru_cache

import boto3
from botocore.config import Config

from app.core.config import get_settings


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
