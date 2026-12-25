import { useNavigate } from 'react-router-dom'
import OnlinePredictionRoundedIcon from '@mui/icons-material/OnlinePredictionRounded'
import {
  Box,
  Container,
  Grid,
  Stack,
  Typography,
} from '@mui/material'

import VideoLibraryRoundedIcon from '@mui/icons-material/VideoLibraryRounded'
import ModelTrainingRoundedIcon from '@mui/icons-material/ModelTrainingRounded'
import CloudUploadRoundedIcon from '@mui/icons-material/CloudUploadRounded'
import QueryStatsRoundedIcon from '@mui/icons-material/QueryStatsRounded'

import ProjectCard from '../components/projects/ProjectCard'
import type { Project } from '../types/project'

const projects: Project[] = [
  {
    id: 'video-ingestion',
    name: 'Video Ingestion',
    description:
      'Upload, process, and manage video datasets through a distributed event-driven pipeline.',
    path: '/video-ingestion',
    status: 'active',
    icon: VideoLibraryRoundedIcon,
    features: [
      'Multipart video uploads',
      'Distributed video processing',
      'Dataset creation and annotation',
    ],
  },
  {
    id: 'distributed-training',
    name: 'Distributed Training',
    description:
      'Train and evaluate machine learning models using reproducible training pipelines.',
    path: '/training',
    status: 'planned',
    icon: ModelTrainingRoundedIcon,
    features: [
      'Experiment tracking with MLflow',
      'EfficientNet and MMDetection',
      'Training pipeline orchestration',
    ],
  },
  {
    id: 'model-deployment',
    name: 'Model Deployment',
    description:
      'Manage model versions, verify model provenance, and deploy validated models.',
    path: '/deployment',
    status: 'planned',
    icon: CloudUploadRoundedIcon,
    features: [
      'Model registry',
      'Model signing and verification',
      'Deployment and performance checks',
    ],
  },
  {
    id: 'model-serving',
    name: 'Model Serving & Inference',
    description:
      'Serve trained models through scalable inference APIs and monitor prediction performance.',
    path: '/model-serving',
    status: 'planned',
    icon: OnlinePredictionRoundedIcon,
    features: [
      'Real-time and batch inference',
      'Model loading and version management',
      'Latency and throughput monitoring',
    ],
  },
  {
    id: 'drift-detection',
    name: 'Drift Detection',
    description:
      'Monitor deployed models and detect changes in incoming data and model performance.',
    path: '/drift-detection',
    status: 'planned',
    icon: QueryStatsRoundedIcon,
    features: [
      'Data and embedding drift',
      'Inference drift',
      'Performance monitoring',
    ],
  },
]

export default function HomePage() {
  const navigate = useNavigate()

  const activeProjects = projects.filter(
    (project) => project.status === 'active',
  ).length

  return (
    <Box sx={{ minHeight: '100vh', bgcolor: 'background.default', py: 6 }}>
      <Container maxWidth="lg">
        <Stack spacing={1} sx={{ mb: 5 }}>
          <Typography
            variant="overline"
            color="primary.main"
            sx={{ fontWeight: 700, letterSpacing: 1.5 }}
          >
            MACHINE LEARNING OPERATIONS
          </Typography>

          <Typography variant="h3" sx={{ fontWeight: 800 }}>
            MLOps Platform
          </Typography>

          <Typography
            variant="h6"
            color="text.secondary"
            sx={{ maxWidth: 720, fontWeight: 400 }}
          >
            A unified workspace to build, train, deploy, and monitor machine
            learning systems.
          </Typography>
        </Stack>

        <Stack
          direction={{ xs: 'column', sm: 'row' }}
          spacing={2}
          sx={{ mb: 5 }}
        >
          <Box
            sx={{
              p: 2.5,
              border: 1,
              borderColor: 'divider',
              borderRadius: 3,
              minWidth: 180,
            }}
          >
            <Typography variant="h4" sx={{ fontWeight: 700 }}>
              {projects.length}
            </Typography>
            <Typography variant="body2" color="text.secondary">
              Total projects
            </Typography>
          </Box>

          <Box
            sx={{
              p: 2.5,
              border: 1,
              borderColor: 'divider',
              borderRadius: 3,
              minWidth: 180,
            }}
          >
            <Typography variant="h4" sx={{ fontWeight: 700 }}>
              {activeProjects}
            </Typography>
            <Typography variant="body2" color="text.secondary">
              Active projects
            </Typography>
          </Box>
        </Stack>

        <Stack spacing={1} sx={{ mb: 3 }}>
          <Typography variant="h5" sx={{ fontWeight: 700 }}>
            Your workspace
          </Typography>
          <Typography variant="body2" color="text.secondary">
            Select a project to access its tools and workflows.
          </Typography>
        </Stack>

        <Grid container spacing={3}>
          {projects.map((project) => (
            <Grid key={project.id} size={{ xs: 12, sm: 6 }}>
              <ProjectCard
                project={project}
                onOpen={(path) => navigate(path)}
              />
            </Grid>
          ))}
        </Grid>
      </Container>
    </Box>
  )
}
