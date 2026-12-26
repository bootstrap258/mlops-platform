-- ============================================================
-- 003. MULTIPART COMPLETION RECOVERY
-- Coordinates concurrent completion requests and crash recovery.
-- ============================================================

ALTER TABLE upload_sessions
    ADD COLUMN IF NOT EXISTS completion_token UUID,
    ADD COLUMN IF NOT EXISTS completion_lease_expires_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS completion_started_at TIMESTAMPTZ;

COMMENT ON COLUMN upload_sessions.completion_token IS
'Unique token identifying the process currently owning multipart completion.';

COMMENT ON COLUMN upload_sessions.completion_lease_expires_at IS
'Time after which another process may recover an abandoned completion attempt.';

COMMENT ON COLUMN upload_sessions.completion_started_at IS
'Timestamp when multipart completion was first claimed.';

CREATE INDEX IF NOT EXISTS idx_upload_sessions_completion_lease
    ON upload_sessions(completion_lease_expires_at)
    WHERE status = 'COMPLETING';
