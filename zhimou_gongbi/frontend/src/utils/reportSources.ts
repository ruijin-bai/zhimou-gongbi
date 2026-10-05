/**
 * reportSources —— 报表来源与完整性的展示口径（T14）
 *
 * 单独抽成纯函数模块，是为了让一条业务不变量可以被机器反复验证：
 * **"无法核验"不等于"通过"，"没有来源"更不等于"通过"。**
 * 判定必须只在一种情况下说"可核验"：来源数 > 0、且没有 changed、也没有 unverifiable。
 *
 * 这个不变量很容易在 UI 迭代里被悄悄破坏（例如为了好看把 unverifiable 也涂成绿色），
 * 所以它不能只写在注释里，必须能被 tests/reportSources.test.ts 拦住。
 */

export type IntegrityVerdict = 'intact' | 'changed' | 'unverifiable'

export interface ChangedSource {
  source_id: string
  reason: string
  expected_sha256?: string
  current_sha256?: string
}

export interface UnverifiableSource {
  source_id: string
  reason: string
}

export interface IntegrityLike {
  verification_scope?: 'report_facts' | 'all_sources_including_optional_images'
  expected_fact_sources?: number
  verdict: IntegrityVerdict
  total_sources: number
  intact: number
  changed: ChangedSource[]
  unverifiable: UnverifiableSource[]
  limits?: string[]
}

export interface SourcesLike {
  frozen?: boolean
  source_state?: string | null
  note?: string | null
  items?: unknown[]
}

/** 展示色板：ok=可核验，bad=已变化，unknown=无法核验（绝不复用 ok 的绿色） */
export type IntegrityTone = 'ok' | 'bad' | 'unknown'

const VERDICT_META: Record<IntegrityVerdict, { label: string; tone: IntegrityTone }> = {
  intact: { label: '来源全部未变（可核验）', tone: 'ok' },
  changed: { label: '来源已变化（报告数字待重新核验）', tone: 'bad' },
  unverifiable: { label: '无法核验（不等于通过）', tone: 'unknown' },
}

export const SOURCE_KIND_LABELS: Record<string, string> = {
  daily_log: '日报',
  image: '影像',
  actual_entry: '实绩台账',
  plan_task: '计划任务',
  historical_batch: '历史接入批次', historical_period: '原期间产值', opening_balance: '接入期初',
  opening_quantity: '期初工程量', progress_basis: '物理进度基准', progress_weight: '物理权重',
  plan_quantity: '分期计划量', capture_revision: '填报版本',
  ai_run: 'AI原运行', image_clue_decision: '图像线索人工办理',
}

export const sourceKindLabel = (kind: string): string => SOURCE_KIND_LABELS[kind] || kind

/** 未知/缺失 verdict 一律降级为"无法核验"，不得默认通过 */
export function verdictMeta(verdict: string | null | undefined): { label: string; tone: IntegrityTone } {
  if (verdict === 'intact' || verdict === 'changed' || verdict === 'unverifiable') {
    return VERDICT_META[verdict]
  }
  return VERDICT_META.unverifiable
}

export interface IntegritySummary {
  totalSources: number
  intact: number
  changedCount: number
  unverifiableCount: number
  /** 只有"来源非空 + 全部未变"才是 true */
  passed: boolean
  tone: IntegrityTone
  /** 为什么不是通过（给界面直接显示，避免含糊） */
  reasons: string[]
}

/**
 * 汇总完整性。核心规则：
 * - integrity 为空 → 未核验（不可说通过）；
 * - total_sources === 0 → 无来源清单，不可说通过；
 * - verdict 与明细不一致时，按**更保守**的一方处理（明细里有 changed/unverifiable 就不算通过）。
 */
export function summarizeIntegrity(integrity: IntegrityLike | null | undefined): IntegritySummary {
  if (!integrity) {
    return {
      totalSources: 0,
      intact: 0,
      changedCount: 0,
      unverifiableCount: 0,
      passed: false,
      tone: 'unknown',
      reasons: ['尚未核验'],
    }
  }
  const changedCount = integrity.changed?.length ?? 0
  const unverifiableCount = integrity.unverifiable?.length ?? 0
  const totalSources = integrity.total_sources ?? 0
  const reasons: string[] = []

  if (totalSources <= 0) reasons.push('没有登记任何来源，无法核验')
  if (changedCount > 0) reasons.push(`${changedCount} 条来源已变化，报告数字需重新核验`)
  if (unverifiableCount > 0) reasons.push(`${unverifiableCount} 条来源无法核验（不等于通过）`)
  if (integrity.verdict !== 'intact' && reasons.length === 0) {
    reasons.push(`完整性判定为 ${integrity.verdict}`)
  }

  const passed = totalSources > 0 && changedCount === 0 && unverifiableCount === 0 && integrity.verdict === 'intact'
  const tone: IntegrityTone = passed ? 'ok' : (changedCount > 0 || integrity.verdict === 'changed') ? 'bad' : 'unknown'
  return {
    totalSources,
    intact: integrity.intact ?? 0,
    changedCount,
    unverifiableCount,
    passed,
    tone,
    reasons,
  }
}

/** A valid frozen no-data report can be submitted; this does not certify missing evidence. */
export function canSubmitReportFacts(integrity: IntegrityLike | null | undefined): boolean {
  if (integrity?.verification_scope !== 'report_facts') return summarizeIntegrity(integrity).passed
  const expected = integrity.expected_fact_sources
  return Number.isInteger(expected) && (expected ?? -1) >= 0 && integrity.intact === expected
    && integrity.verdict === 'intact' && integrity.changed?.length === 0 && integrity.unverifiable?.length === 0
}

/** 内容哈希只显示前 12 位；没有哈希时明确显示"—"而不是留空（留空会被误读成"没问题"） */
export const shortHash = (value: string | null | undefined): string =>
  value ? `${value.slice(0, 12)}…` : '—'

/** ISO 时间 → 可读；空值显示"—" */
export const fmtCapturedAt = (value: string | null | undefined): string =>
  value ? value.slice(0, 19).replace('T', ' ') : '—'

/** 报表没有任何来源时的提示文案（升级前生成的历史报表常见） */
export function emptySourcesNotice(sources: SourcesLike | null | undefined): string {
  const note = sources?.note
  return `这份报表没有登记任何来源（${note || '可能是升级前生成的历史报表'}）。没有来源清单的报表无法核验，请勿当作已核实材料使用。`
}
