export const divisions = [
  { id: 'road', name: '路基', weight: .5, planned: .7, actual: .5 },
  { id: 'bridge', name: '桥涵', weight: .3, planned: .6, actual: .5 },
  { id: 'drain', name: '排水', weight: .2, planned: .35, actual: .25 },
]
export const progressTasks = [
  { id: 'K15', name: 'K15路基填筑', division: 'road', target: 1000, planned: 700, actual: 500, pending: 80, unit: 'm³' },
  { id: 'K16', name: 'K16路基填筑', division: 'road', target: 800, planned: 560, actual: 400, pending: null, unit: 'm³' },
  { id: 'B01', name: '承台混凝土', division: 'bridge', target: 200, planned: 120, actual: 100, pending: null, unit: 'm³' },
  { id: 'D01', name: '排水沟施工', division: 'drain', target: 400, planned: 140, actual: 100, pending: null, unit: 'm' },
]
export function weightedProgress(rows: typeof divisions) {
  if (!rows.length || rows.some(row => ![row.weight, row.planned, row.actual].every(Number.isFinite) || row.weight < 0 || row.planned < 0 || row.actual < 0 || row.planned > 1 || row.actual > 1) || Math.abs(rows.reduce((sum, row) => sum + row.weight, 0) - 1) > 1e-9) return null
  const planned = rows.reduce((sum, row) => sum + row.weight * row.planned, 0)
  const actual = rows.reduce((sum, row) => sum + row.weight * row.actual, 0)
  return { planned, actual, gap: actual - planned }
}
