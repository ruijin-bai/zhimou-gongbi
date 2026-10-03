import assert from 'node:assert/strict'
import { test } from 'node:test'
import { p6ImpactGraph } from '../src/utils/p6ImpactGraph.ts'
import type { P6RiskResponse } from '../src/api/p6RiskApi.ts'

type Successor = P6RiskResponse['successors'][number]
const edge = (from: string, to: string, type: 'FS' | 'SS' | 'FF' | 'SF' = 'FS', lag: number | null = null) => ({ relation_id: `${from}-${to}`, predecessor_id: from, successor_id: to, relation_type: type, lag_hours: lag, statement: '合成来源约束' })
const task = (id: string, path: Successor['path'], milestone = false): Successor => ({ p6_task_id: id, task_code: id, task_name: `合成${id}`, is_milestone: milestone, milestone_type: milestone ? 'finish' : null, path, implication: '仅依赖关系' })
// The helper only reads identity, labels and paths; the unused service fields are not mock facts.
const data = (successors: Successor[]) => ({ p6_task_id: 'a', task_code: 'a', task_name: '合成当前作业', successors } as P6RiskResponse)

test('shared dependency is drawn once and milestone retains explicit source type', () => {
  const value = data([task('b', [edge('a', 'b')]), task('c', [edge('a', 'b'), edge('b', 'c', 'FF', -8)], true)])
  const before = JSON.stringify(value), graph = p6ImpactGraph(value)
  assert.deepEqual(graph.nodes.map(x => x.id), ['a', 'b', 'c'])
  assert.equal(graph.edges.length, 2)
  assert.equal(graph.edges[1].lag_hours, -8)
  assert.equal(graph.nodes.find(x => x.id === 'c')?.milestoneType, 'finish')
  assert.equal(JSON.stringify(value), before)
  assert.equal('impact_days' in graph, false)
})

test('node limit excludes whole paths and never connects a shortcut', () => {
  const graph = p6ImpactGraph(data([task('c', [edge('a', 'b'), edge('b', 'c')], true), task('d', [edge('a', 'd')])]), 2)
  assert.deepEqual(graph.nodes.map(x => x.id), ['a', 'd'])
  assert.deepEqual(graph.edges.map(x => x.relation_id), ['a-d'])
  assert.equal(graph.omittedSuccessors, 1)
})

test('broken, wrong-root, wrong-end and cyclic paths cannot become a graph', () => {
  for (const path of [[edge('b', 'c')], [edge('a', 'b'), edge('x', 'c')], [edge('a', 'b')], [edge('a', 'b'), edge('b', 'a'), edge('a', 'c')]]) {
    const graph = p6ImpactGraph(data([task('c', path)]))
    assert.equal(graph.edges.length, 0); assert.equal(graph.invalidPaths, 1)
  }
})

test('reused relation ID with conflicting targets is refused within and across paths', () => {
  const one = edge('a', 'b'), conflict = { ...edge('b', 'c'), relation_id: one.relation_id }
  const graph = p6ImpactGraph(data([task('b', [one]), task('c', [one, conflict])]))
  assert.equal(graph.invalidPaths, 1); assert.deepEqual(graph.edges, [one])
  assert.equal(p6ImpactGraph(data([task('c', [one, conflict])])).edges.length, 0)
})

test('all event types and unknown/zero/negative lag are preserved without conversion', () => {
  const values = ['FS', 'SS', 'FF', 'SF'] as const
  const graph = p6ImpactGraph(data(values.map((type, i) => task(`b${i}`, [edge('a', `b${i}`, type, [null, 0, -4, 8][i])]))))
  assert.deepEqual(graph.edges.map(x => x.relation_type), values)
  assert.deepEqual(graph.edges.map(x => x.lag_hours), [null, 0, -4, 8])
})

test('large source remains bounded and omitted nodes are counted explicitly', () => {
  const graph = p6ImpactGraph(data(Array.from({ length: 200 }, (_, i) => task(`s${i}`, [edge('a', `s${i}`)], i > 195))))
  assert.equal(graph.nodes.length, 12); assert.equal(graph.omittedSuccessors, 189)
  assert.ok(graph.nodes.find(x => x.id === 's199')?.milestone)
  assert.ok(graph.nodes.every(x => Number.isFinite(x.x) && Number.isFinite(x.y)))
})

test('unknown intermediate names remain unknown, invalid limit is bounded', () => {
  const graph = p6ImpactGraph(data([task('c', [edge('a', 'hidden'), edge('hidden', 'c')])]), Infinity)
  assert.equal(graph.nodes.find(x => x.id === 'hidden')?.label, '路径中间作业名称待核')
  assert.equal(graph.nodes.find(x => x.id === 'hidden')?.milestone, false)
})
