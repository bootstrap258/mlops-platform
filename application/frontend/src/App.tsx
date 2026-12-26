import { Box, Typography } from '@mui/material'
import { Navigate, Route, Routes } from 'react-router-dom'
import AppLayout from './components/layout/AppLayout'
import HomePage from './pages/HomePage'
import VideoIngestionPage from './pages/video-ingestion/VideoIngestionPage'
import VideoLibraryPage from './pages/video-ingestion/VideoLibraryPage'
import VideoDetailsPage from './pages/video-ingestion/VideoDetailsPage'
import VideoUploadPage from './pages/video-ingestion/VideoUploadPage'

function ComingSoon() {
  return (
    <Box sx={{ p: { xs: 2, md: 4 } }}>
      <Typography variant="h4" sx={{ fontWeight: 800, mb: 1 }}>
        Coming Soon
      </Typography>
      <Typography color="text.secondary">
        This module will be available as the platform evolves.
      </Typography>
    </Box>
  )
}

function App() {
  return (
    <Routes>
      <Route element={<AppLayout />}>
        <Route path="/" element={<HomePage />} />

        <Route path="/video-ingestion" element={<VideoIngestionPage />} />
        <Route
          path="/video-ingestion/videos"
          element={<VideoLibraryPage />}
        />
        <Route
          path="/video-ingestion/videos/:videoId"
          element={<VideoDetailsPage />}
        />
        <Route
          path="/video-ingestion/upload"
          element={<VideoUploadPage />}
        />
        <Route path="/video-ingestion/datasets" element={<ComingSoon />} />

        <Route path="/training" element={<ComingSoon />} />
        <Route path="/deployment" element={<ComingSoon />} />
        <Route path="/model-serving" element={<ComingSoon />} />
        <Route path="/drift-detection" element={<ComingSoon />} />
      </Route>

      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}

export default App