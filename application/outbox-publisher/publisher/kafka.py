import logging

from aiokafka import AIOKafkaProducer

from publisher.config import PublisherSettings

logger = logging.getLogger(__name__)


class KafkaProducerClient:
    def __init__(self, settings: PublisherSettings) -> None:
        self.bootstrap_servers = settings.kafka_bootstrap_servers
        self._producer: AIOKafkaProducer | None = None

    async def start(self) -> None:
        if self._producer is not None:
            return

        producer = AIOKafkaProducer(
            bootstrap_servers=self.bootstrap_servers,
            client_id="mlops-central-outbox-publisher",
            acks="all",
            enable_idempotence=True,
            compression_type="gzip",
        )

        await producer.start()
        self._producer = producer

        logger.info(
            "Kafka producer connected to %s",
            self.bootstrap_servers,
        )

    async def send(
        self,
        topic: str,
        key: bytes,
        value: bytes,
        headers: list[tuple[str, bytes]] | None = None,
    ) -> None:
        if self._producer is None:
            raise RuntimeError("Kafka producer has not been started")

        await self._producer.send_and_wait(
            topic=topic,
            key=key,
            value=value,
            headers=headers or [],
        )

    async def stop(self) -> None:
        if self._producer is None:
            return

        producer = self._producer
        self._producer = None

        await producer.stop()
        logger.info("Kafka producer stopped")
