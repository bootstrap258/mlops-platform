from datetime import timedelta
from uuid import UUID, uuid4

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from publisher.models import OutboxEvent


async def claim_outbox_events(
    db: AsyncSession,
    publisher_id: str,
    batch_size: int = 10,
    lease_seconds: int = 300,
    event_type: str | None = None,
) -> list[OutboxEvent]:
    """
    Atomically claim eligible outbox events.

    Eligible events:
    - PENDING and available for publication.
    - PUBLISHING with an expired lease.

    The caller must commit before publishing to Kafka.
    """

    now = await db.scalar(select(func.clock_timestamp()))
    lease_expiry = now + timedelta(seconds=lease_seconds)

    eligible_events = or_(
        and_(
            OutboxEvent.status == "PENDING",
            OutboxEvent.available_at <= now,
        ),
        and_(
            OutboxEvent.status == "PUBLISHING",
            OutboxEvent.lease_expires_at <= now,
        ),
    )

    filters = [
        eligible_events,
        OutboxEvent.attempt_count < OutboxEvent.max_attempts,
    ]

    if event_type is not None:
        filters.append(OutboxEvent.event_type == event_type)

    statement = (
        select(OutboxEvent)
        .where(*filters)
        .order_by(OutboxEvent.created_at, OutboxEvent.id)
        .limit(batch_size)
        .with_for_update(skip_locked=True)
    )

    result = await db.execute(statement)
    events = result.scalars().all()

    for event in events:
        event.status = "PUBLISHING"
        event.claimed_by = publisher_id
        event.claim_token = uuid4()
        event.lease_expires_at = lease_expiry
        event.attempt_count += 1
        event.updated_at = now

    await db.flush()

    return list(events)


async def mark_outbox_event_published(
    db: AsyncSession,
    event_id: UUID,
    claim_token: UUID,
) -> bool:
    """Acknowledge publication only while the claim remains valid."""

    now = await db.scalar(select(func.clock_timestamp()))

    statement = (
        select(OutboxEvent)
        .where(
            OutboxEvent.id == event_id,
            OutboxEvent.status == "PUBLISHING",
            OutboxEvent.claim_token == claim_token,
            OutboxEvent.lease_expires_at > now,
        )
        .with_for_update()
    )

    result = await db.execute(statement)
    event = result.scalar_one_or_none()

    if event is None:
        return False

    event.status = "PUBLISHED"
    event.published_at = now
    event.claimed_by = None
    event.claim_token = None
    event.lease_expires_at = None
    event.last_error = None
    event.updated_at = now

    await db.flush()
    return True


async def mark_outbox_event_failed(
    db: AsyncSession,
    event_id: UUID,
    claim_token: UUID,
    error_message: str,
    base_delay_seconds: int = 2,
    max_delay_seconds: int = 300,
) -> bool:
    """Record a failure and retry with exponential backoff."""

    now = await db.scalar(select(func.clock_timestamp()))

    statement = (
        select(OutboxEvent)
        .where(
            OutboxEvent.id == event_id,
            OutboxEvent.status == "PUBLISHING",
            OutboxEvent.claim_token == claim_token,
            OutboxEvent.lease_expires_at > now,
        )
        .with_for_update()
    )

    result = await db.execute(statement)
    event = result.scalar_one_or_none()

    if event is None:
        return False

    event.last_error = error_message[:4000]
    event.claimed_by = None
    event.claim_token = None
    event.lease_expires_at = None
    event.updated_at = now

    if event.attempt_count >= event.max_attempts:
        event.status = "DEAD"
    else:
        retry_delay = min(
            base_delay_seconds * (2 ** (event.attempt_count - 1)),
            max_delay_seconds,
        )

        event.status = "PENDING"
        event.available_at = now + timedelta(seconds=retry_delay)

    await db.flush()
    return True


async def mark_exhausted_outbox_events_dead(
    db: AsyncSession,
) -> int:
    """Recover expired claims that have exhausted their attempts."""

    now = await db.scalar(select(func.clock_timestamp()))

    statement = (
        update(OutboxEvent)
        .where(
            OutboxEvent.status == "PUBLISHING",
            OutboxEvent.attempt_count >= OutboxEvent.max_attempts,
            OutboxEvent.lease_expires_at <= now,
        )
        .values(
            status="DEAD",
            claimed_by=None,
            claim_token=None,
            lease_expires_at=None,
            last_error=(
                "Publishing lease expired after maximum attempts"
            ),
            updated_at=now,
        )
        .returning(OutboxEvent.id)
    )

    result = await db.execute(statement)
    return len(result.scalars().all())
