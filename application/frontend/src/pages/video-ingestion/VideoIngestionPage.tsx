import {
  Box,
  Card,
  CardContent,
  Chip,
  Grid,
  Stack,
  Typography,
} from '@mui/material'

import CloudUploadRoundedIcon from '@mui/icons-material/CloudUploadRounded'
import AutorenewRoundedIcon from '@mui/icons-material/AutorenewRounded'
import CheckCircleRoundedIcon from '@mui/icons-material/CheckCircleRounded'
import ErrorRoundedIcon from '@mui/icons-material/ErrorRounded'
import VideoLibraryRoundedIcon from '@mui/icons-material/VideoLibraryRounded'

const stats = [
  {
    label: 'Total Videos',
    value: '24',
    detail: 'Demo data',
    icon: VideoLibraryRoundedIcon,
    color: '#60A5FA',
  },
  {
    label: 'Processing',
    value: '08',
    detail: 'Demo data',
    icon: AutorenewRoundedIcon,
    color: '#FBBF24',
  },
  {
    label: 'Completed',
    value: '14',
    detail: 'Demo data',
    icon: CheckCircleRoundedIcon,
    color: '#34D399',
  },
  {
    label: 'Failed',
    value: '02',
    detail: 'Demo data',
    icon: ErrorRoundedIcon,
    color: '#F87171',
  },
]

const recentVideos = [
  { name: 'factory-floor-01.mp4', size: '248 MB', status: 'Completed' },
  { name: 'warehouse-camera-02.mp4', size: '512 MB', status: 'Processing' },
  { name: 'production-line-03.mp4', size: '186 MB', status: 'Queued' },
  { name: 'inspection-footage-04.mp4', size: '324 MB', status: 'Failed' },
]

function VideoIngestionPage() {
  return (
    <Box sx={{ p: { xs: 2, md: 4 } }}>
      <Stack
        direction={{ xs: 'column', sm: 'row' }}
        spacing={2}
        sx={{
          mb: 4,
          justifyContent: 'space-between',
          alignItems: { xs: 'flex-start', sm: 'center' },
        }}
      >
        <Box>
          <Typography variant="h4" sx={{ fontWeight: 800 }}>
            Video Ingestion
          </Typography>
          <Typography color="text.secondary" sx={{ mt: 1 }}>
            Upload, process, and prepare videos for machine learning workflows.
          </Typography>
        </Box>

        <Chip
          icon={<CloudUploadRoundedIcon />}
          label="Upload workflow coming next"
          color="primary"
          variant="outlined"
        />
      </Stack>

      <Grid container spacing={2.5}>
        {stats.map((stat) => {
          const Icon = stat.icon

          return (
            <Grid key={stat.label} size={{ xs: 12, sm: 6, xl: 3 }}>
              <Card
                sx={{
                  height: '100%',
                  border: 1,
                  borderColor: 'divider',
                  backgroundImage: 'none',
                }}
              >
                <CardContent>
                  <Stack
                    direction="row"
                    sx={{
                      justifyContent: 'space-between',
                      alignItems: 'center',
                    }}
                  >
                    <Typography color="text.secondary" variant="body2">
                      {stat.label}
                    </Typography>
                    <Icon sx={{ color: stat.color }} />
                  </Stack>

                  <Typography
                    variant="h4"
                    sx={{ fontWeight: 800, mt: 2, mb: 0.5 }}
                  >
                    {stat.value}
                  </Typography>

                  <Typography variant="caption" color="text.secondary">
                    {stat.detail}
                  </Typography>
                </CardContent>
              </Card>
            </Grid>
          )
        })}
      </Grid>

      <Grid container spacing={2.5} sx={{ mt: 0.5 }}>
        <Grid size={{ xs: 12, lg: 8 }}>
          <Card
            sx={{
              height: '100%',
              border: 1,
              borderColor: 'divider',
              backgroundImage: 'none',
            }}
          >
            <CardContent sx={{ p: 3 }}>
              <Typography variant="h6" sx={{ fontWeight: 700, mb: 0.5 }}>
                Recent Videos
              </Typography>
              <Typography variant="body2" color="text.secondary" sx={{ mb: 3 }}>
                Example video records — not connected to the backend yet.
              </Typography>

              <Stack spacing={0}>
                {recentVideos.map((video, index) => (
                  <Stack
                    key={video.name}
                    direction={{ xs: 'column', sm: 'row' }}
                    spacing={1}
                    sx={{
                      py: 2,
                      justifyContent: 'space-between',
                      alignItems: { xs: 'flex-start', sm: 'center' },
                      borderBottom: index === recentVideos.length - 1 ? 0 : 1,
                      borderColor: 'divider',
                    }}
                  >
                    <Box>
                      <Typography variant="body2" sx={{ fontWeight: 600 }}>
                        {video.name}
                      </Typography>
                      <Typography variant="caption" color="text.secondary">
                        {video.size}
                      </Typography>
                    </Box>

                    <Chip
                      size="small"
                      label={video.status}
                      color={
                        video.status === 'Completed'
                          ? 'success'
                          : video.status === 'Failed'
                            ? 'error'
                            : video.status === 'Processing'
                              ? 'warning'
                              : 'default'
                      }
                      variant="outlined"
                    />
                  </Stack>
                ))}
              </Stack>
            </CardContent>
          </Card>
        </Grid>

        <Grid size={{ xs: 12, lg: 4 }}>
          <Card
            sx={{
              height: '100%',
              border: 1,
              borderColor: 'divider',
              backgroundImage: 'none',
            }}
          >
            <CardContent sx={{ p: 3 }}>
              <Typography variant="h6" sx={{ fontWeight: 700, mb: 0.5 }}>
                Processing Pipeline
              </Typography>
              <Typography variant="body2" color="text.secondary" sx={{ mb: 3 }}>
                High-level processing stages.
              </Typography>

              {[
                ['1', 'Video Upload', 'Receive video in object storage'],
                ['2', 'Event Queue', 'Publish processing event to Kafka'],
                ['3', 'Distributed Processing', 'Extract frames using workers'],
                ['4', 'Dataset Preparation', 'Generate manifests and metadata'],
              ].map(([number, title, description], index) => (
                <Stack
                  key={number}
                  direction="row"
                  spacing={2}
                  sx={{ mb: index === 3 ? 0 : 3 }}
                >
                  <Box
                    sx={{
                      width: 30,
                      height: 30,
                      borderRadius: '50%',
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'center',
                      flexShrink: 0,
                      bgcolor: 'rgba(59, 130, 246, 0.14)',
                      color: 'primary.main',
                      fontWeight: 700,
                    }}
                  >
                    {number}
                  </Box>

                  <Box>
                    <Typography variant="body2" sx={{ fontWeight: 700 }}>
                      {title}
                    </Typography>
                    <Typography variant="caption" color="text.secondary">
                      {description}
                    </Typography>
                  </Box>
                </Stack>
              ))}
            </CardContent>
          </Card>
        </Grid>
      </Grid>
    </Box>
  )
}

export default VideoIngestionPage
