import type { Project } from '../types'

// Navigation availability only. The API independently checks identity, access,
// active project and the authoritative backend catalog before releasing geometry.
const routeProjects = [{
  id: 'd835e63b-cb84-44c6-b6c6-2172c79c2b37',
  code: 'LEKKI-LOT1-LOT2',
}]

export function hasRegisteredRoute(project: Pick<Project, 'id' | 'code'> & Partial<Pick<Project, 'is_active'>> | null): boolean {
  if (!project || project.is_active === false) return false
  const id = project.id.replace(/-/g, '').toLowerCase()
  return routeProjects.some(binding => binding.id.replace(/-/g, '') === id && binding.code === project.code)
}
