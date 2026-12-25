import {
  Card,
  CardActionArea,
  CardContent,
  Chip,
  Stack,
  Typography,
  Box,
} from '@mui/material'
import ArrowForwardRoundedIcon from '@mui/icons-material/ArrowForwardRounded'
import type { Project } from '../../types/project'

interface ProjectCardProps {
  project: Project
  onOpen: (path: string) => void
}

export default function ProjectCard({
  project,
  onOpen,
}: ProjectCardProps) {
  const isActive = project.status === 'active'
  const ProjectIcon = project.icon

  return (
    <Card
      variant="outlined"
      sx={{
        height: '100%',
        borderRadius: 3,
        transition: 'all 0.2s ease',
        '&:hover': isActive
          ? {
              transform: 'translateY(-4px)',
              boxShadow: 3,
              borderColor: 'primary.main',
            }
          : {},
      }}
    >
      <CardActionArea
        disabled={!isActive}
        onClick={() => onOpen(project.path)}
        sx={{ height: '100%', p: 1 }}
      >
        <CardContent>
          <Stack spacing={2} sx={{ height: '100%' }}>
            <Stack
              direction="row"
              sx={{
                alignItems: 'center',
                justifyContent: 'space-between',
              }}
            >
              <Box
                sx={{
                  width: 48,
                  height: 48,
                  borderRadius: 2,
                  display: 'grid',
                  placeItems: 'center',
                  bgcolor: 'action.hover',
                  color: 'primary.main',
                }}
              >
                <ProjectIcon fontSize="large" />
              </Box>

              <Chip
                size="small"
                label={isActive ? 'Available' : 'Coming soon'}
                color={isActive ? 'success' : 'default'}
                variant="outlined"
              />
            </Stack>

            <Box>
              <Typography
                variant="h6"
                gutterBottom
                sx={{ fontWeight: 700 }}
              >
                {project.name}
              </Typography>
              <Typography variant="body2" color="text.secondary">
                {project.description}
              </Typography>
            </Box>

            <Stack spacing={1}>
              {project.features.map((feature) => (
                <Typography
                  key={feature}
                  variant="body2"
                  color="text.secondary"
                >
                  • {feature}
                </Typography>
              ))}
            </Stack>

            <Stack
              direction="row"
              sx={{
                mt: 'auto',
                alignItems: 'center',
                justifyContent: 'flex-end',
              }}
            >
              {isActive && (
                <Stack
                  direction="row"
                  spacing={0.5}
                  sx={{ alignItems: 'center' }}
                >
                  <Typography variant="body2" sx={{ fontWeight: 600 }}>
                    Open project
                  </Typography>
                  <ArrowForwardRoundedIcon fontSize="small" />
                </Stack>
              )}
            </Stack>
          </Stack>
        </CardContent>
      </CardActionArea>
    </Card>
  )
}
