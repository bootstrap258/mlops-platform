import type { ElementType } from 'react'

export type ProjectStatus = 'active' | 'planned'

export interface Project {
  id: string
  name: string
  description: string
  path: string
  status: ProjectStatus
  icon: ElementType
  features: string[]
}
