import React, { useEffect, useMemo, useRef, useState } from 'react'
import { chooseLabels, fitView, gridStep, hitTestMarker, projectPoint, rotateView, unprojectGround, zoomView } from '../../utils/routeSceneGeometry'
import type { RouteSceneData, RouteView, ScenePoint } from '../../utils/routeSceneGeometry'
import { routePinColors } from '../../utils/routeTaskPins'
import type { RoutePinState } from '../../api/spatial'

export type { RouteSceneData } from '../../utils/routeSceneGeometry'
type Props = { data: RouteSceneData; selectedMarkerId?: string | null; onSelect: (id: string) => void; markerStates?: Record<string, RoutePinState> }
type Size = { width: number; height: number; dpr: number }
type Marker = RouteSceneData['markers'][number]

function projectedMarkers(data: RouteSceneData, view: RouteView, size: Size, selectedId?: string | null) {
  return data.markers.flatMap(marker => {
    const head = projectPoint(marker.point, view, size.width, size.height, (marker.id === selectedId ? 26 : 18) / view.scale)
    const foot = projectPoint(marker.point, view, size.width, size.height)
    return head && foot ? [{ ...marker, ...head, foot }] : []
  })
}

function stroke(ctx: CanvasRenderingContext2D, points: Array<ScenePoint | null>, color: string, width: number) {
  ctx.beginPath()
  let started = false
  for (const point of points) {
    if (!point) { started = false; continue }
    if (started) ctx.lineTo(point.x, point.y)
    else { ctx.moveTo(point.x, point.y); started = true }
  }
  ctx.strokeStyle = color; ctx.lineWidth = width; ctx.stroke()
}

function drawScene(ctx: CanvasRenderingContext2D, data: RouteSceneData, view: RouteView, size: Size, selectedId?: string | null, markerStates: Record<string, RoutePinState> = {}) {
  const { width, height, dpr } = size
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
  ctx.fillStyle = '#071a2c'; ctx.fillRect(0, 0, width, height)
  ctx.lineJoin = 'round'; ctx.lineCap = 'round'
  const step = gridStep(view.scale)
  const visible = [[0, 0], [width, 0], [0, height], [width, height]].map(([x, y]) => unprojectGround({ x, y }, view, width, height)).filter((p): p is [number, number] => p !== null)
  if (visible.length) {
    const minE = Math.floor(Math.min(...visible.map(p => p[0])) / step) * step
    const minN = Math.floor(Math.min(...visible.map(p => p[1])) / step) * step
    const maxE = Math.max(...visible.map(p => p[0])) + step, maxN = Math.max(...visible.map(p => p[1])) + step
    for (let east = minE, count = 0; east <= maxE && count < 64; east += step, count++) {
      stroke(ctx, [[east, minN], [east, maxN]].map(p => projectPoint(p, view, width, height, -12 / view.scale)), '#173b52', 0.7)
    }
    for (let north = minN, count = 0; north <= maxN && count < 64; north += step, count++) {
      stroke(ctx, [[minE, north], [maxE, north]].map(p => projectPoint(p, view, width, height, -12 / view.scale)), '#173b52', 0.7)
    }
  }
  // Each original path is separate. The band thickness is in display pixels,
  // not road width, terrain elevation, or an inferred connection across gaps.
  for (const path of data.paths) {
    const upper = path.points.map(p => projectPoint(p, view, width, height))
    const lower = path.points.map(p => projectPoint(p, view, width, height, -12 / view.scale))
    stroke(ctx, lower, '#020d17', 15)
    ctx.fillStyle = '#214e68'
    for (let i = 1; i < upper.length; i++) {
      const a = upper[i - 1], b = upper[i], c = lower[i], d = lower[i - 1]
      if (!a || !b || !c || !d) continue
      ctx.beginPath(); ctx.moveTo(a.x, a.y); ctx.lineTo(b.x, b.y); ctx.lineTo(c.x, c.y); ctx.lineTo(d.x, d.y); ctx.closePath(); ctx.fill()
    }
    stroke(ctx, upper, '#41b6d6', 7)
    stroke(ctx, upper, '#c5f0fa', 1.4)
  }
  const markers = projectedMarkers(data, view, size, selectedId).sort((a, b) => b.depth - a.depth)
  const labels = chooseLabels(markers, width, height, selectedId, width < 500 ? 5 : 11)
  ctx.font = '12px system-ui, sans-serif'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle'
  for (const marker of markers) {
    if (marker.x < -20 || marker.x > width + 20 || marker.y < -40 || marker.y > height + 40) continue
    const active = marker.id === selectedId, color = markerStates[marker.id] ? routePinColors[markerStates[marker.id]] : active || marker.kind === 'structure' ? '#ffc86b' : '#79cfe6'
    stroke(ctx, [marker.foot, marker], color, active ? 2 : 1)
    if (active) {
      ctx.beginPath(); ctx.arc(marker.x, marker.y, 11, 0, Math.PI * 2); ctx.fillStyle = `${color}25`; ctx.fill()
      ctx.strokeStyle = color; ctx.lineWidth = 1; ctx.stroke()
    }
    ctx.beginPath(); ctx.arc(marker.x, marker.y, active ? 5 : 3.5, 0, Math.PI * 2)
    ctx.fillStyle = color; ctx.fill(); ctx.strokeStyle = '#071a2c'; ctx.lineWidth = 1.5; ctx.stroke()
    if (labels.has(marker.id)) {
      const chars = [...marker.name], name = chars.length > 14 ? `${chars.slice(0, 13).join('')}…` : marker.name
      const textWidth = Math.min(width - 12, ctx.measureText(name).width + 14)
      const labelX = Math.min(width - textWidth / 2 - 6, Math.max(textWidth / 2 + 6, marker.x))
      const labelY = Math.max(13, marker.y - 17)
      ctx.fillStyle = '#0c2538'; ctx.fillRect(labelX - textWidth / 2, labelY - 10, textWidth, 20)
      ctx.strokeStyle = active ? '#c49b55' : '#28546b'; ctx.lineWidth = 0.7; ctx.strokeRect(labelX - textWidth / 2, labelY - 10, textWidth, 20)
      ctx.fillStyle = color; ctx.fillText(name, labelX, labelY)
    }
  }
  // Ground scale and compass: only east/north plane metres are represented.
  const scaleMetres = step * view.scale > width / 3 ? step / 2 : step
  const bar = scaleMetres * view.scale, label = `${Number(scaleMetres.toPrecision(3)).toLocaleString('zh-CN')} m`
  ctx.strokeStyle = '#90b4c8'; ctx.lineWidth = 1
  ctx.beginPath(); ctx.moveTo(20, height - 29); ctx.lineTo(20 + bar, height - 29)
  ctx.moveTo(20, height - 33); ctx.lineTo(20, height - 25); ctx.moveTo(20 + bar, height - 33); ctx.lineTo(20 + bar, height - 25); ctx.stroke()
  ctx.fillStyle = '#aec4d2'; ctx.textAlign = 'left'; ctx.fillText(label, 20, height - 14)
  const compass: RouteView = { ...view, center: [0, 0], scale: 24 }
  const north = projectPoint([0, 1], compass, 0, 0)!, east = projectPoint([1, 0], compass, 0, 0)!
  const base = { x: width - 42, y: height - 37 }
  stroke(ctx, [{ ...base, depth: 0 }, { x: base.x + north.x, y: base.y + north.y, depth: 0 }], '#e0d2aa', 1.5)
  stroke(ctx, [{ ...base, depth: 0 }, { x: base.x + east.x, y: base.y + east.y, depth: 0 }], '#71afcd', 1.5)
  ctx.textAlign = 'center'; ctx.fillStyle = '#e0d2aa'; ctx.fillText('N', base.x + north.x, base.y + north.y - 9)
  ctx.fillStyle = '#71afcd'; ctx.fillText('E', base.x + east.x + 8, base.y + east.y)
}

const buttonStyle: React.CSSProperties = { border: '1px solid #3b5c73', background: '#102e43', color: '#e1edf4', borderRadius: 5,
  padding: '7px 10px', font: 'inherit', fontSize: 12, minHeight: 34, cursor: 'pointer', whiteSpace: 'nowrap' }

export default function RouteScene({ data, selectedMarkerId, onSelect, markerStates }: Props) {
  const host = useRef<HTMLDivElement>(null), canvas = useRef<HTMLCanvasElement>(null)
  const [size, setSize] = useState<Size>({ width: 800, height: 420, dpr: 1 })
  const [view, setView] = useState<RouteView>(() => fitView(data.bounds, 800, 420))
  const [localSelected, setLocalSelected] = useState<string | null>(null)
  const [cruise, setCruise] = useState(false), [reducedMotion, setReducedMotion] = useState(false)
  const drag = useRef<{ id: number; startX: number; startY: number; x: number; y: number; moved: boolean } | null>(null)
  const activeId = selectedMarkerId === undefined ? localSelected : selectedMarkerId
  const state = useRef({ view, size, activeId }); state.current = { view, size, activeId }
  const limits = useMemo(() => { const fit = fitView(data.bounds, size.width, size.height); return { min: fit.scale / 8, max: fit.scale * 24 } }, [data.bounds, size.width, size.height])
  const limitRef = useRef(limits); limitRef.current = limits
  const selected = data.markers.find(m => m.id === activeId)

  useEffect(() => {
    const element = host.current
    if (!element) return
    const measure = () => {
      const rect = element.getBoundingClientRect()
      const next = { width: Math.max(1, Math.round(rect.width)), height: Math.max(1, Math.round(rect.height)), dpr: Math.min(2, Math.max(1, window.devicePixelRatio || 1)) }
      setSize(old => old.width === next.width && old.height === next.height && old.dpr === next.dpr ? old : next)
    }
    const observer = new ResizeObserver(measure); observer.observe(element)
    window.addEventListener('resize', measure); measure()
    return () => { observer.disconnect(); window.removeEventListener('resize', measure) }
  }, [])

  useEffect(() => { setView(current => fitView(data.bounds, size.width, size.height, current)); setCruise(false) }, [data.bounds, size.width, size.height])
  useEffect(() => { setView(fitView(data.bounds, state.current.size.width, state.current.size.height)); setLocalSelected(null); setCruise(false); drag.current = null }, [data.source.sha256])
  useEffect(() => {
    const marker = data.markers.find(m => m.id === selectedMarkerId)
    if (marker && marker.point.every(Number.isFinite)) setView(current => ({ ...current, center: [...marker.point] }))
  }, [selectedMarkerId, data.markers])
  useEffect(() => {
    const media = window.matchMedia('(prefers-reduced-motion: reduce)')
    const update = () => { setReducedMotion(media.matches); if (media.matches) setCruise(false) }
    const visibility = () => { if (document.hidden) setCruise(false) }
    update(); media.addEventListener('change', update); document.addEventListener('visibilitychange', visibility)
    return () => { media.removeEventListener('change', update); document.removeEventListener('visibilitychange', visibility) }
  }, [])
  useEffect(() => {
    if (!cruise || reducedMotion || document.hidden) return
    let frame = 0, last = 0
    const tick = (time: number) => {
      // React may execute the updater after `last` changes: capture this frame's delta.
      const delta = last ? Math.max(0, Math.min(50, time - last)) * 0.025 : 0
      if (delta) setView(current => rotateView(current, delta, 0))
      last = time; frame = requestAnimationFrame(tick)
    }
    frame = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(frame)
  }, [cruise, reducedMotion])
  useEffect(() => {
    const element = canvas.current
    if (!element) return
    const frame = requestAnimationFrame(() => {
      element.width = Math.round(size.width * size.dpr); element.height = Math.round(size.height * size.dpr)
      const context = element.getContext('2d')
      if (context) drawScene(context, data, view, size, activeId, markerStates)
    })
    return () => cancelAnimationFrame(frame)
  }, [view, size, data, activeId, markerStates])
  useEffect(() => {
    const element = canvas.current
    if (!element) return
    const wheel = (event: WheelEvent) => {
      event.preventDefault(); setCruise(false)
      const rect = element.getBoundingClientRect(), { min, max } = limitRef.current
      setView(current => zoomView(current, Math.exp(-Math.max(-180, Math.min(180, event.deltaY)) * 0.002), min, max,
        { x: event.clientX - rect.left, y: event.clientY - rect.top, width: state.current.size.width, height: state.current.size.height }))
    }
    element.addEventListener('wheel', wheel, { passive: false })
    return () => element.removeEventListener('wheel', wheel)
  }, [])

  const locate = (marker: Marker) => {
    setCruise(false); setLocalSelected(marker.id); setView(current => ({ ...current, center: [...marker.point] })); onSelect(marker.id)
  }
  const endPointer = (event: React.PointerEvent<HTMLCanvasElement>, cancelled = false) => {
    const current = drag.current
    if (!current || current.id !== event.pointerId) return
    drag.current = null
    if (event.currentTarget.hasPointerCapture(event.pointerId)) event.currentTarget.releasePointerCapture(event.pointerId)
    if (!cancelled && !current.moved) {
      const rect = event.currentTarget.getBoundingClientRect(), { view: pose, size: dimensions, activeId: active } = state.current
      const id = hitTestMarker(projectedMarkers(data, pose, dimensions, active), event.clientX - rect.left, event.clientY - rect.top, event.pointerType === 'touch' ? 26 : 18)
      const marker = data.markers.find(m => m.id === id)
      if (marker) locate(marker)
    }
  }
  const zoom = (factor: number) => { setCruise(false); setView(current => zoomView(current, factor, limits.min, limits.max)) }

  return <section data-testid="route-scene" style={{ minWidth: 0, width: '100%', maxWidth: '100%', overflow: 'hidden', border: '1px solid #29495f', borderRadius: 8, background: '#071a2c', color: '#e1edf4' }}>
    <div role="group" aria-label="线路视角" style={{ display: 'flex', flexWrap: 'wrap', gap: 6, padding: 10, borderBottom: '1px solid #29495f' }}>
      <button type="button" style={buttonStyle} onClick={() => { setCruise(false); setView(fitView(data.bounds, size.width, size.height, { yaw: 0, pitch: Math.PI / 2 })) }}>俯视</button>
      <button type="button" style={buttonStyle} onClick={() => { setCruise(false); setView(fitView(data.bounds, size.width, size.height)) }}>立体</button>
      <button type="button" style={buttonStyle} onClick={() => { setCruise(false); setView(current => fitView(data.bounds, size.width, size.height, current)) }}>全线</button>
      <button type="button" style={buttonStyle} onClick={() => zoom(1.3)} aria-label="放大">放大</button>
      <button type="button" style={buttonStyle} onClick={() => zoom(1 / 1.3)} aria-label="缩小">缩小</button>
      <button type="button" style={{ ...buttonStyle, opacity: reducedMotion ? 0.5 : 1 }} disabled={reducedMotion} aria-pressed={cruise}
        title={reducedMotion ? '系统已开启减少动态效果，巡航关闭' : '缓慢旋转视角，操作场景后停止'} onClick={() => setCruise(value => !value)}>{cruise ? '停止巡航' : '开始巡航'}</button>
    </div>
    <div ref={host} style={{ position: 'relative', height: 'clamp(330px, 52vw, 540px)', minWidth: 0, overflow: 'hidden' }}>
      <canvas ref={canvas} data-testid="route-scene-canvas" data-scene-view={JSON.stringify(view)} data-marker-states={JSON.stringify(markerStates || {})} aria-label="工程线路立体场景"
        aria-describedby="route-scene-help" tabIndex={0} style={{ display: 'block', width: '100%', height: '100%', touchAction: 'none', cursor: drag.current ? 'grabbing' : 'grab' }}
        onPointerDown={event => {
          if (event.button !== 0 || drag.current) return
          setCruise(false); drag.current = { id: event.pointerId, startX: event.clientX, startY: event.clientY, x: event.clientX, y: event.clientY, moved: false }
          event.currentTarget.setPointerCapture(event.pointerId)
        }}
        onPointerMove={event => {
          const current = drag.current
          if (!current || current.id !== event.pointerId) return
          const dx = event.clientX - current.x, dy = event.clientY - current.y
          current.moved ||= Math.hypot(event.clientX - current.startX, event.clientY - current.startY) > 5
          current.x = event.clientX; current.y = event.clientY
          if (current.moved) setView(value => rotateView(value, dx, dy))
        }}
        onPointerUp={event => endPointer(event)} onPointerCancel={event => endPointer(event, true)}
        onLostPointerCapture={() => { drag.current = null }}
        onKeyDown={event => {
          if (['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown', '+', '=', '-'].includes(event.key)) {
            event.preventDefault(); setCruise(false)
            if (event.key === '+' || event.key === '=') zoom(1.3)
            else if (event.key === '-') zoom(1 / 1.3)
            else setView(current => rotateView(current, event.key === 'ArrowLeft' ? -10 : event.key === 'ArrowRight' ? 10 : 0, event.key === 'ArrowUp' ? -10 : event.key === 'ArrowDown' ? 10 : 0))
          }
        }}>线路平面投影。点位也可从页面点位列表选择。</canvas>
      <div style={{ position: 'absolute', left: 14, top: 14, right: 14, pointerEvents: 'none', maxWidth: 'calc(100% - 28px)' }}>
        <div style={{ fontSize: 13, fontWeight: 600, textOverflow: 'ellipsis', overflow: 'hidden', whiteSpace: 'nowrap', color: '#d8e8f3' }}>{data.title}</div>
        <div style={{ fontSize: 11, marginTop: 4, color: '#90afc3' }}>米制网格 · 拖动旋转 / 滚轮缩放</div>
      </div>
      {!data.paths.some(path => path.points.length > 1) && <div style={{ position: 'absolute', inset: 0, display: 'grid', placeItems: 'center', color: '#aec4d2' }}>来源中暂无可绘线路</div>}
    </div>
    <div id="route-scene-help" style={{ padding: '10px 12px', borderTop: '1px solid #29495f', color: '#9db7c9', fontSize: 11, lineHeight: 1.6, overflowWrap: 'anywhere' }}>
      <div style={{ color: selected ? '#ffc86b' : '#9db7c9' }}>{selected ? `已定位：${selected.name}${selected.chainage_m === null || !Number.isFinite(selected.chainage_m) ? '' : ` · ${selected.chainage_m.toLocaleString('zh-CN')} m`}` : '点击点位定位；方向键旋转，+ / − 缩放。'}</div>
      <div>示意立体投影 · 高度非测绘高程 · 线带宽度仅为显示效果</div>
    </div>
  </section>
}
