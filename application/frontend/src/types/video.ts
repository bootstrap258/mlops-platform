export interface Video {
  id: string
  original_filename: string
  object_key: string | null
  content_type: string
  file_size_bytes: number | null
  sha256: string | null
  duration_ms: number | null
  width: number | null
  height: number | null
  fps: number | null
  upload_status: string
  created_at: string
  updated_at: string
  uploaded_at: string | null
}

export interface VideoListResponse {
  items: Video[]
  total: number
  page: number
  page_size: number
  total_pages: number
}

export interface VideoListParams {
  page?: number
  page_size?: number
  search?: string
  status?: string
}


export interface ProcessingSegment {
  id: string
  processing_job_id: string
  segment_index: number
  start_time_ms: number
  end_time_ms: number
  status: string
  worker_id: string | null
  lease_generation: number
  lease_expires_at: string | null
  frame_count: number
  output_manifest_key: string | null
  started_at: string | null
  completed_at: string | null
  created_at: string
  updated_at: string
}

export interface ProcessingSegmentListResponse {
  items: ProcessingSegment[]
  total: number
}

export interface Frame {
  id: string
  video_id: string
  processing_job_id: string
  segment_id: string
  frame_index: number
  timestamp_ms: number
  object_key: string
  sha256: string
  width: number
  height: number
  size_bytes: number | null
  created_at: string
}

export interface FrameListResponse {
  items: Frame[]
  total: number
  page: number
  page_size: number
  total_pages: number
}


export interface UploadInitiateRequest {
  original_filename: string
  content_type: string
  file_size_bytes: number
}

export interface UploadInitiateResponse {
  video_id: string
  upload_session_id: string
  object_key: string
  part_size_bytes: number
  expected_parts: number
  expires_at: string
}

export interface UploadPartUrlResponse {
  upload_session_id: string
  part_number: number
  upload_url: string
  expires_in_seconds: number
}

export interface UploadCompleteResponse {
  video_id: string
  upload_session_id: string
  upload_status: string
  object_key: string
  file_size_bytes: number
}