import test from 'node:test'
import assert from 'node:assert/strict'
import { initialConfigs, configErrors, simulateTask, canEnable, validConfigs } from '../src/components/configuration/automationDemo.ts'
import type { TrialRecord } from '../src/components/configuration/automationDemo.ts'

test('automation activation requires saved matching configuration, current successful trial and impact confirmation', () => {
  const c = { ...initialConfigs().daily, mapping: true }
  const fingerprint = JSON.stringify(c)
  const trial: TrialRecord = { id: 'r', taskId: 'daily', time: '2026-10-06T00:00:00Z', sample: '正常资料', status: 'success', fingerprint, messages: [] }
  assert.equal(canEnable(c, c, fingerprint, trial, true), true)
  assert.equal(canEnable(c, { ...c, batch: '5' }, fingerprint, trial, true), false)
  assert.equal(canEnable(c, c, '', trial, true), false)
  assert.equal(canEnable(c, c, fingerprint, { ...trial, fingerprint: 'older' }, true), false)
  assert.equal(canEnable(c, c, fingerprint, { ...trial, status: 'waiting' }, true), false)
  assert.equal(canEnable(c, c, fingerprint, trial, false), false)
  assert.equal(canEnable({ ...c, service: 'error' }, c, fingerprint, trial, true), false)
})

test('automation scenarios isolate missing evidence, conflicts and stale inputs without claiming successful writes', () => {
  const c = { ...initialConfigs().daily, mapping: true }
  for (const sample of ['缺少数量依据', '人工修改冲突', '重复来源与单位冲突'] as const) assert.equal(simulateTask(c, sample).status, 'waiting')
  assert.equal(simulateTask(c, '服务异常').status, 'failed')
  assert.equal(simulateTask(c, '输入版本已更新').status, 'stale')
  assert.equal(simulateTask({ ...c, reviewer: '' }, '正常资料').status, 'failed')
  assert.match(simulateTask({ ...c, updateDraft: false }, '正常资料').messages.join(''), /未允许更新草稿/)
  assert.match(simulateTask({ ...c, createTodo: false }, '缺少数量依据').messages.join(''), /未允许创建待办/)
})

test('automation rejects malformed stored configurations and invalid retry/time limits', () => {
  const configs = initialConfigs()
  assert.equal(validConfigs(configs), true)
  assert.equal(validConfigs({ ...configs, daily: null }), false)
  assert.equal(validConfigs({ ...configs, daily: { ...configs.daily, mapping: 'true' } }), false)
  assert.equal(validConfigs({ ...configs, daily: { ...configs.daily, service: 'invented' } }), false)
  const c = { ...configs.daily, mapping: true }
  for (const patch of [{ retries: '-1' }, { retries: '6' }, { timeout: '' }, { timeout: 'Infinity' }, { batch: '1.5' }, { budget: '-2' }]) assert.ok(configErrors({ ...c, ...patch }).length)
  assert.equal(configErrors(c).length, 0)
})
