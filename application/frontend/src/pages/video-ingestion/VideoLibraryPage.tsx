
import {
  Alert,
  Box,
  Button,
  Card,
  CardContent,
  Chip,
  CircularProgress,
  MenuItem,
  Pagination,
  Stack,
  TextField,
  Typography,
} from '@mui/material'
import Grid from '@mui/material/Grid'
import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import SearchRoundedIcon from '@mui/icons-material/SearchRounded'
import VideoLibraryRoundedIcon from '@mui/icons-material/VideoLibraryRounded'

import { getVideos } from '../../services/videoService'
import type { Video } from '../../types/video'

const PAGE_SIZE = 10

const statusOptions = [
  { value: 'All', label: 'All statuses' },
  { value: 'INITIATED', label: 'Initiated' },
  { value: 'UPLOADING', label: 'Uploading' },
  { value: 'UPLOADED', label: 'Uploaded' },
  { value: 'FAILED', label: 'Failed' },
  { value: 'ABORTED', label: 'Aborted' },
]

function formatFileSize(bytes: number | null): string {
  if (bytes === null) return '—'

  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

function formatDuration(durationMs: number | null): string {
  if (durationMs === null) return '—'

  const totalSeconds = Math.floor(durationMs / 1000)
  const minutes = Math.floor(totalSeconds / 60)
  const seconds = totalSeconds % 60

  return `${String(minutes).padStart(2, '0')}:${String(seconds).padStart(2, '0')}`
}

function formatResolution(video: Video): string {
  if (!video.width || !video.height) return '—'

  return `${video.width} × ${video.height}`
}

function formatDate(date: string | null): string {
  if (!date) return '—'

  return new Date(date).toLocaleDateString('en-IN', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
  })
}

function getStatusLabel(status: string): string {
  const option = statusOptions.find((item) => item.value === status)

  return option?.label ?? status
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

function VideoLibraryPage() {
  const [videos, setVideos] = useState<Video[]>([])
  const [total, setTotal] = useState(0)
  const [page, setPage] = useState(1)
  const [search, setSearch] = useState('')
  const [statusFilter, setStatusFilter] = useState('All')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [refreshKey, setRefreshKey] = useState(0)

  const navigate = useNavigate()

  useEffect(() => {
    let active = true

    async function fetchVideos() {
      setLoading(true)
      setError(null)

      try {
        const response = await getVideos({
          page,
          page_size: PAGE_SIZE,
          search: search.trim() || undefined,
          status: statusFilter === 'All' ? undefined : statusFilter,
        })

        if (active) {
          setVideos(response.items)
          setTotal(response.total)
        }
      } catch (err) {
        if (active) {
          setError(
            err instanceof Error
              ? err.message
              : 'Unable to load videos from the server.',
          )
        }
      } finally {
        if (active) {
          setLoading(false)
        }
      }
    }

    void fetchVideos()

    return () => {
      active = false
    }
  }, [page, search, statusFilter, refreshKey])

  const handleStatusChange = (value: string) => {
    setStatusFilter(value)
    setPage(1)
  }

  const handleSearchChange = (value: string) => {
    setSearch(value)
    setPage(1)
  }

  return (
    <Box sx={{ p: { xs: 2, md: 4 } }}>
      <Stack
        direction={{ xs: 'column', sm: 'row' }}
        spacing={1.5}
        sx={{ alignItems: { sm: 'center' }, mb: 3 }}
      >
        <Typography variant="h4" sx={{ fontWeight: 800 }}>
          Video Library
        </Typography>
        <Typography color="text.secondary">
          Browse and monitor uploaded source videos.
        </Typography>
      </Stack>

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
            sx={{ mb: 3 }}
          >
            <TextField
              fullWidth
              size="small"
              placeholder="Search by filename..."
              value={search}
              onChange={(event) => handleSearchChange(event.target.value)}
              slotProps={{
                input: {
                  startAdornment: (
                    <SearchRoundedIcon
                      sx={{ mr: 1, color: 'text.secondary' }}
                    />
                  ),
                },
              }}
            />

            <TextField
              select
              size="small"
              value={statusFilter}
              onChange={(event) => handleStatusChange(event.target.value)}
              sx={{ minWidth: { xs: '100%', sm: 180 } }}
            >
              {statusOptions.map((status) => (
                <MenuItem key={status.value} value={status.value}>
                  {status.label}
                </MenuItem>
              ))}
            </TextField>
          </Stack>

          <Stack
            direction="row"
            sx={{ mb: 2, justifyContent: 'space-between' }}
          >
            <Typography variant="body2" color="text.secondary">
              {total} videos found
            </Typography>

            <Button
              size="small"
              onClick={() => setRefreshKey((value) => value + 1)}
              disabled={loading}
            >
              Refresh
            </Button>
          </Stack>

          {loading && (
            <Stack
              spacing={2}
              sx={{
                py: 6,
                alignItems: 'center',
                justifyContent: 'center',
              }}
            >
              <CircularProgress size={30} />
              <Typography color="text.secondary" variant="body2">
                Loading videos...
              </Typography>
            </Stack>
          )}

          {!loading && error && (
            <Alert
              severity="error"
              action={
                <Button
                  color="inherit"
                  size="small"
                  onClick={() => setRefreshKey((value) => value + 1)}
                >
                  Retry
                </Button>
              }
            >
              Failed to load videos: {error}
            </Alert>
          )}

          {!loading && !error && (
            <>
              <Grid container spacing={1.5}>
                {videos.map((video) => (
                  <Grid key={video.id} size={12}>
                    <Box
                      onClick={() =>
                        navigate(`/video-ingestion/videos/${video.id}`)
                      }
                      role="button"
                      tabIndex={0}
                      onKeyDown={(event) => {
                        if (event.key === 'Enter' || event.key === ' ') {
                          event.preventDefault()
                          navigate(`/video-ingestion/videos/${video.id}`)
                        }
                      }}
                      sx={{
                        display: 'grid',
                        gridTemplateColumns: {
                          xs: '1fr',
                          md: '2fr 0.8fr 0.8fr 1.2fr 1fr',
                        },
                        gap: 2,
                        alignItems: 'center',
                        p: 2,
                        border: 1,
                        borderColor: 'divider',
                        borderRadius: 2,
                        cursor: 'pointer',
                        '&:hover': {
                          borderColor: 'primary.main',
                          bgcolor: 'action.hover',
                        },
                      }}
                    >
                      <Stack
                        direction="row"
                        spacing={1.5}
                        sx={{ alignItems: 'center' }}
                      >
                        <VideoLibraryRoundedIcon color="action" />
                        <Box sx={{ minWidth: 0 }}>
                          <Typography
                            variant="body2"
                            sx={{ fontWeight: 700, overflowWrap: 'anywhere' }}
                          >
                            {video.original_filename}
                          </Typography>
                          <Typography
                            variant="caption"
                            color="text.secondary"
                          >
                            {video.id}
                          </Typography>
                        </Box>
                      </Stack>

                      <Box>
                        <Typography variant="caption" color="text.secondary">
                          Size
                        </Typography>
                        <Typography variant="body2">
                          {formatFileSize(video.file_size_bytes)}
                        </Typography>
                      </Box>

                      <Box>
                        <Typography variant="caption" color="text.secondary">
                          Duration
                        </Typography>
                        <Typography variant="body2">
                          {formatDuration(video.duration_ms)}
                        </Typography>
                      </Box>

                      <Box>
                        <Typography variant="caption" color="text.secondary">
                          Resolution
                        </Typography>
                        <Typography variant="body2">
                          {formatResolution(video)}
                        </Typography>
                      </Box>

                      <Stack spacing={0.5} sx={{ alignItems: 'flex-start' }}>
                        <Chip
                          size="small"
                          label={getStatusLabel(video.upload_status)}
                          color={getStatusColor(video.upload_status)}
                          variant="outlined"
                        />
                        <Typography variant="caption" color="text.secondary">
                          {formatDate(video.uploaded_at ?? video.created_at)}
                        </Typography>
                      </Stack>
                    </Box>
                  </Grid>
                ))}

                {videos.length === 0 && (
                  <Grid size={12}>
                    <Typography
                      color="text.secondary"
                      sx={{ py: 5, textAlign: 'center' }}
                    >
                      {search || statusFilter !== 'All'
                        ? 'No videos match your search or selected status.'
                        : 'No videos have been uploaded yet.'}
                    </Typography>
                  </Grid>
                )}
              </Grid>

              {total > PAGE_SIZE && (
                <Stack sx={{ mt: 3, alignItems: 'center' }}>
                  <Pagination
                    count={Math.ceil(total / PAGE_SIZE)}
                    page={page}
                    onChange={(_, value) => setPage(value)}
                    color="primary"
                  />
                </Stack>
              )}
            </>
          )}
        </CardContent>
      </Card>
    </Box>
  )
}

export default VideoLibraryPage
