import api from './api'
import type {
  FrameListResponse,
  ProcessingSegmentListResponse,
  Video,
  VideoListParams,
  VideoListResponse,
} from '../types/video'

export async function getVideos(
  params: VideoListParams = {},
): Promise<VideoListResponse> {
  const response = await api.get<VideoListResponse>('/videos', {
    params,
  })

  return response.data
}

export async function getVideoById(videoId: string): Promise<Video> {
  const response = await api.get<Video>(`/videos/${videoId}`)

  return response.data
}


export async function getVideoSegments(
  videoId: string,
): Promise<ProcessingSegmentListResponse> {
  const response = await api.get<ProcessingSegmentListResponse>(
    `/videos/${videoId}/segments`,
  )

  return response.data
}


export async function getVideoFrames(
  videoId: string,
  page: number = 1,
  pageSize: number = 24,
): Promise<FrameListResponse> {
  const response = await api.get<FrameListResponse>(
    `/videos/${videoId}/frames`,
    {
      params: {
        page,
        page_size: pageSize,
      },
    },
  )

  return response.data
}