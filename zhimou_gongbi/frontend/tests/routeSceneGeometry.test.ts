import assert from 'node:assert/strict'
import { test } from 'node:test'
import { chooseLabels, DEFAULT_ORBIT, fitView, gridStep, hitTestMarker, MIN_PITCH, normalizeBounds, projectPoint, rotateView, unprojectGround, zoomView } from '../src/utils/routeSceneGeometry.ts'

const bounds = [-350, -125, 2400, 870]
const close = (actual: number, expected: number, tolerance = 1e-8) => assert.ok(Math.abs(actual - expected) < tolerance, `${actual} != ${expected}`)

test('fit all source bounds inside mobile and desktop padding for rotated and overhead views', () => {
  for (const [width, height] of [[366, 330], [1440, 540], [740, 430]]) {
    for (const orbit of [DEFAULT_ORBIT, { yaw: 0, pitch: Math.PI / 2 }, { yaw: 1.8, pitch: MIN_PITCH }]) {
      const view = fitView(bounds, width, height, orbit)
      for (const x of [bounds[0], bounds[2]]) for (const y of [bounds[1], bounds[3]]) {
        const point = projectPoint([x, y], view, width, height)!
        assert.ok(point.x >= 44 - 1e-6 && point.x <= width - 44 + 1e-6)
        assert.ok(point.y >= 44 - 1e-6 && point.y <= height - 44 + 1e-6)
        assert.ok(Object.values(point).every(Number.isFinite))
      }
    }
  }
})

test('east/north have correct overhead orientation; source origin does not become elevation', () => {
  const view = fitView([-100, -100, 100, 100], 400, 400, { yaw: 0, pitch: Math.PI / 2 })
  const origin = projectPoint([0, 0], view, 400, 400)!, east = projectPoint([10, 0], view, 400, 400)!, north = projectPoint([0, 10], view, 400, 400)!
  close(origin.x, 200); close(origin.y, 200)
  assert.ok(east.x > origin.x && north.y < origin.y)
  close(east.y, origin.y); close(north.x, origin.x)
})

test('projection and inverse preserve original metres across orbit/zoom/negative coordinates', () => {
  for (const orbit of [DEFAULT_ORBIT, { yaw: 2.9, pitch: 0.25 }, { yaw: -3, pitch: 1.5 }]) {
    const view = zoomView(fitView(bounds, 800, 450, orbit), 2.4)
    for (const point of [[0, 0], [-300, 33], [1500, 600]]) {
      const screen = projectPoint(point, view, 800, 450)!
      const recovered = unprojectGround(screen, view, 800, 450)!
      close(recovered[0], point[0]); close(recovered[1], point[1])
    }
  }
})

test('yaw turns east through north; pitch is bounded and yaw normalized after long drags', () => {
  const base = fitView(bounds, 800, 450)
  const changed = rotateView(base, 10000, -10000)
  assert.ok(changed.yaw >= -Math.PI && changed.yaw <= Math.PI)
  close(changed.pitch, MIN_PITCH)
  close(rotateView(base, -10000, 10000).pitch, Math.PI / 2)
  const pose = { ...base, center: [0, 0] as [number, number], yaw: Math.PI / 2, pitch: Math.PI / 2, scale: 1 }
  const east = projectPoint([10, 0], pose, 400, 400)!
  close(east.x, 200); close(east.y, 190)
})

test('wheel zoom fixes ground under the cursor and clamps scale without moving world points', () => {
  const base = fitView(bounds, 800, 450), anchor = { x: 135, y: 303, width: 800, height: 450 }
  const before = unprojectGround(anchor, base, 800, 450)!
  const zoomed = zoomView(base, 2, base.scale / 8, base.scale * 24, anchor)
  const after = unprojectGround(anchor, zoomed, 800, 450)!
  close(before[0], after[0]); close(before[1], after[1]); close(zoomed.scale, base.scale * 2)
  close(zoomView(base, 1e6, base.scale / 8, base.scale * 24).scale, base.scale * 24)
  close(zoomView(base, 1e-6, base.scale / 8, base.scale * 24).scale, base.scale / 8)
  close(zoomView(base, NaN).scale, base.scale)
})

test('hit testing selects nearest displayed marker after rotation and display-only lift', () => {
  const view = rotateView(zoomView(fitView(bounds, 390, 330), 2), 57, 23)
  const a = projectPoint([950, 310], view, 390, 330, 18 / view.scale)!
  const b = projectPoint([1300, 380], view, 390, 330, 18 / view.scale)!
  const markers = [{ id: 'synthetic-a', ...a }, { id: 'synthetic-b', ...b }]
  assert.equal(hitTestMarker(markers, a.x + 3, a.y + 2), 'synthetic-a')
  assert.equal(hitTestMarker(markers, b.x, b.y), 'synthetic-b')
  assert.equal(hitTestMarker(markers, -999, -999), null)
  assert.equal(hitTestMarker([...markers, { id: 'bad', x: NaN, y: 1 }], a.x, a.y), 'synthetic-a')
  assert.equal(hitTestMarker(markers, NaN, a.y), null)
})

test('screen-space labels are bounded, avoid header, and prioritize a selected point', () => {
  const points = Array.from({ length: 104 }, (_, i) => ({ id: `p-${i}`, name: `合成桩号${i}`, kind: 'chainage', x: 180 + i, y: 160 }))
  points.push({ id: 'header', name: '顶部遮挡', kind: 'structure', x: 160, y: 20 })
  const labels = chooseLabels(points, 390, 330, 'p-50', 5)
  assert.ok(labels.has('p-50') && labels.size <= 5)
  assert.ok(!labels.has('header'))
  assert.ok(chooseLabels(points, 390, 330, null, 5).size <= 5)
})

test('metric grid uses readable 1/2/5 increments and adapts to zoom', () => {
  for (const scale of [0.001, 0.1, 1, 8, 123]) {
    const step = gridStep(scale), normalized = step / 10 ** Math.floor(Math.log10(step))
    assert.ok([1, 2, 5].some(n => Math.abs(n - normalized) < 1e-8))
    assert.ok(step * scale >= 72 - 1e-8 && step * scale <= 180 + 1e-8)
  }
  assert.ok(gridStep(2) < gridStep(0.5))
})

test('degenerate/reversed/invalid bounds are safe and invalid points are never plotted at zero', () => {
  assert.deepEqual(normalizeBounds([5, 4, -2, -3]), [-2, -3, 5, 4])
  for (const input of [[0, 0, 0, 0], [NaN, 0, 100, 100], [-1e308, -1e308, 1e308, 1e308]]) {
    const view = fitView(input, 390, 330)
    assert.ok([...view.center, view.pitch, view.yaw, view.scale].every(Number.isFinite))
  }
  const view = fitView(bounds, 390, 330)
  assert.equal(projectPoint([NaN, 8], view, 390, 330), null)
  assert.equal(projectPoint([1, Infinity], view, 390, 330), null)
  assert.equal(unprojectGround({ x: 1, y: 1 }, { ...view, pitch: 0 }, 390, 330), null)
})
