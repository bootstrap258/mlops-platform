import { useState } from 'react'
import { Box } from '@mui/material'
import { Outlet } from 'react-router-dom'

import AppHeader from './AppHeader'
import AppSidebar from './AppSidebar'

export default function AppLayout() {
  const [mobileOpen, setMobileOpen] = useState(false)

  return (
    <Box sx={{ display: 'flex', minHeight: '100vh' }}>
      <AppSidebar
        open={true}
        onClose={() => setMobileOpen(false)}
        variant="permanent"
      />

      <AppSidebar
        open={mobileOpen}
        onClose={() => setMobileOpen(false)}
        variant="temporary"
      />

      <Box
        component="main"
        sx={{
          flexGrow: 1,
          minWidth: 0,
          minHeight: '100vh',
        }}
      >
        <AppHeader onMenuClick={() => setMobileOpen(true)} />

        <Box sx={{ width: '100%' }}>
          <Outlet />
        </Box>
      </Box>
    </Box>
  )
}
