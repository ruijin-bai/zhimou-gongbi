/**
 * 日报草稿本地保护的最小行为测试（node:test，不依赖浏览器）
 *
 * 覆盖 T04 验收里"未保存文字→补图→仍完整 / 刷新离页恢复草稿 / 新旧版本冲突不悄悄覆盖"。
 */
import { test, beforeEach } from 'node:test'
import assert from 'node:assert/strict'

import {
  saveDraft, readDraft, clearDraft, changedKeys, evaluateDraft,
} from '../src/utils/dailyLogDraft.ts'

/** 最小 localStorage 替身：够用、可注入故障 */
class MemoryStorage {
  private map = new Map<string, string>()
  failWrites = false
  setItem(k: string, v: string): void {
    if (this.failWrites) throw new Error('QuotaExceededError')
    this.map.set(k, v)
  }
  getItem(k: string): string | null {
    return this.map.has(k) ? (this.map.get(k) as string) : null
  }
  removeItem(k: string): void {
    this.map.delete(k)
  }
  raw(): Map<string, string> {
    return this.map
  }
}

let store: MemoryStorage

beforeEach(() => {
  store = new MemoryStorage()
  ;(globalThis as unknown as { window: unknown }).window = { localStorage: store }
})

const LOG = 'log-1'
const SERVER_AT = '2026-09-24T10:00:00'

test('草稿写入后可读回，字段值原样保留（补图刷新场景）', () => {
  const values = { completion: '今日完成垫层 200m³', personnel_count: '12' }
  assert.equal(saveDraft(LOG, SERVER_AT, values), true)

  const draft = readDraft(LOG)
  assert.ok(draft)
  assert.equal(draft.logId, LOG)
  assert.equal(draft.serverUpdatedAt, SERVER_AT)
  assert.deepEqual(draft.values, values)
})

test('不同日报的草稿互不覆盖', () => {
  saveDraft('log-a', SERVER_AT, { completion: 'A' })
  saveDraft('log-b', SERVER_AT, { completion: 'B' })
  assert.equal(readDraft('log-a')?.values.completion, 'A')
  assert.equal(readDraft('log-b')?.values.completion, 'B')
})

test('值为空字符串也照原样保存，不把"清空"误判成没填', () => {
  saveDraft(LOG, SERVER_AT, { completion: '' })
  assert.equal(readDraft(LOG)?.values.completion, '')
})

test('写入失败（配额/隐私模式）返回 false，且不抛错阻断填报', () => {
  store.failWrites = true
  assert.equal(saveDraft(LOG, SERVER_AT, { completion: 'x' }), false)
  assert.equal(readDraft(LOG), null)
})

test('损坏的 JSON / 错误 schema 版本按"没有草稿"处理，不猜测迁移', () => {
  store.setItem(`zhimou.dailyLogDraft.${LOG}`, '{ not json')
  assert.equal(readDraft(LOG), null)

  store.setItem(
    `zhimou.dailyLogDraft.${LOG}`,
    JSON.stringify({ v: 99, logId: LOG, serverUpdatedAt: SERVER_AT, values: {}, savedAt: SERVER_AT }),
  )
  assert.equal(readDraft(LOG), null)
})

test('logId 不匹配的草稿不认（防止分片串号）', () => {
  store.setItem(
    `zhimou.dailyLogDraft.${LOG}`,
    JSON.stringify({ v: 1, logId: 'other', serverUpdatedAt: SERVER_AT, values: { completion: 'x' }, savedAt: SERVER_AT }),
  )
  assert.equal(readDraft(LOG), null)
})

test('clearDraft 之后读不到（保存/提交成功后不该再提示恢复）', () => {
  saveDraft(LOG, SERVER_AT, { completion: 'x' })
  clearDraft(LOG)
  assert.equal(readDraft(LOG), null)
})

test('changedKeys 基于 trim 比较，忽略前后空白造成的假改动', () => {
  const changed = changedKeys(
    { completion: ' 垫层 ', personnel_count: '12', weather: '晴' },
    { completion: '垫层', personnel_count: '13', weather: '晴' },
  )
  assert.deepEqual(changed, ['personnel_count'])
})

test('evaluateDraft：本地有改动且版本一致 -> recoverable', () => {
  saveDraft(LOG, SERVER_AT, { completion: '本地新写的正文' })
  const result = evaluateDraft(LOG, SERVER_AT, { completion: '服务器旧正文' })
  assert.equal(result.kind, 'recoverable')
  if (result.kind === 'recoverable') assert.deepEqual(result.changedKeys, ['completion'])
})

test('evaluateDraft：编辑期间远端已更新 -> conflict（不静默覆盖）', () => {
  saveDraft(LOG, SERVER_AT, { completion: '本地新写的正文' })
  const result = evaluateDraft(LOG, '2026-09-24T11:30:00', { completion: '复核人改过的正文' })
  assert.equal(result.kind, 'conflict')
  if (result.kind === 'conflict') assert.deepEqual(result.changedKeys, ['completion'])
})

test('evaluateDraft：草稿与服务器一致 -> stale（没有恢复价值）', () => {
  saveDraft(LOG, SERVER_AT, { completion: '一样' })
  assert.equal(evaluateDraft(LOG, SERVER_AT, { completion: '一样' }).kind, 'stale')
})

test('evaluateDraft：没有草稿 -> none', () => {
  assert.equal(evaluateDraft(LOG, SERVER_AT, { completion: 'x' }).kind, 'none')
})

test('草稿里不落任何凭据类字段（只存表单文本）', () => {
  saveDraft(LOG, SERVER_AT, { completion: 'x' })
  const raw = store.raw().get(`zhimou.dailyLogDraft.${LOG}`) || ''
  for (const forbidden of ['token', 'password', 'Authorization', 'jwt']) {
    assert.equal(raw.includes(forbidden), false, `草稿不应包含 ${forbidden}`)
  }
})
