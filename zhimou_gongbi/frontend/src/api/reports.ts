/** 报表 API — weekly/monthly generate/CRUD/submit */
import client, { getLiveToken } from './client'
import type { WeeklyReport, MonthlyReport, AINarrative } from '../types'

/** 通过 fetch + Authorization 头下载文件（token 不进 URL），并触发浏览器保存。 */
async function downloadWithAuth(url: string, filename: string, isCurrent: () => boolean = () => true) {
  const token = getLiveToken()
  const res = await fetch(url, { headers: token ? { Authorization: `Bearer ${token}` } : undefined })
  if (!res.ok) throw new Error(`下载失败 (${res.status})`)
  const blob = await res.blob()
  if (token !== getLiveToken() || !isCurrent()) throw new Error('账号或报告范围已切换，请重新下载')
  const objectUrl = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = objectUrl
  a.download = filename
  document.body.appendChild(a)
  a.click()
  a.remove()
  URL.revokeObjectURL(objectUrl)
}

export interface ReportSourceItem {
  source_kind: 'daily_log' | 'image' | 'actual_entry' | 'plan_task' | 'p6_task' | 'p6_import' | 'task_plan_mapping' | 'work_task' | 'issue'
    | 'historical_batch' | 'historical_period' | 'opening_balance' | 'opening_quantity'
    | 'progress_basis' | 'progress_weight' | 'plan_quantity' | 'capture_revision' | 'ai_run' | 'image_clue_decision'
  source_id: string
  source_version: number | null
  content_sha256: string | null
  captured_at: string | null
  note: string | null
  /** 前端据此跳回原记录（T13：报告里的数字要能被追问） */
  link: string | null
}

export interface ReportCorrectionImpact {
  report_id: string
  report_kind: 'weekly' | 'monthly'
  affected: boolean
  corrections: Array<{ id: string; original_entry_id: string; released_at: string; reason: string | null }>
  note: string
}

const downloadReportPackage = (kind: 'weekly' | 'monthly', id: string, isCurrent?: () => boolean) =>
  downloadWithAuth(`/api/v1/export/report-package?report_id=${encodeURIComponent(id)}&kind=${kind}`, `${kind === 'weekly' ? '周报' : '月报'}_完整证据包_${id.slice(0, 8)}.zip`, isCurrent)

export interface ReportSourcesResult {
  report_id: string
  report_kind: 'weekly' | 'monthly'
  source_state: string | null
  frozen: boolean
  items: ReportSourceItem[]
  note: string | null
}

export interface ReportIntegrityResult {
  verification_scope?: 'report_facts' | 'all_sources_including_optional_images'
  expected_fact_sources?: number
  report_kind: string
  report_id: string
  /** intact / changed / unverifiable —— unverifiable **不等于**通过 */
  verdict: 'intact' | 'changed' | 'unverifiable'
  total_sources: number
  intact: number
  changed: Array<{ source_id: string; reason: string; expected_sha256?: string; current_sha256?: string }>
  unverifiable: Array<{ source_id: string; reason: string }>
  limits: string[]
}

/** 报表来源与完整性（T13） */
export const reportSourcesApi = {
  sources: (kind: 'weekly' | 'monthly', reportId: string) =>
    client.get(`/reports/${kind}/${reportId}/sources`) as Promise<{ code: number; data: ReportSourcesResult }>,

  integrity: (kind: 'weekly' | 'monthly', reportId: string, factsOnly = false) =>
    client.get(`/reports/${kind}/${reportId}/integrity`, { params: factsOnly ? { facts_only: true } : undefined }) as Promise<{ code: number; data: ReportIntegrityResult }>,
}

export const reportsApi = {
  correctionImpact: (kind: 'weekly' | 'monthly', id: string) =>
    client.get(`/reports/${kind}/${id}/correction-impact`) as Promise<{ code: number; data: ReportCorrectionImpact }>,

  downloadPackage: downloadReportPackage,
  downloadExcel: (kind: 'weekly' | 'monthly', id: string, isCurrent?: () => boolean) =>
    downloadWithAuth(`/api/v1/export/${kind}/${encodeURIComponent(id)}`, `${kind === 'weekly' ? '周报' : '月报'}_${id.slice(0, 8)}.xlsx`, isCurrent),
  createRevision: (kind: 'weekly' | 'monthly', id: string, reason: string) =>
    client.post(`/reports/${kind}/${id}/revisions`, { reason }) as Promise<{ code: number; data: WeeklyReport | MonthlyReport }>,

  // 周报
  listWeekly: (workpointId?: string, projectId?: string) =>
    client.get('/reports/weekly', { params: { workpoint_id: workpointId, project_id: projectId } }) as Promise<{ code: number; data: WeeklyReport[] }>,

  // workpointId 留空 = 生成项目级汇总周报（全项目合计 + 分项排行与红黄绿灯）
  generateWeekly: (weekStart: string, workpointId?: string, projectId?: string, regenerate = true, cutoffs?: { as_of?: string; fact_cutoff?: string }) =>
    client.post('/reports/weekly/generate', {
      week_start: weekStart,
      workpoint_id: workpointId || null,
      project_id: projectId || null,
      regenerate,
    }, { params: cutoffs }) as Promise<{ code: number; data: WeeklyReport }>,

  generateAllWeekly: (weekStart: string, projectId?: string) =>
    client.post('/reports/weekly/generate-all', null, { params: { week_start: weekStart, project_id: projectId } }) as Promise<{ code: number; data: WeeklyReport[]; message: string }>,

  getWeekly: (id: string) =>
    client.get(`/reports/weekly/${id}`) as Promise<{ code: number; data: WeeklyReport }>,

  updateWeekly: (id: string, data: Partial<WeeklyReport>) =>
    client.patch(`/reports/weekly/${id}`, data) as Promise<{ code: number; data: WeeklyReport }>,

  /** 同一版本完整证据包：manifest、完整来源、账本/P6与可核验影像。 */
  downloadWeeklyEvidence: (id: string) =>
    downloadReportPackage('weekly', id),

  /** AI 归纳：模型读全周日报 → 本周综述 + 风险提示 + 下周计划建议（失败即报错，不降级套模板） */
  generateWeeklyNarrative: (id: string) =>
    client.post(`/reports/weekly/${id}/ai-narrative`) as Promise<{ code: number; data: AINarrative; message: string }>,

  submitWeekly: (id: string) =>
    client.post(`/reports/weekly/${id}/submit`) as Promise<{ code: number; data: WeeklyReport }>,

  // 月报
  listMonthly: (workpointId?: string, projectId?: string) =>
    client.get('/reports/monthly', { params: { workpoint_id: workpointId, project_id: projectId } }) as Promise<{ code: number; data: MonthlyReport[] }>,

  generateMonthly: (month: string, workpointId?: string, projectId?: string, regenerate = true, cutoffs?: { as_of?: string; fact_cutoff?: string }) =>
    client.post('/reports/monthly/generate', {
      month,
      workpoint_id: workpointId || null,
      project_id: projectId || null,
      regenerate,
    }, { params: cutoffs }) as Promise<{ code: number; data: MonthlyReport }>,

  generateAllMonthly: (month: string, projectId?: string) =>
    client.post('/reports/monthly/generate-all', null, { params: { month, project_id: projectId } }) as Promise<{ code: number; data: MonthlyReport[]; message: string }>,

  getMonthly: (id: string) =>
    client.get(`/reports/monthly/${id}`) as Promise<{ code: number; data: MonthlyReport }>,

  updateMonthly: (id: string, data: Partial<MonthlyReport>) =>
    client.patch(`/reports/monthly/${id}`, data) as Promise<{ code: number; data: MonthlyReport }>,

  downloadMonthlyEvidence: (id: string) =>
    downloadReportPackage('monthly', id),

  generateMonthlyNarrative: (id: string) =>
    client.post(`/reports/monthly/${id}/ai-narrative`) as Promise<{ code: number; data: AINarrative; message: string }>,

  submitMonthly: (id: string) =>
    client.post(`/reports/monthly/${id}/submit`) as Promise<{ code: number; data: MonthlyReport }>,
}
