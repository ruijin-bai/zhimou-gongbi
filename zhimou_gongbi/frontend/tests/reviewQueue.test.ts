/**
 * 复核台队列决策的最小行为测试（node:test）
 *
 * 覆盖 T04 验收里"切第二条后只审批第二条 / 详情加载中不可批准 / 快捷键不在旧闭包里生效"。
 */
import { test } from 'node:test'
import assert from 'node:assert/strict'

import {
  reviewActionBlockReason, shouldIgnoreShortcut, nextIndexAfterRemoval,
  clampIndex, indexAfterReload,
} from '../src/utils/reviewQueue.ts'

const ready = { hasCurrent: true, loadingDetail: false, hasDetail: true, busy: false }

test('详情已就绪且空闲时可批准', () => {
  assert.equal(reviewActionBlockReason(ready), null)
})

test('详情加载中不可批准（否则批的是上一条的内容）', () => {
  assert.equal(
    reviewActionBlockReason({ ...ready, loadingDetail: true }),
    'loading-detail',
  )
})

test('详情加载失败不可批准', () => {
  assert.equal(reviewActionBlockReason({ ...ready, hasDetail: false }), 'no-detail')
})

test('队列为空不可批准', () => {
  assert.equal(reviewActionBlockReason({ ...ready, hasCurrent: false }), 'no-current')
})

test('请求处理中不可重复批准', () => {
  assert.equal(reviewActionBlockReason({ ...ready, busy: true }), 'busy')
})

test('输入框内不劫持快捷键', () => {
  assert.equal(shouldIgnoreShortcut({ tagName: 'INPUT' }, ready), true)
  assert.equal(shouldIgnoreShortcut({ tagName: 'TEXTAREA' }, ready), true)
  assert.equal(shouldIgnoreShortcut({ tagName: 'DIV', isContentEditable: true }, ready), true)
  assert.equal(shouldIgnoreShortcut({ tagName: 'DIV' }, ready), false)
})

test('退回对话框打开时不响应快捷键', () => {
  assert.equal(shouldIgnoreShortcut({ tagName: 'DIV' }, { ...ready, dialogOpen: true }), true)
})

test('删掉一条后下标停在原位，后一条顶上', () => {
  assert.equal(nextIndexAfterRemoval(0, 4), 0)
  assert.equal(nextIndexAfterRemoval(2, 4), 2)
})

test('删掉最后一条时下标回退一格，不越界', () => {
  assert.equal(nextIndexAfterRemoval(3, 3), 2)
  assert.equal(nextIndexAfterRemoval(0, 0), 0)
})

test('左右切换下标夹在 [0, len-1]', () => {
  assert.equal(clampIndex(-1, 3), 0)
  assert.equal(clampIndex(5, 3), 2)
  assert.equal(clampIndex(1, 3), 1)
  assert.equal(clampIndex(0, 0), 0)
})

test('队列刷新后按 id 找回当前条，避免"刷新跳到别人身上"', () => {
  assert.equal(indexAfterReload(['a', 'b', 'c'], 'c', 0), 2)
  assert.equal(indexAfterReload(['a', 'b', 'c'], 'gone', 5), 2)
  assert.equal(indexAfterReload(['a', 'b', 'c'], null, 1), 1)
  assert.equal(indexAfterReload([], 'a', 3), 0)
})
