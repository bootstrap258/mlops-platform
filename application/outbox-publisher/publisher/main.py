import asyncio
import json
import logging
import signal
import socket
from uuid import uuid4

from publisher.config import PublisherSettings
from publisher.database import create_database
from publisher.kafka import KafkaProducerClient
from publisher.repository import (
    claim_outbox_events,
    mark_exhausted_outbox_events_dead,
    mark_outbox_event_failed,
    mark_outbox_event_published,
)

logger = logging.getLogger(__name__)


async def publish_batch(
    session_factory,
    kafka: KafkaProducerClient,
    publisher_id: str,
    settings: PublisherSettings,
) -> int:
    """Claim, publish, and acknowledge one batch of outbox events."""

    async with session_factory() as db:
        recovered_count = await mark_exhausted_outbox_events_dead(db)
        await db.commit()

    if recovered_count:
        logger.warning(
            "Moved %s expired, exhausted events to DEAD",
            recovered_count,
        )

    async with session_factory() as db:
        events = await claim_outbox_events(
            db=db,
            publisher_id=publisher_id,
            batch_size=settings.batch_size,
            lease_seconds=settings.lease_seconds,
        )

        # Persist claims before making any network calls to Kafka.
        await db.commit()

        claimed_events = [
            {
                "id": event.id,
                "claim_token": event.claim_token,
                "aggregate_id": event.aggregate_id,
                "event_type": event.event_type,
                "event_version": event.event_version,
                "payload": event.payload,
            }
            for event in events
        ]

    if not claimed_events:
        return 0

    logger.info("Claimed %s outbox events", len(claimed_events))

    for event in claimed_events:
        event_id = event["id"]
        claim_token = event["claim_token"]

        try:
            payload = json.dumps(
                event["payload"],
                separators=(",", ":"),
                ensure_ascii=False,
            ).encode("utf-8")

            await kafka.send(
                topic=event["event_type"],
                key=str(event["aggregate_id"]).encode("utf-8"),
                value=payload,
                headers=[
                    ("event_id", str(event_id).encode("utf-8")),
                    ("event_type", event["event_type"].encode("utf-8")),
                    (
                        "event_version",
                        str(event["event_version"]).encode("utf-8"),
                    ),
                ],
            )

        except Exception as exc:
            logger.exception(
                "Kafka publication failed for outbox event %s",
                event_id,
            )

            try:
                async with session_factory() as db:
                    updated = await mark_outbox_event_failed(
                        db=db,
                        event_id=event_id,
                        claim_token=claim_token,
                        error_message=str(exc),
                    )
                    await db.commit()

                if not updated:
                    logger.warning(
                        "Could not record failure for event %s: "
                        "claim is no longer valid",
                        event_id,
                    )

            except Exception:
                logger.exception(
                    "Could not persist publication failure for event %s; "
                    "lease recovery will handle it",
                    event_id,
                )

            continue

        try:
            async with session_factory() as db:
                updated = await mark_outbox_event_published(
                    db=db,
                    event_id=event_id,
                    claim_token=claim_token,
                )
                await db.commit()

            if updated:
                logger.info("Published outbox event %s", event_id)
            else:
                logger.warning(
                    "Kafka accepted event %s, but its claim is no longer "
                    "valid; a later retry may publish it again",
                    event_id,
                )

        except Exception:
            # Kafka may already have accepted the message. Do not mark it
            # failed with an uncertain outcome. Let the lease expire so the
            # event can be retried, accepting possible duplicate delivery.
            logger.exception(
                "Kafka accepted event %s, but database acknowledgement "
                "failed; lease recovery will handle it",
                event_id,
            )

    return len(claimed_events)


async def run_publisher(settings: PublisherSettings) -> None:
    publisher_id = f"{socket.gethostname()}-{uuid4()}"
    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop_event.set)
        except (NotImplementedError, RuntimeError):
            pass

    engine, session_factory = create_database(settings)
    kafka = KafkaProducerClient(settings)

    logger.info("Starting outbox publisher %s", publisher_id)
    logger.info(
        "Outbox database: %s; Kafka brokers: %s",
        settings.database_name,
        settings.kafka_bootstrap_servers,
    )

    try:
        await kafka.start()

        while not stop_event.is_set():
            try:
                await publish_batch(
                    session_factory=session_factory,
                    kafka=kafka,
                    publisher_id=publisher_id,
                    settings=settings,
                )
            except Exception:
                logger.exception("Outbox polling cycle failed")

            try:
                await asyncio.wait_for(
                    stop_event.wait(),
                    timeout=settings.poll_interval_seconds,
                )
            except asyncio.TimeoutError:
                pass

    finally:
        logger.info("Stopping outbox publisher")
        await kafka.stop()
        await engine.dispose()
        logger.info("Outbox publisher stopped")


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )

    settings = PublisherSettings.from_environment()
    asyncio.run(run_publisher(settings))


if __name__ == "__main__":
    main()
