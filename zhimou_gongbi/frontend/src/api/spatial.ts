import client from './client'
import type { RouteSceneData } from '../components/route/RouteScene'
import type { TaskCenterItem } from './factLedger'

export type RouteCatalog = RouteSceneData & { catalog_id: string; asset_sha256: string }
export type RoutePinState = 'attention' | 'evidence_gap' | 'no_open_alert' | 'unavailable'
export type RouteBinding = {
  id: string; project_id: string; work_task_id: string; catalog_id: string
  asset_sha256: string; source_sha256: string; marker_id: string
  route_label: string; confirmation_note: string
  marker_snapshot: RouteSceneData['markers'][number]
  source_kind: string; status: 'confirmed' | 'revoked'; active_slot: 1 | null
  version: number; confirmed_by: string; confirmed_at: string
  revoked_by?: string | null; revoked_at?: string | null; revocation_reason?: string | null
}
export type RouteTaskItem = {
  binding: RouteBinding; source_current: boolean; stale_reason: string | null
  task_context: TaskCenterItem | null; pin_state: RoutePinState
}
export type RouteTaskOverview = {
  project_id: string; catalog_id: string; asset_sha256: string; source_sha256: string
  as_of: string; fact_cutoff: string; lifecycle_mode: 'current'
  items: RouteTaskItem[]; notes: string[]; limited: false
}
export type RouteTaskOption = {
  id: string; workpoint_id: string; workpoint_name: string
  process_code: string; process_name: string | null; source_kind: string; status: 'open'
}
export type RouteBindingCreate = {
  project_id: string; work_task_id: string; catalog_id: string
  asset_sha256: string; source_sha256: string; marker_id: string
  route_label: string; confirmation_note: string; location_confirmed: true
}

export type ProjectRoute = {
  project_id: string
  catalog: RouteCatalog | null
}

export const spatialApi = {
  getRoute: (projectId: string, signal: AbortSignal) =>
    client.get('/spatial/route', { params: { project_id: projectId }, signal }) as Promise<{ code: number; data: ProjectRoute }>,
  getOverview: (projectId: string, catalogId: string, dates: { as_of?: string; fact_cutoff?: string }, signal: AbortSignal) =>
    client.get('/spatial/overview', { params: { project_id: projectId, catalog_id: catalogId, ...dates }, signal }) as Promise<{ code: number; data: RouteTaskOverview }>,
  getTasks: (projectId: string, signal: AbortSignal) =>
    client.get('/spatial/tasks', { params: { project_id: projectId }, signal }) as Promise<{ code: number; data: { project_id: string; items: RouteTaskOption[] } }>,
  createBinding: (data: RouteBindingCreate) =>
    client.post('/spatial/bindings', data) as Promise<{ code: number; data: RouteBinding; message?: string }>,
  revokeBinding: (id: string, data: { project_id: string; expected_version: number; reason: string }) =>
    client.post(`/spatial/bindings/${encodeURIComponent(id)}/revoke`, data) as Promise<{ code: number; data: RouteBinding; message?: string }>,
}
