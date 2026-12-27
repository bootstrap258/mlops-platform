import os
from dataclasses import dataclass


@dataclass(frozen=True)
class PublisherSettings:
    postgres_user: str
    postgres_password: str
    postgres_host: str
    postgres_port: int
    database_name: str
    kafka_bootstrap_servers: str

    poll_interval_seconds: float = 1.0
    batch_size: int = 10
    lease_seconds: int = 300

    @classmethod
    def from_environment(cls) -> "PublisherSettings":
        return cls(
            postgres_user=os.environ["POSTGRES_USER"],
            postgres_password=os.environ["POSTGRES_PASSWORD"],
            postgres_host=os.getenv("POSTGRES_HOST", "localhost"),
            postgres_port=int(os.getenv("POSTGRES_PORT", "5432")),
            database_name=os.environ["OUTBOX_DATABASE_NAME"],
            kafka_bootstrap_servers=os.getenv(
                "KAFKA_BOOTSTRAP_SERVERS",
                "localhost:9092",
            ),
            poll_interval_seconds=float(
                os.getenv("PUBLISHER_POLL_INTERVAL_SECONDS", "1")
            ),
            batch_size=int(
                os.getenv("PUBLISHER_BATCH_SIZE", "10")
            ),
            lease_seconds=int(
                os.getenv("PUBLISHER_LEASE_SECONDS", "300")
            ),
        )
