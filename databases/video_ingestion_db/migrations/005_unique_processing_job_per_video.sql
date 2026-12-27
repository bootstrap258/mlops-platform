ALTER TABLE processing_jobs
ADD CONSTRAINT uq_processing_jobs_video
UNIQUE (video_id);
