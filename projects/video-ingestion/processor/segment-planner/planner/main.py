
import asyncio
import json
import logging

from aiokafka import AIOKafkaConsumer
from aiokafka.structs import OffsetAndMetadata, TopicPartition

from planner.config import get_settings
from planner.database import close_database
from planner.service import process_upload_event
from planner.worker import run_segmentation_worker


logger = logging.getLogger(__name__)


async def consume_upload_events() -> None:
    settings = get_settings()

    consumer = AIOKafkaConsumer(
        settings.kafka_upload_completed_topic,
        bootstrap_servers=settings.kafka_bootstrap_servers,
        group_id=settings.kafka_consumer_group,
        enable_auto_commit=False,
        auto_offset_reset="earliest",
    )

    await consumer.start()
    logger.info("Segment planner consumer started")

    try:
        async for message in consumer:
            event = json.loads(message.value.decode("utf-8"))

            result = await process_upload_event(event)

            await consumer.commit({
                TopicPartition(message.topic, message.partition):
                    OffsetAndMetadata(message.offset + 1, "")
            })

            logger.info(
                "Processed upload event: result=%s topic=%s partition=%s offset=%s",
                result,
                message.topic,
                message.partition,
                message.offset,
            )
    finally:
        await consumer.stop()
        logger.info("Segment planner consumer stopped")


async def main() -> None:
    try:
        async with asyncio.TaskGroup() as task_group:
            task_group.create_task(
                consume_upload_events(),
                name="upload-event-consumer",
            )
            task_group.create_task(
                run_segmentation_worker(),
                name="segmentation-worker",
            )
    finally:
        await close_database()


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    asyncio.run(main())
