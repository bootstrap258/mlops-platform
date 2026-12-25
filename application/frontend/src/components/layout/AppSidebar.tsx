import {
  Box,
  Divider,
  Drawer,
  List,
  ListItemButton,
  ListItemIcon,
  ListItemText,
  Typography,
} from '@mui/material'
import { useLocation, useNavigate } from 'react-router-dom'

import DashboardRoundedIcon from '@mui/icons-material/DashboardRounded'
import VideoLibraryRoundedIcon from '@mui/icons-material/VideoLibraryRounded'
import ModelTrainingRoundedIcon from '@mui/icons-material/ModelTrainingRounded'
import CloudUploadRoundedIcon from '@mui/icons-material/CloudUploadRounded'
import OnlinePredictionRoundedIcon from '@mui/icons-material/OnlinePredictionRounded'
import QueryStatsRoundedIcon from '@mui/icons-material/QueryStatsRounded'
import FolderRoundedIcon from '@mui/icons-material/FolderRounded'

interface AppSidebarProps {
  open: boolean
  onClose: () => void
  variant?: 'permanent' | 'temporary'
}

const drawerWidth = 260

const navigationItems = [
  { label: 'Overview', path: '/', icon: DashboardRoundedIcon },
  { label: 'Distributed Training', path: '/training', icon: ModelTrainingRoundedIcon },
  { label: 'Model Deployment', path: '/deployment', icon: CloudUploadRoundedIcon },
  {
    label: 'Model Serving & Inference',
    path: '/model-serving',
    icon: OnlinePredictionRoundedIcon,
  },
  { label: 'Drift Detection', path: '/drift-detection', icon: QueryStatsRoundedIcon },
]

const videoNavigationItems = [
  { label: 'Dashboard', path: '/video-ingestion', icon: DashboardRoundedIcon },
  { label: 'Video Library', path: '/video-ingestion/videos', icon: VideoLibraryRoundedIcon },
  { label: 'Upload Video', path: '/video-ingestion/upload', icon: CloudUploadRoundedIcon },
  { label: 'Datasets', path: '/video-ingestion/datasets', icon: FolderRoundedIcon },
]

export { drawerWidth }

export default function AppSidebar({
  open,
  onClose,
  variant = 'permanent',
}: AppSidebarProps) {
  const location = useLocation()
  const navigate = useNavigate()

  const videoSectionOpen = location.pathname.startsWith('/video-ingestion')

  const navigateTo = (path: string) => {
    navigate(path)
    onClose()
  }

  const drawerContent = (
    <Box sx={{ height: '100%', bgcolor: 'background.paper' }}>
      <Box sx={{ px: 3, py: 3 }}>
        <Typography variant="h6" sx={{ fontWeight: 800 }}>
          MLOps Platform
        </Typography>
        <Typography variant="caption" color="text.secondary">
          MACHINE LEARNING OPERATIONS
        </Typography>
      </Box>

      <Divider />

      <Box sx={{ px: 2, py: 2 }}>
        <Typography
          variant="overline"
          color="text.secondary"
          sx={{ px: 2, fontWeight: 700 }}
        >
          WORKSPACE
        </Typography>

        <List sx={{ mt: 1 }}>
          {navigationItems.slice(0, 1).map((item) => {
            const Icon = item.icon
            const selected = location.pathname === item.path

            return (
              <ListItemButton
                key={item.path}
                selected={selected}
                onClick={() => navigateTo(item.path)}
                sx={itemButtonStyles}
              >
                <ListItemIcon sx={getIconStyles(selected)}>
                  <Icon fontSize="small" />
                </ListItemIcon>
                <ListItemText
                  primary={item.label}
                  slotProps={{ primary: { sx: getTextStyles(selected) } }}
                />
              </ListItemButton>
            )
          })}

          <ListItemButton
            selected={videoSectionOpen}
            onClick={() => navigateTo('/video-ingestion')}
            sx={itemButtonStyles}
          >
            <ListItemIcon sx={getIconStyles(videoSectionOpen)}>
              <VideoLibraryRoundedIcon fontSize="small" />
            </ListItemIcon>
            <ListItemText
              primary="Video Ingestion"
              slotProps={{
                primary: { sx: getTextStyles(videoSectionOpen) },
              }}
            />
          </ListItemButton>

          {videoSectionOpen && (
            <List disablePadding>
              {videoNavigationItems.map((item) => {
                const Icon = item.icon
                const selected = location.pathname === item.path

                return (
                  <ListItemButton
                    key={item.path}
                    selected={selected}
                    onClick={() => navigateTo(item.path)}
                    sx={{
                      ...itemButtonStyles,
                      pl: 4,
                      minHeight: 40,
                    }}
                  >
                    <ListItemIcon sx={getIconStyles(selected)}>
                      <Icon fontSize="small" />
                    </ListItemIcon>
                    <ListItemText
                      primary={item.label}
                      slotProps={{
                        primary: { sx: getTextStyles(selected) },
                      }}
                    />
                  </ListItemButton>
                )
              })}
            </List>
          )}

          {navigationItems.slice(1).map((item) => {
            const Icon = item.icon
            const selected = location.pathname === item.path

            return (
              <ListItemButton
                key={item.path}
                selected={selected}
                onClick={() => navigateTo(item.path)}
                sx={itemButtonStyles}
              >
                <ListItemIcon sx={getIconStyles(selected)}>
                  <Icon fontSize="small" />
                </ListItemIcon>
                <ListItemText
                  primary={item.label}
                  slotProps={{ primary: { sx: getTextStyles(selected) } }}
                />
              </ListItemButton>
            )
          })}
        </List>
      </Box>

      <Box sx={{ px: 3, mt: 'auto', pb: 3 }}>
        <Divider sx={{ mb: 2 }} />
        <Typography variant="caption" color="text.secondary">
          Local Development Environment
        </Typography>
      </Box>
    </Box>
  )

  return (
    <Drawer
      variant={variant}
      open={open}
      onClose={onClose}
      sx={{
        width: variant === 'permanent' ? drawerWidth : undefined,
        flexShrink: 0,
        '& .MuiDrawer-paper': {
          width: drawerWidth,
          boxSizing: 'border-box',
          borderRight: 1,
          borderColor: 'divider',
          bgcolor: 'background.paper',
        },
      }}
    >
      {drawerContent}
    </Drawer>
  )
}

const itemButtonStyles = {
  borderRadius: 2,
  mb: 0.5,
  '&.Mui-selected': {
    bgcolor: 'rgba(59, 130, 246, 0.14)',
    color: 'primary.main',
  },
  '&.Mui-selected:hover': {
    bgcolor: 'rgba(59, 130, 246, 0.2)',
  },
}

const getIconStyles = (selected: boolean) => ({
  minWidth: 38,
  color: selected ? 'primary.main' : 'text.secondary',
})

const getTextStyles = (selected: boolean) => ({
  fontSize: 13,
  fontWeight: selected ? 700 : 500,
})