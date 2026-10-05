/**
 * T14 前端不变量测试：报表来源完整性的展示口径
 *
 * 这里守的是最容易在 UI 迭代中被悄悄改坏的一条规矩：
 * 只有「来源非空 + 没有 changed + 没有 unverifiable」才允许显示为"可核验"。
 * "无法核验"和"没有来源"都绝不能渲染成通过。
 */
import test from 'node:test'
import assert from 'node:assert/strict'
import {
  verdictMeta, summarizeIntegrity, canSubmitReportFacts, sourceKindLabel, shortHash, fmtCapturedAt, emptySourcesNotice,
} from '../src/utils/reportSources.ts'

const base = {
  verdict: 'intact' as const,
  total_sources: 3,
  intact: 3,
  changed: [],
  unverifiable: [],
  limits: [],
}

test('全部未变且来源非空才判定通过', () => {
  const s = summarizeIntegrity(base)
  assert.equal(s.passed, true)
  assert.equal(s.tone, 'ok')
  assert.deepEqual(s.reasons, [])
})

test('没有来源清单绝不能判定通过', () => {
  const s = summarizeIntegrity({ ...base, total_sources: 0, intact: 0 })
  assert.equal(s.passed, false)
  assert.equal(s.tone, 'unknown')
  assert.match(s.reasons.join('；'), /没有登记任何来源/)
})

test('unverifiable 不能判定通过，且不得用 ok 色', () => {
  const s = summarizeIntegrity({
    ...base,
    verdict: 'unverifiable',
    intact: 2,
    unverifiable: [{ source_id: 'img-1', reason: '缺少基线哈希' }],
  })
  assert.equal(s.passed, false)
  assert.notEqual(s.tone, 'ok')
  assert.match(s.reasons.join('；'), /无法核验/)
})

test('verdict 说 intact 但明细里有 changed 时按更保守的一方处理', () => {
  const s = summarizeIntegrity({
    ...base,
    verdict: 'intact',
    intact: 2,
    changed: [{ source_id: 'log-1', reason: '日报被修改' }],
  })
  assert.equal(s.passed, false)
  assert.equal(s.tone, 'bad')
  assert.match(s.reasons.join('；'), /已变化/)
})

test('integrity 缺失时显示"尚未核验"，不得当作通过', () => {
  const s = summarizeIntegrity(null)
  assert.equal(s.passed, false)
  assert.equal(s.tone, 'unknown')
  assert.deepEqual(s.reasons, ['尚未核验'])
})

test('未知 verdict 降级为"无法核验（不等于通过）"', () => {
  assert.equal(verdictMeta(undefined).tone, 'unknown')
  assert.equal(verdictMeta('weird').tone, 'unknown')
  assert.match(verdictMeta('weird').label, /不等于通过/)
  assert.equal(verdictMeta('changed').tone, 'bad')
  assert.equal(verdictMeta('intact').tone, 'ok')
})

test('来源类型未知时原样回显，不吞掉信息', () => {
  assert.equal(sourceKindLabel('daily_log'), '日报')
  assert.equal(sourceKindLabel('image'), '影像')
  assert.equal(sourceKindLabel('actual_entry'), '实绩台账')
  assert.equal(sourceKindLabel('plan_task'), '计划任务')
  assert.equal(sourceKindLabel('brand_new_kind'), 'brand_new_kind')
})

test('缺失哈希/时间显示占位符而不是空白', () => {
  assert.equal(shortHash(null), '—')
  assert.equal(shortHash(''), '—')
  assert.equal(shortHash('abcdef0123456789'), 'abcdef012345…')
  assert.equal(fmtCapturedAt(null), '—')
  assert.equal(fmtCapturedAt('2026-03-01T08:09:10.123Z'), '2026-03-01 08:09:10')
})

test('无来源提示带出后端 note，便于解释历史报表', () => {
  assert.match(emptySourcesNotice(null), /没有登记任何来源/)
  assert.match(emptySourcesNotice({ note: '升级前生成' }), /升级前生成/)
  assert.match(emptySourcesNotice({ note: null }), /可能是升级前生成的历史报表/)
})

test('合法空计算快照可提交，但不能声称无来源证据已核验', () => {
  const value = { ...base, total_sources: 0, intact: 0, verification_scope: 'report_facts' as const, expected_fact_sources: 0 }
  assert.equal(canSubmitReportFacts(value), true)
  assert.equal(summarizeIntegrity(value).passed, false)
  assert.equal(canSubmitReportFacts({ ...value, expected_fact_sources: undefined }), false)
  assert.equal(canSubmitReportFacts({ ...value, expected_fact_sources: 1 }), false)
  assert.equal(canSubmitReportFacts({ ...value, expected_fact_sources: -1 }), false)
})

test('可选照片不进入数值核验分母，缺计算来源/更改仍拒绝', () => {
  const facts = { ...base, intact: 2, verification_scope: 'report_facts' as const, expected_fact_sources: 2 }
  assert.equal(canSubmitReportFacts(facts), true)
  assert.equal(canSubmitReportFacts({ ...facts, changed: [{ source_id: 'entry', reason: 'amount changed' }] }), false)
  assert.equal(canSubmitReportFacts({ ...facts, unverifiable: [{ source_id: 'opening', reason: 'source missing' }] }), false)
  assert.equal(canSubmitReportFacts({ ...facts, verdict: 'unverifiable' }), false)
  assert.equal(canSubmitReportFacts(null), false)
})
