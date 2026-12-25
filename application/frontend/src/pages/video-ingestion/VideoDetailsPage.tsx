import {
  Alert,
  Box,
  Breadcrumbs,
  Button,
  Card,
  CardContent,
  Chip,
  CircularProgress,
  Divider,
  Stack,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Pagination,
  Tooltip,
  Typography,
} from '@mui/material'
import Grid from '@mui/material/Grid'
import { useEffect, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import axios from 'axios'
import ArrowBackRoundedIcon from '@mui/icons-material/ArrowBackRounded'
import VideoFileRoundedIcon from '@mui/icons-material/VideoFileRounded'
import StorageRoundedIcon from '@mui/icons-material/StorageRounded'
import AccessTimeRoundedIcon from '@mui/icons-material/AccessTimeRounded'
import MemoryRoundedIcon from '@mui/icons-material/MemoryRounded'

import {
  getVideoById,
  getVideoFrames,
  getVideoSegments,
} from '../../services/videoService'

import type {
  Frame,
  ProcessingSegment,
  Video,
} from '../../types/video'

function formatFileSize(bytes: number | null): string {
  if (bytes === null) return '—'

  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`
}

function formatDuration(durationMs: number | null): string {
  if (durationMs === null) return '—'

  const totalSeconds = Math.floor(durationMs / 1000)
  const hours = Math.floor(totalSeconds / 3600)
  const minutes = Math.floor((totalSeconds % 3600) / 60)
  const seconds = totalSeconds % 60

  if (hours > 0) {
    return `${String(hours).padStart(2, '0')}:${String(minutes).padStart(2, '0')}:${String(seconds).padStart(2, '0')}`
  }

  return `${String(minutes).padStart(2, '0')}:${String(seconds).padStart(2, '0')}`
}

function formatSegmentTime(timeMs: number): string {
  const totalSeconds = Math.floor(timeMs / 1000)
  const minutes = Math.floor(totalSeconds / 60)
  const seconds = totalSeconds % 60
  const milliseconds = timeMs % 1000

  return `${String(minutes).padStart(2, '0')}:${String(seconds).padStart(2, '0')}.${String(milliseconds).padStart(3, '0')}`
}

function formatFrameTimestamp(timeMs: number): string {
  const totalSeconds = Math.floor(timeMs / 1000)
  const minutes = Math.floor(totalSeconds / 60)
  const seconds = totalSeconds % 60
  const milliseconds = timeMs % 1000

  return `${String(minutes).padStart(2, '0')}:${String(seconds).padStart(2, '0')}.${String(milliseconds).padStart(3, '0')}`
}

function formatFrameSize(bytes: number | null): string {
  if (bytes === null) return '—'

  if (bytes < 1024) return `${bytes} B`

  if (bytes < 1024 * 1024) {
    return `${(bytes / 1024).toFixed(1)} KB`
  }

  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`
}

function getSegmentStatusColor(
  status: string,
): 'success' | 'warning' | 'error' | 'info' | 'default' {
  switch (status.toUpperCase()) {
    case 'COMPLETED':
      return 'success'
    case 'PROCESSING':
    case 'RUNNING':
      return 'warning'
    case 'FAILED':
      return 'error'
    case 'PENDING':
    case 'QUEUED':
      return 'info'
    default:
      return 'default'
  }
}

function formatResolution(video: Video): string {
  if (!video.width || !video.height) return '—'

  return `${video.width} × ${video.height}`
}

function formatFrameRate(fps: number | null): string {
  if (fps === null) return '—'

  return `${fps} FPS`
}

function formatDate(date: string | null): string {
  if (!date) return '—'

  const parsedDate = new Date(date)

  if (Number.isNaN(parsedDate.getTime())) return '—'

  return parsedDate.toLocaleString('en-IN', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })
}

function getStatusLabel(status: string): string {
  return status.charAt(0) + status.slice(1).toLowerCase()
}

function getStatusColor(
  status: string,
): 'success' | 'warning' | 'error' | 'info' | 'default' {
  switch (status) {
    case 'UPLOADED':
      return 'success'
    case 'UPLOADING':
      return 'warning'
    case 'FAILED':
      return 'error'
    case 'INITIATED':
      return 'info'
    default:
      return 'default'
  }
}

function MetadataItem({
  label,
  value,
}: {
  label: string
  value: string
}) {
  return (
    <Box>
      <Typography variant="caption" color="text.secondary">
        {label}
      </Typography>
      <Typography
        variant="body2"
        sx={{ fontWeight: 600, mt: 0.5, overflowWrap: 'anywhere' }}
      >
        {value}
      </Typography>
    </Box>
  )
}

export default function VideoDetailsPage() {
  const { videoId } = useParams<{ videoId: string }>()
  const navigate = useNavigate()

  const [video, setVideo] = useState<Video | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [refreshKey, setRefreshKey] = useState(0)
  const [segments, setSegments] = useState<ProcessingSegment[]>([])
  const [segmentsLoading, setSegmentsLoading] = useState(true)
  const [segmentsError, setSegmentsError] = useState<string | null>(null)
  const [segmentsRefreshKey, setSegmentsRefreshKey] = useState(0)
  const [frames, setFrames] = useState<Frame[]>([])
  const [framesTotal, setFramesTotal] = useState(0)
  const [framesPage, setFramesPage] = useState(1)
  const [framesTotalPages, setFramesTotalPages] = useState(0)
  const [framesLoading, setFramesLoading] = useState(true)
  const [framesError, setFramesError] = useState<string | null>(null)
  const [framesRefreshKey, setFramesRefreshKey] = useState(0)

  const FRAMES_PAGE_SIZE = 24

  useEffect(() => {
    let active = true

    async function fetchVideo() {
      if (!videoId) {
        setError('A video ID was not provided.')
        setLoading(false)
        return
      }

      setLoading(true)
      setError(null)
      setVideo(null)

      try {
        const response = await getVideoById(videoId)

        if (active) {
          setVideo(response)
        }
      } catch (err: unknown) {
        if (active) {
          if (axios.isAxiosError(err)) {
            if (err.response?.status === 404) {
              setError('Video not found. This video does not exist.')
            } else if (!err.response) {
              setError(
                'Cannot connect to the backend. Check whether the API server is running.',
              )
            } else {
              setError(
                `Failed to load video details. Server returned status ${err.response.status}.`,
              )
            }
          } else {
            setError('An unexpected error occurred while loading video details.')
          }
        }
      } finally {
        if (active) {
          setLoading(false)
        }
      }
    }

    void fetchVideo()

    return () => {
      active = false
    }
  }, [videoId, refreshKey])

  useEffect(() => {
    let active = true

    async function fetchSegments() {
      if (!videoId) {
        setSegmentsLoading(false)
        return
      }

      setSegmentsLoading(true)
      setSegmentsError(null)

      try {
        const response = await getVideoSegments(videoId)

        if (active) {
          setSegments(response.items)
        }
      } catch (err: unknown) {
        if (active) {
          setSegmentsError(
            axios.isAxiosError(err) && !err.response
              ? 'Cannot connect to the backend. Check whether the API server is running.'
              : 'Failed to load processing segments.',
          )
        }
      } finally {
        if (active) {
          setSegmentsLoading(false)
        }
      }
    }

    void fetchSegments()

    return () => {
      active = false
    }
  }, [videoId, segmentsRefreshKey])


  useEffect(() => {
    let active = true

    async function fetchFrames() {
      if (!videoId) {
        setFramesLoading(false)
        return
      }

      setFramesLoading(true)
      setFramesError(null)

      try {
        const response = await getVideoFrames(
          videoId,
          framesPage,
          FRAMES_PAGE_SIZE,
        )

        if (active) {
          setFrames(response.items)
          setFramesTotal(response.total)
          setFramesTotalPages(response.total_pages)
        }
      } catch (err: unknown) {
        if (active) {
          setFramesError(
            axios.isAxiosError(err) && !err.response
              ? 'Cannot connect to the backend. Check whether the API server is running.'
              : 'Failed to load extracted frames.',
          )
        }
      } finally {
        if (active) {
          setFramesLoading(false)
        }
      }
    }

    void fetchFrames()

    return () => {
      active = false
    }
  }, [videoId, framesPage, framesRefreshKey])

  const goToLibrary = () => {
    navigate('/video-ingestion/videos')
  }

  if (loading) {
    return (
      <Box sx={{ p: { xs: 2, md: 4 } }}>
        <Typography variant="h5" sx={{ fontWeight: 700 }}>
          Loading video details...
        </Typography>
      </Box>
    )
  }

  if (error || !video) {
    return (
      <Box sx={{ p: { xs: 2, md: 4 } }}>
        <Button
          startIcon={<ArrowBackRoundedIcon />}
          onClick={goToLibrary}
        >
          Back to Video Library
        </Button>

        <Button
          variant="contained"
          onClick={() => setRefreshKey((current) => current + 1)}
        >
          Retry
        </Button>

        <Alert severity="error" sx={{ mt: 3 }}>
          {error ?? 'Video not found.'}
        </Alert>
      </Box>
    )
  }

  return (
    <Box sx={{ p: { xs: 2, md: 4 } }}>
      <Stack spacing={3}>
        {/* Page header */}
        <Box>
          <Breadcrumbs sx={{ mb: 2 }}>
            <Typography
              variant="body2"
              color="text.secondary"
              sx={{ cursor: 'pointer' }}
              onClick={() => navigate('/video-ingestion')}
            >
              Video Ingestion
            </Typography>

            <Typography
              variant="body2"
              color="text.secondary"
              sx={{ cursor: 'pointer' }}
              onClick={goToLibrary}
            >
              Video Library
            </Typography>

            <Typography variant="body2" sx={{ fontWeight: 600 }}>
              Video Details
            </Typography>
          </Breadcrumbs>

          <Stack
            direction={{ xs: 'column', sm: 'row' }}
            spacing={2}
            sx={{
              alignItems: { sm: 'center' },
              justifyContent: 'space-between',
            }}
          >
            <Box>
              <Typography variant="h4" sx={{ fontWeight: 800 }}>
                Video Details
              </Typography>

              <Typography color="text.secondary" sx={{ mt: 0.5 }}>
                Inspect source video and distributed processing information.
              </Typography>
            </Box>

            <Button
              variant="outlined"
              startIcon={<ArrowBackRoundedIcon />}
              onClick={goToLibrary}
            >
              Back to Library
            </Button>
          </Stack>
        </Box>

        {/* Video overview */}
        <Card
          sx={{
            border: 1,
            borderColor: 'divider',
            backgroundImage: 'none',
          }}
        >
          <CardContent sx={{ p: 3 }}>
            <Stack
              direction={{ xs: 'column', sm: 'row' }}
              spacing={2}
              sx={{
                alignItems: { sm: 'center' },
                justifyContent: 'space-between',
                mb: 3,
              }}
            >
              <Stack
                direction="row"
                spacing={1.5}
                sx={{ alignItems: 'center', minWidth: 0 }}
              >
                <VideoFileRoundedIcon
                  color="primary"
                  sx={{ fontSize: 36, flexShrink: 0 }}
                />

                <Box sx={{ minWidth: 0 }}>
                  <Typography
                    variant="h6"
                    sx={{ fontWeight: 700, overflowWrap: 'anywhere' }}
                  >
                    {video.original_filename}
                  </Typography>

                  <Typography variant="caption" color="text.secondary">
                    {video.id}
                  </Typography>
                </Box>
              </Stack>

              <Chip
                label={getStatusLabel(video.upload_status)}
                color={getStatusColor(video.upload_status)}
                variant="outlined"
              />
            </Stack>

            <Divider sx={{ mb: 3 }} />

            <Grid container spacing={3}>
              <Grid size={{ xs: 6, md: 3 }}>
                <MetadataItem
                  label="File size"
                  value={formatFileSize(video.file_size_bytes)}
                />
              </Grid>

              <Grid size={{ xs: 6, md: 3 }}>
                <MetadataItem
                  label="Duration"
                  value={formatDuration(video.duration_ms)}
                />
              </Grid>

              <Grid size={{ xs: 6, md: 3 }}>
                <MetadataItem
                  label="Resolution"
                  value={formatResolution(video)}
                />
              </Grid>

              <Grid size={{ xs: 6, md: 3 }}>
                <MetadataItem
                  label="Frame rate"
                  value={formatFrameRate(video.fps)}
                />
              </Grid>

              <Grid size={{ xs: 6, md: 3 }}>
                <MetadataItem
                  label="Content type"
                  value={video.content_type}
                />
              </Grid>

              <Grid size={{ xs: 6, md: 3 }}>
                <MetadataItem
                  label="Uploaded at"
                  value={formatDate(video.uploaded_at)}
                />
              </Grid>

              <Grid size={{ xs: 6, md: 3 }}>
                <MetadataItem
                  label="Created at"
                  value={formatDate(video.created_at)}
                />
              </Grid>

              <Grid size={{ xs: 6, md: 3 }}>
                <MetadataItem
                  label="Last updated"
                  value={formatDate(video.updated_at)}
                />
              </Grid>
            </Grid>
          </CardContent>
        </Card>

        {/* Source storage */}
        <Card
          sx={{
            border: 1,
            borderColor: 'divider',
            backgroundImage: 'none',
          }}
        >
          <CardContent sx={{ p: 3 }}>
            <Stack
              direction="row"
              spacing={1}
              sx={{ alignItems: 'center', mb: 2 }}
            >
              <StorageRoundedIcon color="action" />

              <Typography variant="h6" sx={{ fontWeight: 700 }}>
                Source Storage
              </Typography>
            </Stack>

            <Typography variant="caption" color="text.secondary">
              RustFS object key
            </Typography>

            <Typography
              variant="body2"
              sx={{
                mt: 0.5,
                overflowWrap: 'anywhere',
                fontFamily: 'monospace',
              }}
            >
              {video.object_key ?? 'Object key not assigned yet.'}
            </Typography>

            {video.sha256 && (
              <Box sx={{ mt: 2 }}>
                <Typography variant="caption" color="text.secondary">
                  SHA-256 checksum
                </Typography>

                <Typography
                  variant="body2"
                  sx={{ mt: 0.5, overflowWrap: 'anywhere', fontFamily: 'monospace' }}
                >
                  {video.sha256}
                </Typography>
              </Box>
            )}
          </CardContent>
        </Card>

        {/* Processing overview */}
        <Card
          sx={{
            border: 1,
            borderColor: 'divider',
            backgroundImage: 'none',
          }}
        >
          <CardContent sx={{ p: 3 }}>
            <Stack
              direction="row"
              spacing={1}
              sx={{ alignItems: 'center', mb: 2 }}
            >
              <MemoryRoundedIcon color="action" />

              <Typography variant="h6" sx={{ fontWeight: 700 }}>
                Processing Overview
              </Typography>
            </Stack>

            <Grid container spacing={3}>
              <Grid size={{ xs: 6, md: 4 }}>
                <MetadataItem
                  label="Upload status"
                  value={getStatusLabel(video.upload_status)}
                />
              </Grid>

              <Grid size={{ xs: 6, md: 4 }}>
                <MetadataItem
                  label="Processing job"
                  value="Not available yet"
                />
              </Grid>

              <Grid size={{ xs: 6, md: 4 }}>
                <MetadataItem
                  label="Processing progress"
                  value="Awaiting processing integration"
                />
              </Grid>
            </Grid>

            <Alert severity="info" sx={{ mt: 3 }}>
              Processing information will appear here once the video
              processing workers and their APIs are connected.
            </Alert>
          </CardContent>
        </Card>

        {/* Processing segments */}
        {/* Processing segments */}
        <Card
          sx={{
            border: 1,
            borderColor: 'divider',
            backgroundImage: 'none',
          }}
        >
          <CardContent sx={{ p: 3 }}>
            <Stack
              direction={{ xs: 'column', sm: 'row' }}
              spacing={2}
              sx={{
                alignItems: { sm: 'center' },
                justifyContent: 'space-between',
                mb: 2,
              }}
            >
              <Box>
                <Typography variant="h6" sx={{ fontWeight: 700 }}>
                  Processing Segments
                </Typography>

                <Typography variant="body2" color="text.secondary">
                  Distributed video processing tasks across workers.
                </Typography>
              </Box>

              <Chip
                label={`${segments.length} segments`}
                color="info"
                variant="outlined"
              />
            </Stack>

            {segmentsLoading ? (
              <Stack
                spacing={2}
                sx={{
                  py: 5,
                  alignItems: 'center',
                  justifyContent: 'center',
                }}
              >
                <CircularProgress size={28} />
                <Typography variant="body2" color="text.secondary">
                  Loading processing segments...
                </Typography>
              </Stack>
            ) : segmentsError ? (
              <Alert
                severity="error"
                action={
                  <Button
                    color="inherit"
                    size="small"
                    onClick={() =>
                      setSegmentsRefreshKey((current) => current + 1)
                    }
                  >
                    Retry
                  </Button>
                }
              >
                {segmentsError}
              </Alert>
            ) : segments.length === 0 ? (
              <Alert severity="info">
                No processing segments found. Segments will appear here once
                processing jobs have been created for this video.
              </Alert>
            ) : (
              <TableContainer>
                <Table size="small">
                  <TableHead>
                    <TableRow>
                      <TableCell>Job ID</TableCell>
                      <TableCell>Segment</TableCell>
                      <TableCell>Time Range</TableCell>
                      <TableCell>Status</TableCell>
                      <TableCell align="right">Frames</TableCell>
                      <TableCell>Worker</TableCell>
                    </TableRow>
                  </TableHead>

                  <TableBody>
                    {segments.map((segment) => (
                      <TableRow key={segment.id} hover>
                        <TableCell>
                          <Typography
                            variant="caption"
                            sx={{ fontFamily: 'monospace' }}
                          >
                            {segment.processing_job_id.slice(0, 8)}
                          </Typography>
                        </TableCell>

                        <TableCell>
                          #{segment.segment_index + 1}
                        </TableCell>

                        <TableCell>
                          <Typography variant="body2" sx={{ whiteSpace: 'nowrap' }}>
                            {formatSegmentTime(segment.start_time_ms)}
                            {' – '}
                            {formatSegmentTime(segment.end_time_ms)}
                          </Typography>
                        </TableCell>

                        <TableCell>
                          <Chip
                            size="small"
                            label={getStatusLabel(segment.status)}
                            color={getSegmentStatusColor(segment.status)}
                            variant="outlined"
                          />
                        </TableCell>

                        <TableCell align="right">
                          {segment.frame_count}
                        </TableCell>

                        <TableCell>
                          <Typography variant="body2">
                            {segment.worker_id ?? 'Unassigned'}
                          </Typography>
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </TableContainer>
            )}
          </CardContent>
        </Card>

        {/* Extracted frames */}
        <Card
          sx={{
            border: 1,
            borderColor: 'divider',
            backgroundImage: 'none',
          }}
        >
          <CardContent sx={{ p: 3 }}>
            <Stack
              direction={{ xs: 'column', sm: 'row' }}
              spacing={2}
              sx={{
                alignItems: { sm: 'center' },
                justifyContent: 'space-between',
                mb: 2,
              }}
            >
              <Box>
                <Typography variant="h6" sx={{ fontWeight: 700 }}>
                  Extracted Frames
                </Typography>

                <Typography variant="body2" color="text.secondary">
                  Frame metadata generated by distributed video processing.
                </Typography>
              </Box>

              <Stack direction="row" spacing={1} sx={{ alignItems: 'center' }}>
                <Chip
                  label={`${framesTotal} frames`}
                  color="info"
                  variant="outlined"
                />

                <Button
                  size="small"
                  variant="outlined"
                  onClick={() => setFramesRefreshKey((current) => current + 1)}
                >
                  Refresh
                </Button>
              </Stack>
            </Stack>

            {framesLoading ? (
              <Stack
                spacing={2}
                sx={{ py: 5, alignItems: 'center' }}
              >
                <CircularProgress size={28} />
                <Typography variant="body2" color="text.secondary">
                  Loading extracted frames...
                </Typography>
              </Stack>
            ) : framesError ? (
              <Alert severity="error">
                {framesError}
              </Alert>
            ) : frames.length === 0 ? (
              <Alert severity="info">
                No extracted frames found. Frames will appear here after
                video processing has completed.
              </Alert>
            ) : (
              <>
                <TableContainer>
                  <Table size="small">
                    <TableHead>
                      <TableRow>
                        <TableCell>Frame</TableCell>
                        <TableCell>Timestamp</TableCell>
                        <TableCell>Dimensions</TableCell>
                        <TableCell align="right">File size</TableCell>
                        <TableCell>Segment ID</TableCell>
                        <TableCell>Object key</TableCell>
                      </TableRow>
                    </TableHead>

                    <TableBody>
                      {frames.map((frame) => (
                        <TableRow key={frame.id} hover>
                          <TableCell>
                            #{frame.frame_index}
                          </TableCell>

                          <TableCell>
                            {formatFrameTimestamp(frame.timestamp_ms)}
                          </TableCell>

                          <TableCell>
                            {frame.width} × {frame.height}
                          </TableCell>

                          <TableCell align="right">
                            {formatFrameSize(frame.size_bytes)}
                          </TableCell>

                          <TableCell>
                            <Tooltip title={frame.segment_id}>
                              <Typography
                                variant="caption"
                                sx={{ fontFamily: 'monospace' }}
                              >
                                {frame.segment_id.slice(0, 8)}
                              </Typography>
                            </Tooltip>
                          </TableCell>

                          <TableCell sx={{ maxWidth: 240 }}>
                            <Tooltip title={frame.object_key}>
                              <Typography
                                variant="caption"
                                sx={{
                                  display: 'block',
                                  overflow: 'hidden',
                                  textOverflow: 'ellipsis',
                                  whiteSpace: 'nowrap',
                                  fontFamily: 'monospace',
                                }}
                              >
                                {frame.object_key}
                              </Typography>
                            </Tooltip>
                          </TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </TableContainer>

                <Stack
                  direction={{ xs: 'column', sm: 'row' }}
                  spacing={2}
                  sx={{
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    mt: 3,
                  }}
                >
                  <Typography variant="body2" color="text.secondary">
                    Showing {(framesPage - 1) * FRAMES_PAGE_SIZE + 1}–
                    {Math.min(framesPage * FRAMES_PAGE_SIZE, framesTotal)} of{' '}
                    {framesTotal} frames
                  </Typography>

                  <Pagination
                    count={framesTotalPages}
                    page={framesPage}
                    onChange={(_, page) => setFramesPage(page)}
                    color="primary"
                    size="small"
                  />
                </Stack>
              </>
            )}
          </CardContent>
        </Card>


        {/* Processing attempts */}
        <Card
          sx={{
            border: 1,
            borderColor: 'divider',
            backgroundImage: 'none',
          }}
        >
          <CardContent sx={{ p: 3 }}>
            <Stack
              direction="row"
              spacing={1}
              sx={{ alignItems: 'center', mb: 2 }}
            >
              <AccessTimeRoundedIcon color="action" />

              <Typography variant="h6" sx={{ fontWeight: 700 }}>
                Processing Attempts
              </Typography>
            </Stack>

            <Typography variant="body2" color="text.secondary">
              Processing attempt history, worker details and failure
              information will appear here when the processing APIs are
              connected.
            </Typography>
          </CardContent>
        </Card>
      </Stack>
    </Box>
  )
}