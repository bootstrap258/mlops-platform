
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL
from functools import lru_cache


REPOSITORY_ROOT = Path(__file__).resolve().parents[5]


class DatabaseSettings(BaseSettings):
    # PostgreSQL
    postgres_user: str
    postgres_password: SecretStr
    postgres_host: str = "localhost"
    postgres_port: int = 5433
    video_ingestion_db_name: str = "video_ingestion_db"

    model_config = SettingsConfigDict(
        env_file=REPOSITORY_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def database_url(self) -> URL:
        return URL.create(
            drivername="postgresql+asyncpg",
            username=self.postgres_user,
            password=self.postgres_password.get_secret_value(),
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.video_ingestion_db_name,
        )


class Settings(DatabaseSettings):
    # RustFS / S3-compatible storage
    rustfs_access_key: SecretStr
    rustfs_secret_key: SecretStr
    rustfs_endpoint_url: str = "http://localhost:9000"
    rustfs_bucket: str = "mlops-datasets"
    aws_default_region: str = "us-east-1"

    # Multipart upload limits
    max_video_size_bytes: int = Field(default=1_073_741_824, gt=0)
    multipart_part_size_bytes: int = Field(default=5_242_880, gt=0)
    multipart_url_expiry_seconds: int = Field(default=900, gt=0)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
