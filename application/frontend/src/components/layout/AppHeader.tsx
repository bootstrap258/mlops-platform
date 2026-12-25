import {
  AppBar,
  Avatar,
  Box,
  Breadcrumbs,
  IconButton,
  Toolbar,
  Typography,
} from '@mui/material'

import MenuRoundedIcon from '@mui/icons-material/MenuRounded'
import NotificationsNoneRoundedIcon from '@mui/icons-material/NotificationsNoneRounded'
import NavigateNextRoundedIcon from '@mui/icons-material/NavigateNextRounded'
import { useLocation, useNavigate } from 'react-router-dom'

interface AppHeaderProps {
  onMenuClick: () => void
}

const pageNames: Record<string, string> = {
  '/': 'Overview',
  '/video-ingestion': 'Video Ingestion',
  '/video-ingestion/videos': 'Video Library',
  '/video-ingestion/upload': 'Upload Video',
  '/video-ingestion/datasets': 'Datasets',
  '/training': 'Distributed Training',
  '/deployment': 'Model Deployment',
  '/model-serving': 'Model Serving & Inference',
  '/drift-detection': 'Drift Detection',
}

export default function AppHeader({ onMenuClick }: AppHeaderProps) {
  const location = useLocation()
  const navigate = useNavigate()
  const currentPage = pageNames[location.pathname] ?? 'Workspace'

  return (
    <AppBar
      position="sticky"
      elevation={0}
      color="transparent"
      sx={{
        borderBottom: 1,
        borderColor: 'divider',
        bgcolor: 'background.default',
      }}
    >
      <Toolbar sx={{ minHeight: 68, px: { xs: 2, md: 3 } }}>
        <IconButton
          onClick={onMenuClick}
          sx={{ display: { md: 'none' }, mr: 1 }}
          aria-label="Open navigation"
        >
          <MenuRoundedIcon />
        </IconButton>

        <Box sx={{ flexGrow: 1, minWidth: 0 }}>
          <Breadcrumbs
            separator={<NavigateNextRoundedIcon fontSize="small" />}
          >
            <Typography
              variant="body2"
              color="text.secondary"
              onClick={() => navigate('/')}
              sx={{ cursor: 'pointer' }}
            >
              Workspace
            </Typography>
            <Typography variant="body2" sx={{ fontWeight: 600 }}>
              {currentPage}
            </Typography>
          </Breadcrumbs>
        </Box>

        <IconButton aria-label="Notifications">
          <NotificationsNoneRoundedIcon />
        </IconButton>

        <Avatar
          sx={{
            width: 34,
            height: 34,
            ml: 1,
            bgcolor: 'primary.main',
            fontSize: 14,
            fontWeight: 700,
          }}
        >
          ML
        </Avatar>
      </Toolbar>
    </AppBar>
  )
}
