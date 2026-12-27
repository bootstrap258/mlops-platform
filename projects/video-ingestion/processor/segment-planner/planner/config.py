from functools import lru_cache
from sqlalchemy import URL
from pydantic import SecretStr, Field
from pydantic_settings import BaseSettings, SettingsConfigDict
from decimal import Decimal


class PlannerSettings(BaseSettings):
    # PostgreSQL
    postgres_user: str
    postgres_password: SecretStr
    postgres_host: str = "postgres"
    postgres_port: int = 5432
    postgres_db: str = "video_ingestion_db"

    # Kafka
    kafka_bootstrap_servers: str = "kafka:29092"
    kafka_upload_completed_topic: str = "video.upload.completed"
    kafka_consumer_group: str = "video-segment-planner"

    # Segment planning
    segment_duration_ms: int = Field(default=60_000, gt=0)
    extraction_fps: Decimal = Field(default=Decimal("1.0"), gt=0)
    segmentation_lease_seconds: int = Field(default=120, gt=0)
    segmentation_heartbeat_seconds: int = Field(default=30, gt=0)
    segmentation_poll_seconds: int = Field(default=5, gt=0)

    # RustFS / S3
    rustfs_access_key: SecretStr
    rustfs_secret_key: SecretStr
    rustfs_endpoint_url: str = "http://rustfs:9000"
    rustfs_bucket: str = "mlops-datasets"
    aws_default_region: str = "us-east-1"

    model_config = SettingsConfigDict(
        env_file=None,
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
            database=self.postgres_db,
        )


@lru_cache(maxsize=1)
def get_settings() -> PlannerSettings:
    return PlannerSettings()
