-- Migration 006: Progressive video segmentation lifecycle

BEGIN;

ALTER TABLE processing_jobs
    ADD COLUMN segmentation_status VARCHAR(30)
        NOT NULL DEFAULT 'PENDING',
    ADD COLUMN segmentation_worker_id VARCHAR(255),
    ADD COLUMN segmentation_lease_generation BIGINT
        NOT NULL DEFAULT 0,
    ADD COLUMN segmentation_lease_expires_at TIMESTAMPTZ,
    ADD COLUMN segmentation_started_at TIMESTAMPTZ,
    ADD COLUMN segmentation_completed_at TIMESTAMPTZ,
    ADD COLUMN segmentation_last_error TEXT;

ALTER TABLE processing_jobs
    ADD CONSTRAINT chk_processing_jobs_segmentation_status
    CHECK (
        segmentation_status IN (
            'PENDING',
            'RUNNING',
            'COMPLETED',
            'FAILED'
        )
    );

ALTER TABLE processing_jobs
    ADD CONSTRAINT chk_processing_jobs_segmentation_lease
    CHECK (
        (segmentation_worker_id IS NULL
            AND segmentation_lease_expires_at IS NULL)
        OR
        (segmentation_worker_id IS NOT NULL
            AND segmentation_lease_expires_at IS NOT NULL)
    );

CREATE INDEX idx_processing_jobs_segmentation_pending
    ON processing_jobs (created_at)
    WHERE segmentation_status = 'PENDING';

CREATE INDEX idx_processing_jobs_segmentation_expired
    ON processing_jobs (segmentation_lease_expires_at)
    WHERE segmentation_status = 'RUNNING';

ALTER TABLE video_artifacts
    DROP CONSTRAINT chk_video_artifacts_type;

ALTER TABLE video_artifacts
    ADD CONSTRAINT chk_video_artifacts_type
    CHECK (
        artifact_type IN (
            'RAW_VIDEO',
            'VIDEO_SEGMENT',
            'PROCESSING_MANIFEST',
            'FRAME_IMAGE',
            'FRAME_ARCHIVE'
        )
    );

CREATE UNIQUE INDEX uq_video_artifacts_segment
    ON video_artifacts (segment_id, artifact_type)
    WHERE artifact_type = 'VIDEO_SEGMENT';

COMMIT;
