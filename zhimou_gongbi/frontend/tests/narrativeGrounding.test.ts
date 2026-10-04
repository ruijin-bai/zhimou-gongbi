import { test } from 'node:test'
import assert from 'node:assert/strict'
import { canApplyNarrative, narrativeSourceLink } from '../src/utils/narrativeGrounding.ts'
const base = { summary: '冻结事实归纳', risks: [], next_plan: '', grounding: { schema_version: 2, claim_rendering: 'frozen_facts_v2', quantitative_validation: 'passed', report_id: 'r', can_apply: true, status: 'current', reference_validation: 'passed', source_verdict: 'intact' } }
test('只允许当前报告、有效冻结出处的一键采纳；旧无引用文本保留但不采纳', () => {
  assert.equal(canApplyNarrative(base, 'r'), true)
  assert.equal(canApplyNarrative(base, 'other'), false)
  assert.equal(canApplyNarrative({ summary: '历史原稿' }, 'r'), false)
  for (const over of [{ can_apply: false }, { status: 'stale' }, { status: 'unverifiable' }, { reference_validation: 'failed' }, { source_verdict: 'changed' }]) assert.equal(canApplyNarrative({ ...base, grounding: { ...base.grounding, ...over } }, 'r'), false)
})
test('引用和量化两项都通过且使用当前协议才允许采纳，不修改历史载荷', () => {
  for (const over of [{ schema_version: undefined }, { schema_version: 3 }, { claim_rendering: undefined }, { claim_rendering: 'model_text' },
    { quantitative_validation: undefined }, { quantitative_validation: 'failed' }, { quantitative_validation: 'unverifiable' }, { reference_validation: 'failed' }]) {
    const rejected = { ...base, grounding: { ...base.grounding, ...over } }
    const original = JSON.stringify(rejected)
    assert.equal(canApplyNarrative(rejected, 'r'), false)
    assert.equal(JSON.stringify(rejected), original)
  }
})
test('引用来源导航只接受站内确定类型与UUID', () => {
  assert.equal(narrativeSourceLink('daily_log', 'a1000000-0000-0000-0000-000000000001'), '/daily-logs/a1000000-0000-0000-0000-000000000001')
  assert.equal(narrativeSourceLink('work_task', 'a1000000-0000-0000-0000-000000000001'), '/project-control/ledger?view=tasks&focus_task_id=a1000000-0000-0000-0000-000000000001')
  assert.equal(narrativeSourceLink('daily_log', 'https://external.test'), null)
  assert.equal(narrativeSourceLink('arbitrary-model-url', 'a1000000-0000-0000-0000-000000000001'), null)
})
test('v1即使自报current和passed也只保留历史原文，禁止一键采纳', () => {
  const old = { ...base, grounding: { ...base.grounding, schema_version: 1, quantitative_validation: 'passed', claim_rendering: 'frozen_facts_v2' } }
  const original = JSON.stringify(old)
  assert.equal(canApplyNarrative(old, 'r'), false)
  assert.equal(JSON.stringify(old), original)
})
