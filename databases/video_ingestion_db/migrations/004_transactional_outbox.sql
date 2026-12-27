-- ============================================================
-- 004. TRANSACTIONAL OUTBOX
-- Reliably records domain events in the same transaction
-- as their associated business-state changes.
-- ============================================================

CREATE TABLE IF NOT EXISTS outbox_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    aggregate_type VARCHAR(100) NOT NULL,
    aggregate_id UUID NOT NULL,

    event_type VARCHAR(200) NOT NULL,
    deduplication_key VARCHAR(255) NOT NULL UNIQUE,
    event_version SMALLINT NOT NULL DEFAULT 1,

    payload JSONB NOT NULL,

    status VARCHAR(20) NOT NULL DEFAULT 'PENDING',

    attempt_count INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL DEFAULT 10,

    available_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    claimed_by VARCHAR(200),
    claim_token UUID,
    lease_expires_at TIMESTAMPTZ,

    published_at TIMESTAMPTZ,
    last_error TEXT,

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT chk_outbox_status
        CHECK (status IN ('PENDING', 'PUBLISHING', 'PUBLISHED', 'DEAD')),

    CONSTRAINT chk_outbox_event_version
        CHECK (event_version > 0),

    CONSTRAINT chk_outbox_attempt_count
        CHECK (attempt_count >= 0),

    CONSTRAINT chk_outbox_max_attempts
        CHECK (max_attempts > 0),

    CONSTRAINT chk_outbox_payload
        CHECK (jsonb_typeof(payload) = 'object')
);

COMMENT ON TABLE outbox_events IS
'Transactional outbox for reliable asynchronous event publication to Kafka.';

COMMENT ON COLUMN outbox_events.id IS
'Stable event identifier used for message identity and consumer idempotency.';

COMMENT ON COLUMN outbox_events.aggregate_id IS
'Identifier of the business entity associated with this event.';

COMMENT ON COLUMN outbox_events.payload IS
'Versioned JSON event payload published to Kafka.';

COMMENT ON COLUMN outbox_events.attempt_count IS
'Number of publisher claim attempts, including attempts abandoned after a crash.';

COMMENT ON COLUMN outbox_events.available_at IS
'Earliest time this event may be claimed for publication or retry.';

COMMENT ON COLUMN outbox_events.claim_token IS
'Unique fencing token identifying the publisher currently owning this event.';

COMMENT ON COLUMN outbox_events.lease_expires_at IS
'Expiration time of the publisher claim, allowing recovery after a crash.';

COMMENT ON COLUMN outbox_events.last_error IS
'Most recent publication failure or abandoned-claim diagnostic.';

-- Efficiently find events ready for publication or retry.
CREATE INDEX IF NOT EXISTS idx_outbox_pending_available
    ON outbox_events(available_at, created_at)
    WHERE status = 'PENDING';

-- Efficiently recover events abandoned by crashed publishers.
CREATE INDEX IF NOT EXISTS idx_outbox_expired_leases
    ON outbox_events(lease_expires_at)
    WHERE status = 'PUBLISHING';

-- Support aggregate-level event inspection.
CREATE INDEX IF NOT EXISTS idx_outbox_aggregate
    ON outbox_events(aggregate_type, aggregate_id);

-- Support operational inspection of dead-letter events.
CREATE INDEX IF NOT EXISTS idx_outbox_dead_created
    ON outbox_events(created_at DESC)
    WHERE status = 'DEAD';


