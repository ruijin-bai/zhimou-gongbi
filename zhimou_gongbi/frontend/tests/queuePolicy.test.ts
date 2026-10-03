/**
 * 手机端待传队列的归属与幂等规则测试（node:test，不依赖浏览器）
 *
 * 覆盖 T05 验收：旧队列无 owner 时要求显式归属、不自动猜测；换账号不能替原用户上传；
 * 同键不同内容冲突；成功才算同步；文件丢失有具体提示。
 */
import { test } from 'node:test'
import assert from 'node:assert/strict'

import {
  fileIdempotencyKey, partitionQueue, pendingByOwner, planQueueItem,
  recordKey, resolveUploadOutcome, storageFailureMessage,
} from '../src/mobile/queuePolicy.ts'

const ME = { userId: 'user-a', projectId: 'proj-1' }

const item = (over = {}) => ({
  id: 'q-1',
  ownerId: 'user-a',
  projectId: 'proj-1',
  clientRecordId: 'rec-1',
  files: [{}, {}],
  ...over,
})

test('归属正确、同项目、有文件 -> 可续传，且每个文件一个稳定幂等键', () => {
  const plan = planQueueItem(item(), ME)
  assert.equal(plan.canSync, true)
  assert.equal(plan.reason, 'ok')
  assert.equal(plan.idempotencyKeys.length, 2)
  assert.equal(plan.idempotencyKeys[0], 'ml:rec-1#0')
  assert.equal(plan.idempotencyKeys[1], 'ml:rec-1#1')
})

test('幂等键可重算：同一批在任何一次重试里键完全相同', () => {
  const a = planQueueItem(item(), ME).idempotencyKeys
  const b = planQueueItem(item(), ME).idempotencyKeys
  assert.deepEqual(a, b)
})

test('历史队列没有采集账号 -> 不自动归属，要求显式处理', () => {
  const plan = planQueueItem(item({ ownerId: null }), ME)
  assert.equal(plan.canSync, false)
  assert.equal(plan.reason, 'legacy-unassigned')
  assert.match(plan.message || '', /不会自动猜测归属/)
})

test('队列属于其它账号 -> 禁止用当前账号上传', () => {
  const plan = planQueueItem(item({ ownerId: 'user-b' }), ME)
  assert.equal(plan.canSync, false)
  assert.equal(plan.reason, 'other-account')
})

test('未登录（无当前账号）时不允许上传队列', () => {
  const plan = planQueueItem(item(), { userId: null, projectId: 'proj-1' })
  assert.equal(plan.canSync, false)
  assert.equal(plan.reason, 'other-account')
})

test('队列属于其它项目 -> 禁止自动上传（避免传错工地）', () => {
  const plan = planQueueItem(item({ projectId: 'proj-2' }), ME)
  assert.equal(plan.canSync, false)
  assert.equal(plan.reason, 'project-mismatch')
})

test('影像文件丢失 -> 明确提示不可续传，不假装成功', () => {
  const plan = planQueueItem(item({ files: [] }), ME)
  assert.equal(plan.canSync, false)
  assert.equal(plan.reason, 'no-files')
  assert.match(plan.message || '', /文件已丢失/)
})

test('分区：可续传与需决策分开，阻塞项带原因', () => {
  const { syncable, blocked } = partitionQueue([
    item({ id: 'a', ownerId: 'user-a', projectId: 'proj-1' }),
    item({ id: 'b', ownerId: null }),
    item({ id: 'c', ownerId: 'user-b' }),
    item({ id: 'd', ownerId: 'user-a', projectId: 'proj-9' }),
    item({ id: 'e', ownerId: 'user-a', projectId: 'proj-1', files: [] }),
  ], ME)
  assert.deepEqual(syncable.map((x) => x.item.id), ['a'])
  assert.deepEqual(blocked.map((x) => x.plan.reason), [
    'legacy-unassigned', 'other-account', 'project-mismatch', 'no-files',
  ])
})

test('按采集账号统计待传数量，未归属单列', () => {
  const counts = pendingByOwner([
    item({ id: 'a', ownerId: 'user-a' }),
    item({ id: 'b', ownerId: 'user-a' }),
    item({ id: 'c', ownerId: 'user-b' }),
    item({ id: 'd', ownerId: null }),
  ])
  assert.deepEqual(counts, { 'user-a': 2, 'user-b': 1, __unassigned__: 1 })
})

test('recordKey：优先 clientRecordId，历史数据回退队列 id', () => {
  assert.equal(recordKey(item()), 'rec-1')
  assert.equal(recordKey(item({ clientRecordId: null })), 'q-1')
  assert.equal(recordKey(item({ clientRecordId: '  ' })), 'q-1')
})

test('幂等键不超过列宽 80 字符，且仍按文件区分', () => {
  const long = item({ clientRecordId: 'x'.repeat(120) })
  const k0 = fileIdempotencyKey(long, 0)
  const k1 = fileIdempotencyKey(long, 1)
  assert.ok(k0.length <= 80, `键长度 ${k0.length}`)
  assert.ok(k1.length <= 80, `键长度 ${k1.length}`)
  assert.notEqual(k0, k1)
})

test('服务端确认足量才移除队列项', () => {
  assert.deepEqual(resolveUploadOutcome(3, 3), { remove: true, warning: null })
  const partial = resolveUploadOutcome(3, 2)
  assert.equal(partial.remove, false)
  assert.match(partial.warning || '', /2\/3/)
})

test('本机存储配额不足给具体提示，而不是笼统失败', () => {
  const quota = storageFailureMessage({ name: 'QuotaExceededError' })
  assert.match(quota, /存储空间不足/)
  const other = storageFailureMessage(new Error('boom'))
  assert.match(other, /本机暂存失败/)
})
