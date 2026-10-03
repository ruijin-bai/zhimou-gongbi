/**
 * 预警处置台与任务中心的纯逻辑测试（node:test，不依赖浏览器）
 *
 * 覆盖 T14 验收里"经理定位预警并处置""跨项目切换不串详情""未知值可见"这几条中
 * 可以脱离 DOM 判定的部分。
 */
import { test } from 'node:test'
import assert from 'node:assert/strict'

import {
  allowedActions, actionRequiresNote, lastReviewerId, blockedActions, canAct,
  canManageWarnings, ROLE_READONLY_REASON, backlogNotice,
  sortWarnings, summarizeCounts,
} from '../src/utils/warningDesk.ts'

const warning = (over = {}) => ({
  status: 'open',
  evidence_sufficient: true,
  round: 1,
  owner_id: 'u-1',
  events: [],
  severity: 'warning',
  created_at: '2026-09-24T10:00:00',
  ...over,
})

test('每个状态给出与后端一致的动作集合', () => {
  assert.deepEqual(allowedActions(warning({ status: 'open' })), ['acknowledge', 'dismiss'])
  assert.deepEqual(allowedActions(warning({ status: 'in_progress' })), ['submit_review', 'dismiss'])
  assert.deepEqual(allowedActions(warning({ status: 'pending_review' })), ['close', 'start'])
  assert.deepEqual(allowedActions(warning({ status: 'closed' })), ['reopen'])
})

test('非法状态不给出任何动作（不猜测）', () => {
  assert.deepEqual(allowedActions(warning({ status: 'weird-state' })), [])
})

test('关闭与判误报必须填说明', () => {
  assert.equal(actionRequiresNote('close'), true)
  assert.equal(actionRequiresNote('dismiss'), true)
  assert.equal(actionRequiresNote('acknowledge'), false)
})

test('自查自纠提前拦住：提交复查的人不能自己关闭', () => {
  const w = warning({
    status: 'pending_review',
    events: [
      { action: 'acknowledge', actor_id: 'u-2' },
      { action: 'submit_review', actor_id: 'u-1' },
    ],
  })
  assert.equal(lastReviewerId(w), 'u-1')
  const blocked = blockedActions(w, 'u-1')
  assert.equal(blocked.length, 1)
  assert.equal(blocked[0].action, 'close')
  assert.match(blocked[0].reason, /不得独立复查/)
  assert.equal(canAct(w, 'close', 'u-1'), false, '本人关闭必须不可点')
  assert.equal(canAct(w, 'close', 'u-9'), true, '他人复查可以关闭')
})

test('没有提交复查记录时不能关闭', () => {
  const w = warning({ status: 'pending_review', events: [{ action: 'start', actor_id: 'u-1' }] })
  const blocked = blockedActions(w, 'u-9')
  assert.equal(blocked.length, 1)
  assert.match(blocked[0].reason, /还没有提交复查记录/)
  assert.equal(canAct(w, 'close', 'u-9'), false)
})

test('不在当前状态的动作一律不可用', () => {
  const w = warning({ status: 'open' })
  assert.equal(canAct(w, 'close', 'u-9'), false)
  assert.equal(canAct(w, 'submit_review', 'u-1'), false)
  assert.equal(canAct(w, 'acknowledge', 'u-1'), true)
})

test('排序：证据不足排最前，其次严重度，最后时间', () => {
  const sorted = sortWarnings([
    warning({ evidence_sufficient: true, severity: 'critical', created_at: '2026-09-24T12:00:00' }),
    warning({ evidence_sufficient: false, severity: 'info', created_at: '2026-09-24T09:00:00' }),
    warning({ evidence_sufficient: true, severity: 'warning', created_at: '2026-09-24T11:00:00' }),
  ])
  assert.equal(sorted[0].evidence_sufficient, false, '证据不足必须最前（那是资料问题）')
  assert.equal(sorted[1].severity, 'critical')
  assert.equal(sorted[2].severity, 'warning')
})

test('计数把"证据不足"单列，不与未闭环混成一个数', () => {
  const summary = summarizeCounts({
    open: 2, acknowledged: 1, in_progress: 0, pending_review: 1,
    closed: 3, dismissed: 1, evidence_insufficient_open: 2,
  })
  assert.equal(summary.openTotal, 4)
  assert.equal(summary.evidenceInsufficient, 2)
  assert.match(summary.text, /未闭环 4 条/)
  assert.match(summary.text, /证据不足\/未报 2 条/)
})

test('计数缺失时不抛错（弱网/未加载）', () => {
  const summary = summarizeCounts(undefined)
  assert.equal(summary.openTotal, 0)
  assert.equal(summary.evidenceInsufficient, 0)
})

/* ── 角色权限一致性（T14 走查发现：项目经理无 p6:manage，按钮点了才吃 403） ── */

test('只有管理层与管理员能扫描/流转预警（与后端 p6:manage 一致）', () => {
  assert.equal(canManageWarnings('manager'), true)
  assert.equal(canManageWarnings('admin'), true)
  // 项目经理只有 p6:view：能看，不能处置
  assert.equal(canManageWarnings('project_manager'), false)
  assert.equal(canManageWarnings('technician'), false)
  assert.equal(canManageWarnings('documenter'), false)
  assert.equal(canManageWarnings(null), false)
  assert.equal(canManageWarnings(undefined), false)
})

test('只读角色的处置动作全部提前禁用并说明原因', () => {
  const w = warning({ status: 'open' })
  const blocked = blockedActions(w, 'u-1', 'project_manager')
  assert.deepEqual(blocked.map((b) => b.action), ['acknowledge', 'dismiss'])
  for (const item of blocked) assert.equal(item.reason, ROLE_READONLY_REASON)
  assert.equal(canAct(w, 'acknowledge', 'u-1', 'project_manager'), false)
  assert.equal(canAct(w, 'acknowledge', 'u-1', 'manager'), true)
})

test('不传 role 时保持原行为（历史调用处不受影响）', () => {
  const w = warning({ status: 'open' })
  assert.deepEqual(blockedActions(w, 'u-1'), [])
  assert.equal(canAct(w, 'acknowledge', 'u-1'), true)
})

test('管理层仍受"不能自查自纠"约束（权限宽不等于能自己闭环）', () => {
  const w = warning({
    status: 'pending_review',
    events: [{ action: 'submit_review', actor_id: 'u-1' }],
  })
  assert.equal(canAct(w, 'close', 'u-1', 'manager'), false)
  assert.equal(canAct(w, 'close', 'u-9', 'manager'), true)
})

/* ── 站内通知积压可见性（T16：任务积压可发现） ── */

test('有积压才提示，并在文案里带上条数与去哪里补投', () => {
  const text = backlogNotice(3)
  assert.ok(text)
  assert.match(text as string, /待发 3 条/)
  assert.match(text as string, /手动补投|定时投递/)
})

test('无积压或数据未加载时不提示（不制造噪音）', () => {
  assert.equal(backlogNotice(0), null)
  assert.equal(backlogNotice(null), null)
  assert.equal(backlogNotice(undefined), null)
  assert.equal(backlogNotice(Number.NaN), null)
})
