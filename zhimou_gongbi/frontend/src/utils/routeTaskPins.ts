import type { RouteCatalog, RoutePinState, RouteTaskItem, RouteTaskOverview } from '../api/spatial'

export const routePinLabels: Record<RoutePinState, string> = {
  attention: '有依据待办', evidence_gap: '证据或数据缺口', no_open_alert: '未查到关联未结预警', unavailable: '事实暂不可用',
}
export const routePinColors: Record<RoutePinState, string> = {
  attention: '#e36e72', evidence_gap: '#e6b462', no_open_alert: '#8eb6d7', unavailable: '#9babb6',
}
const priority: Record<RoutePinState, number> = { attention: 3, evidence_gap: 2, unavailable: 1, no_open_alert: 0 }
const sameId = (a: unknown, b: unknown) => typeof a === 'string' && typeof b === 'string' && a.toLowerCase() === b.toLowerCase()
const instant = (value: string) => Date.parse(/(?:Z|[+-]\d{2}:\d{2})$/i.test(value) ? value : `${value}Z`)
export function routeCatalogReady(data: Partial<RouteCatalog> | null | undefined): data is RouteCatalog {
  return !!data && typeof data.catalog_id === 'string' && !!data.catalog_id && typeof data.asset_sha256 === 'string' &&
    /^[a-f\d]{64}$/i.test(data.asset_sha256) && /^[a-f\d]{64}$/i.test(data.source?.sha256 || '')
}

/** Validate the API's explicit project/catalog/cutoff before exposing any task facts. */
export function routeOverviewMatches(data: RouteTaskOverview, projectId: string, catalog: RouteCatalog, dates: { as_of?: string; fact_cutoff?: string } = {}): boolean {
  if (!data || !sameId(data.project_id, projectId) || data.catalog_id !== catalog.catalog_id || data.asset_sha256 !== catalog.asset_sha256 ||
    data.source_sha256 !== catalog.source.sha256 || data.lifecycle_mode !== 'current' || data.limited !== false ||
    !/^\d{4}-\d{2}-\d{2}$/.test(data.as_of || '') || !/^\d{4}-\d{2}-\d{2}T/.test(data.fact_cutoff || '') || !Number.isFinite(instant(data.fact_cutoff)) ||
    !Array.isArray(data.items) || !Array.isArray(data.notes) || !data.notes.every(note => typeof note === 'string')) return false
  if (dates.as_of && data.as_of !== dates.as_of) return false
  if (dates.fact_cutoff && (/^\d{4}-\d{2}-\d{2}$/.test(dates.fact_cutoff) ? !data.fact_cutoff.startsWith(dates.fact_cutoff) : instant(data.fact_cutoff) !== instant(dates.fact_cutoff))) return false
  return data.items.every(item => item?.binding && sameId(item.binding.project_id, projectId) && item.binding.catalog_id === catalog.catalog_id &&
    typeof item.binding.id === 'string' && typeof item.binding.marker_id === 'string' && typeof item.binding.work_task_id === 'string' &&
    Number.isInteger(item.binding.version) && item.binding.version >= 1 && ['confirmed', 'revoked'].includes(item.binding.status) &&
    typeof item.source_current === 'boolean' && Object.prototype.hasOwnProperty.call(priority, item.pin_state) &&
    (item.task_context === null || (sameId(item.task_context?.project_id, projectId) && sameId(item.task_context?.work_task_id, item.binding.work_task_id))))
}

/** Only current, confirmed, explicitly matched task facts may colour a source marker. */
export function routeMarkerStates(catalog: RouteCatalog, items: RouteTaskItem[], projectId: string): Record<string, RoutePinState> {
  const states: Record<string, RoutePinState> = {}
  for (const item of items) {
    const binding = item.binding, context = item.task_context
    const marker = catalog.markers.find(candidate => candidate.id === binding.marker_id)
    if (!item.source_current || binding.status !== 'confirmed' || binding.active_slot !== 1 || !sameId(binding.project_id, projectId) ||
      binding.catalog_id !== catalog.catalog_id || binding.asset_sha256 !== catalog.asset_sha256 || binding.source_sha256 !== catalog.source.sha256 ||
      !marker || binding.marker_snapshot?.id !== marker.id || !context || !sameId(context.project_id, projectId) || !sameId(context.work_task_id, binding.work_task_id) ||
      !Object.prototype.hasOwnProperty.call(priority, item.pin_state)) continue
    const previous = states[marker.id]
    if (previous === undefined || priority[item.pin_state] > priority[previous]) states[marker.id] = item.pin_state
  }
  return states
}
