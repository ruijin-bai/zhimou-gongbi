/** The real Axios adapter/interceptors and P6 API boundary, without any socket.
 * Vite only transforms the actual TS modules in middleware mode; no server is
 * listened, config/dotenv is disabled, and every HTTP adapter is in-memory.
 */
import { after, before, test } from 'node:test'
import assert from 'node:assert/strict'
import { fileURLToPath } from 'node:url'
import { createServer, type ViteDevServer } from 'vite'
import { AxiosError, type AxiosAdapter, type AxiosInstance, type InternalAxiosRequestConfig } from 'axios'
import type { P6Task } from '../src/api/p6.ts'

let server: ViteDevServer
let client: AxiosInstance
let api: typeof import('../src/api/p6.ts').p6Api
const oldStorage = Object.getOwnPropertyDescriptor(globalThis, 'localStorage')
const oldWindow = Object.getOwnPropertyDescriptor(globalThis, 'window')
const calls: InternalAxiosRequestConfig[] = []
const params = { project_id: 'e1000000-0000-4000-8000-000000000001', import_id: 'e2000000-0000-4000-8000-000000000002', aligned: 'all' as const, q: '合成' }
const task: P6Task & { original_marker: string } = {
  id: 'e3000000-0000-4000-8000-000000000003', task_id: 'P6-ORIGINAL-17', task_code: 'C04-A', task_name: '合成排水施工',
  wbs_path: '合成 / 排水', planned_start: '2026-10-01', planned_end: '2026-10-09', planned_duration_days: null,
  planned_duration_hours: '12.5', planned_quantity: 0, quantity_unit: 'm', phys_complete_pct: null,
  workpoint_id: 'e4000000-0000-4000-8000-000000000004', workpoint_name: '合成部位', align_method: 'manual',
  align_confidence: null, excluded: false, source_status: 'captured', original_marker: 'Do not discard source fields',
}

before(async () => {
  Object.defineProperty(globalThis, 'localStorage', { configurable: true, value: { getItem: () => null, removeItem: () => {} } })
  Object.defineProperty(globalThis, 'window', { configurable: true, value: { location: { pathname: '/project-control/plan/p6', href: '' } } })
  server = await createServer({ root: fileURLToPath(new URL('../', import.meta.url)), configFile: false, envFile: false,
    server: { middlewareMode: true, hmr: false, watch: null }, appType: 'custom', logLevel: 'error' })
  const clientModule = await server.ssrLoadModule('/src/api/client.ts')
  client = clientModule.default
  api = (await server.ssrLoadModule('/src/api/p6.ts')).p6Api
})
after(async () => {
  await server?.close()
  if (oldStorage) Object.defineProperty(globalThis, 'localStorage', oldStorage); else delete (globalThis as { localStorage?: unknown }).localStorage
  if (oldWindow) Object.defineProperty(globalThis, 'window', oldWindow); else delete (globalThis as { window?: unknown }).window
})

function response(body: unknown) {
  const adapter: AxiosAdapter = async config => {
    calls.push(config)
    return { status: 200, statusText: 'OK', headers: { 'content-type': 'application/json' }, config, data: body }
  }
  client.defaults.adapter = adapter
}

test('actual Axios HTTP envelope containing a bare task array reaches both items callers intact', async () => {
  const rows = [structuredClone(task)]
  response({ code: 200, message: 'P6 original array contract', data: rows })
  const result = await api.listTasks(params)
  assert.equal(result.code, 200)
  assert.deepEqual(result.data.items, rows)
  assert.equal(result.data.items[0].id, task.id); assert.equal(result.data.items[0].task_id, task.task_id)
  assert.equal(result.data.items[0].planned_quantity, 0); assert.equal(result.data.items[0].planned_duration_days, null)
  assert.equal((result.data.items[0] as typeof task).original_marker, task.original_marker)
  const request = calls.at(-1)!
  assert.equal(request.method, 'get'); assert.equal(request.url, '/p6/tasks'); assert.equal(request.baseURL, '/api/v1')
  assert.deepEqual(request.params, params)
})

test('existing items response retains its original task and response metadata', async () => {
  const body = { code: 200, message: 'Historical items shape', data: { items: [structuredClone(task)], total: 1, source_version: 'original' } }
  response(body)
  const result = await api.listTasks(params)
  assert.deepEqual(result, body)
  assert.equal(result.data.items[0].workpoint_id, task.workpoint_id); assert.equal(result.data.items[0].excluded, false)
})

test('an explicit empty array and explicit empty items are empty results without invented rows', async () => {
  response({ code: 200, data: [] }); assert.deepEqual((await api.listTasks(params)).data.items, [])
  response({ code: 200, data: { items: [] } }); assert.deepEqual((await api.listTasks(params)).data.items, [])
})

test('missing or malformed task lists are rejected rather than silently becoming empty success', async () => {
  for (const data of [undefined, null, {}, { items: null }, { items: 'not a task list' }, 'unknown', 0, [null], [{}], [{ id: task.id, task_id: '' }]]) {
    response({ code: 200, data })
    await assert.rejects(api.listTasks(params), /作业列表.*格式|任务列表.*格式/)
  }
})

test('an actual application error envelope remains the interceptor rejection even with array data', async () => {
  response({ code: 422, message: '合成：原始P6项目范围不允许', data: [] })
  await assert.rejects(api.listTasks(params), /原始P6项目范围不允许/)
})

test('actual HTTP denial and transport failure remain errors, never an empty task list', async () => {
  client.defaults.adapter = async config => {
    throw new AxiosError('Forbidden', 'ERR_BAD_REQUEST', config, undefined,
      { status: 403, statusText: 'Forbidden', headers: {}, config, data: { message: '合成：计划权限拒绝' } })
  }
  await assert.rejects(api.listTasks(params), error => error instanceof Error && error.message === '合成：计划权限拒绝' && (error as Error & { code?: number }).code === 403)
  client.defaults.adapter = async () => { throw new AxiosError('Synthetic transport disconnected', 'ERR_NETWORK') }
  await assert.rejects(api.listTasks(params), /网络错误/)
})
