/** Orthographic orbit projection of source-derived east/north metres.
 * z is a display offset only; RouteSceneData contains no measured elevation.
 */
export type RouteSceneData = {
  schema_version: 1
  title: string
  source: { file_name: string; sha256: string; basis: string }
  origin: { longitude: number; latitude: number }
  paths: Array<{ id: string; name: string; points: Array<[number, number]> }>
  markers: Array<{ id: string; name: string; point: [number, number]; chainage_m: number | null; kind: 'chainage' | 'structure' }>
  bounds: [number, number, number, number]
  limits: string[]
}

export type RouteView = { center: [number, number]; yaw: number; pitch: number; scale: number }
export type ScenePoint = { x: number; y: number; depth: number }
export const DEFAULT_ORBIT = { yaw: -0.62, pitch: 0.72 }
export const MIN_PITCH = 0.22
const TAU = Math.PI * 2

export function normalizeBounds(bounds: readonly number[]): [number, number, number, number] {
  if (bounds.length !== 4 || !bounds.every(Number.isFinite)) return [-1, -1, 1, 1]
  return [Math.min(bounds[0], bounds[2]), Math.min(bounds[1], bounds[3]), Math.max(bounds[0], bounds[2]), Math.max(bounds[1], bounds[3])]
}

export function rotateView(view: RouteView, dx: number, dy: number): RouteView {
  const yaw = view.yaw + (Number.isFinite(dx) ? dx : 0) * 0.007
  return { ...view, yaw: ((yaw + Math.PI) % TAU + TAU) % TAU - Math.PI,
    pitch: Math.min(Math.PI / 2, Math.max(MIN_PITCH, view.pitch + (Number.isFinite(dy) ? dy : 0) * 0.006)) }
}

export function projectPoint(point: readonly number[], view: RouteView, width: number, height: number, displayZ = 0): ScenePoint | null {
  if (point.length !== 2 || ![...point, ...view.center, view.yaw, view.pitch, view.scale, width, height, displayZ].every(Number.isFinite) || view.scale <= 0) return null
  const east = point[0] - view.center[0], north = point[1] - view.center[1]
  const x = east * Math.cos(view.yaw) - north * Math.sin(view.yaw)
  const along = east * Math.sin(view.yaw) + north * Math.cos(view.yaw)
  const result = { x: width / 2 + x * view.scale,
    y: height / 2 - (along * Math.sin(view.pitch) + displayZ * Math.cos(view.pitch)) * view.scale,
    depth: along * Math.cos(view.pitch) - displayZ * Math.sin(view.pitch) }
  return Object.values(result).every(Number.isFinite) ? result : null
}

export function unprojectGround(point: { x: number; y: number }, view: RouteView, width: number, height: number): [number, number] | null {
  if (![point.x, point.y, view.scale, view.yaw, view.pitch, ...view.center, width, height].every(Number.isFinite) || view.scale <= 0 || Math.sin(view.pitch) < 0.01) return null
  const x = (point.x - width / 2) / view.scale
  const along = (height / 2 - point.y) / (view.scale * Math.sin(view.pitch))
  const world: [number, number] = [view.center[0] + x * Math.cos(view.yaw) + along * Math.sin(view.yaw),
    view.center[1] - x * Math.sin(view.yaw) + along * Math.cos(view.yaw)]
  return world.every(Number.isFinite) ? world : null
}

export function fitView(bounds: readonly number[], width: number, height: number, orbit = DEFAULT_ORBIT, padding = 44): RouteView {
  const [west, south, east, north] = normalizeBounds(bounds)
  const center: [number, number] = [west / 2 + east / 2, south / 2 + north / 2]
  const yaw = Number.isFinite(orbit.yaw) ? orbit.yaw : DEFAULT_ORBIT.yaw
  const pitch = Math.max(MIN_PITCH, Math.min(Math.PI / 2, Number.isFinite(orbit.pitch) ? orbit.pitch : DEFAULT_ORBIT.pitch))
  const unit: RouteView = { center, yaw, pitch, scale: 1 }
  const corners = [[west, south], [west, north], [east, south], [east, north]].map(p => projectPoint(p, unit, 0, 0)).filter((p): p is ScenePoint => p !== null)
  if (corners.length !== 4) return { ...unit, scale: 1e-9 }
  const spanX = Math.max(1, Math.max(...corners.map(p => p.x)) - Math.min(...corners.map(p => p.x)))
  const spanY = Math.max(1, Math.max(...corners.map(p => p.y)) - Math.min(...corners.map(p => p.y)))
  const usableWidth = Math.max(1, Number.isFinite(width) ? width - 2 * padding : 1)
  const usableHeight = Math.max(1, Number.isFinite(height) ? height - 2 * padding : 1)
  return { ...unit, scale: Math.max(1e-9, Math.min(1e6, usableWidth / spanX, usableHeight / spanY)) }
}

export function zoomView(view: RouteView, factor: number, minScale = 1e-9, maxScale = 1e6, anchor?: { x: number; y: number; width: number; height: number }): RouteView {
  const scale = Math.max(minScale, Math.min(maxScale, view.scale * (Number.isFinite(factor) && factor > 0 ? factor : 1)))
  const next = { ...view, scale }
  if (anchor) {
    const before = unprojectGround(anchor, view, anchor.width, anchor.height)
    const after = unprojectGround(anchor, next, anchor.width, anchor.height)
    if (before && after) next.center = [view.center[0] + before[0] - after[0], view.center[1] + before[1] - after[1]]
  }
  return next
}

export function hitTestMarker(points: Array<{ id: string; x: number; y: number }>, x: number, y: number, radius = 20): string | null {
  if (![x, y, radius].every(Number.isFinite) || radius < 0) return null
  let nearest: string | null = null, best = radius * radius
  for (const point of points) {
    const distance = (x - point.x) ** 2 + (y - point.y) ** 2
    if (Number.isFinite(distance) && distance <= best) { nearest = point.id; best = distance }
  }
  return nearest
}

export function gridStep(scale: number, targetPixels = 72): number {
  const raw = targetPixels / (Number.isFinite(scale) && scale > 0 ? scale : 1)
  const power = 10 ** Math.floor(Math.log10(raw)), fraction = raw / power
  return power * (fraction <= 1 ? 1 : fraction <= 2 ? 2 : fraction <= 5 ? 5 : 10)
}

/** Selected marker always has a label; the rest are chosen with screen-space collision checks. */
export function chooseLabels(points: Array<{ id: string; x: number; y: number; name: string; kind: string }>, width: number, height: number, selectedId?: string | null, limit = 10): Set<string> {
  const selected = new Set<string>(), occupied: Array<{ x: number; y: number; w: number }> = []
  const sorted = [...points].sort((a, b) => (a.id === selectedId ? -1 : b.id === selectedId ? 1 : a.kind === b.kind ? 0 : a.kind === 'structure' ? -1 : 1))
  for (const point of sorted) {
    if (![point.x, point.y].every(Number.isFinite) || point.x < 0 || point.x > width || point.y < 54 || point.y > height - 24) continue
    const w = Math.min(144, Math.max(48, [...point.name].length * 11))
    if (point.id !== selectedId && (selected.size >= limit || occupied.some(o => Math.abs(o.x - point.x) < (o.w + w) / 2 + 12 && Math.abs(o.y - point.y) < 32))) continue
    selected.add(point.id); occupied.push({ x: point.x, y: point.y, w })
  }
  return selected
}
