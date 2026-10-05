/** 现场闭环 API：工作台 / 快报 / Agent / 进度 / 固定模板报告 / 周产值台账 */
import client from './client'

type Resp<T> = Promise<{ code: number; message?: string; data: T }>

export type ViewKey = 'leader' | 'engineering' | 'commercial' | 'safety' | 'field'
export type Severity = 'critical' | 'high' | 'medium' | 'low' | 'info'

export interface Evidence { type: string; id: string; label: string; value: unknown }

export interface Suggestion {
  id: string
  run_id: string
  project_id: string
  agent_code: string
  agent_name: string
  kind: string
  severity: Severity
  title: string
  body: string | null
  evidence: Evidence[]
  proposed_action: Record<string, any> | null
  subject_type: string | null
  subject_id: string | null
  audience: string | null
  status: 'open' | 'accepted' | 'rejected' | 'corrected' | 'resolved' | 'expired'
  decided_by: string | null
  decided_at: string | null
  decision_note: string | null
  correction: Record<string, unknown> | null
  result_type: string | null
  result_id: string | null
  created_at: string
}

export interface AgentRun {
  id: string
  agent_code: string
  agent_name: string
  trigger: string
  subject_type: string | null
  subject_id: string | null
  engine: string
  status: string
  tool_calls: { tool: string; args: Record<string, unknown>; summary: unknown }[]
  output: Record<string, any> | null
  error: string | null
  started_at: string
  duration_ms: number | null
}

export interface AgentInfo {
  code: string
  name: string
  domain: string
  duty: string
  tools: string[]
  suggestion_stats: Record<string, number>
  last_run: AgentRun | null
}

export interface ValueLine { currency: string; bac: number | null; pv: number | null; ev: number | null; spi: number | null; ev_pct?: number | null; pv_pct?: number | null }

export interface Cause { code: string; text: string; evidence: { type: string; ids: string[] } }

export interface Activity {
  p6_task_id: string
  task_code: string
  task_name: string
  wbs_path?: string
  baseline_start: string | null
  baseline_finish: string | null
  current_finish: string | null
  is_critical: boolean | null
  critical_basis?: string
  total_float_hours: number | null
  total_float_days?: number | null
  finish_float_days?: number | null
  float_basis?: string
  calendar: string
  calendar_basis: string
  mapped: boolean
  milestone?: boolean
  work_tasks: { work_task_id: string; label: string; allocation_ratio: number; target_quantity: number | null; unit: string | null; unit_price: number | null; currency: string | null }[]
  risk: 'high' | 'medium' | 'low' | 'unknown' | 'milestone'
  risk_reasons: string[]
  unit?: string | null
  actual_quantity?: number | null
  target_quantity?: number | null
  planned_quantity_to_date?: number | null
  actual_pct?: number | null
  planned_pct?: number | null
  pct_gap?: number | null
  quantity_gap?: number | null
  value?: ValueLine[]
  recent_rate?: number | null
  recent_window?: string
  required_rate?: number | null
  remaining_quantity?: number | null
  workdays_left_in_plan?: number
  forecast_finish?: string | null
  forecast_driver?: string
  forecast_basis?: string
  slip_workdays?: number | null
  completion_delay_lower_bound_workdays?: number
  pending_quantity?: number | null
  entry_count?: number
  entry_ids?: string[]
  causes?: Cause[]
  downstream?: { p6_task_id: string; task_code: string; task_name: string; is_critical: boolean | null; total_float_hours: number | null }[]
}

export interface QuantityGroup { group: string; unit: string; target: number; actual: number; planned_to_date: number | null; actual_pct: number | null; planned_pct: number | null; activities?: number }
export interface WeekPoint { week_start: string; currency: string; ev: number | null; pv: number | null; external_real: number | null; external_synthetic: number | null }

export interface ProgressAnalysis {
  project_id: string
  as_of: string
  plan: null | { import_id: string; file_name: string; data_date: string | null; baseline_name: string | null; has_calendar: boolean; has_relations: boolean; has_float: boolean; activity_count: number; mapped_activity_count: number; calendars_parsed: number; sha256: string }
  activities: Activity[]
  quantity_groups: QuantityGroup[]
  value: ValueLine[]
  schedule: { high: number; medium: number; low: number; unknown: number; max_completion_delay_lower_bound_workdays: number; statement: string; milestones?: Partial<Activity>[] }
  weekly: WeekPoint[]
  notes: string[]
  method: Record<string, string>
}

export interface Workbench {
  view: ViewKey
  views: Record<ViewKey, string>
  default_view: ViewKey
  as_of: string
  [key: string]: any
}

export interface CaptureCandidate { work_task_id: string; workpoint_id: string; label: string; workpoint_name: string; process_name: string; unit: string | null; score: number; reasons: { factor: string; points: number; detail: string }[]; has_price: boolean }
export interface CaptureQuestion { key: string; prompt: string; options?: { value: string; label: string }[]; default?: number; default_source?: string }
export interface CaptureDraft {
  id: string
  project_id: string
  client_draft_id: string
  channel: string
  raw_text: string | null
  occurrence_date: string | null
  image_ids: string[]
  parse: null | {
    fields: Record<string, { value: any; span?: string; unit?: string }>
    candidates: CaptureCandidate[]
    attribution_confidence: 'high' | 'medium' | 'low' | 'none'
    questions: CaptureQuestion[]
    defaults: null | { date: string; personnel_count: number | null; machinery_count: number | null }
    hints: { agent: string; text: string }[]
    boundary: string
    engine: string
    error?: string
  }
  confirmed: Record<string, any> | null
  corrections: { field: string; ai: unknown; human: unknown }[]
  status: 'draft' | 'submitted' | 'discarded'
  daily_log_id: string | null
}

export interface ReportEdition {
  id: string
  project_id: string
  template_code: string
  template_name: string
  template_version: string
  period_start: string
  period_end: string
  revision: number
  revision_of_id: string | null
  status: 'draft' | 'published' | 'superseded'
  data_cutoff: string
  narrative_engine: string | null
  content_sha256: string | null
  change_note: string | null
  created_at: string
  published_at: string | null
  metrics?: Record<string, any>
  sections?: { key: string; title: string; metric_keys: string[]; narrative: string; narrative_source: string; edited_by: string | null }[]
  source_refs?: Record<string, unknown>
  metric_defs?: Record<string, { label: string; rule: string; source: string }>
  period_rule?: string
}

export const siteloopApi = {
  workbench: (projectId: string, view?: ViewKey) => client.get('/siteloop/workbench', { params: { project_id: projectId, view } }) as Resp<Workbench>,
  setMyView: (view: ViewKey | null) => client.post('/siteloop/workbench/my-view', { workbench_role: view }) as Resp<{ workbench_role: string }>,
  progress: (projectId: string, asOf?: string) => client.get('/siteloop/progress', { params: { project_id: projectId, as_of: asOf } }) as Resp<ProgressAnalysis>,
  agents: (projectId: string) => client.get('/siteloop/agents', { params: { project_id: projectId } }) as Resp<{ agents: AgentInfo[]; llm_configured: boolean; engine_note: string }>,
  runAgent: (code: string, body: { project_id: string; image_id?: string; as_of?: string; log_ids?: string[] }) =>
    client.post(`/siteloop/agents/${code}/run`, body, { timeout: 180000 }) as Resp<any>,
  runs: (projectId: string, agentCode?: string) => client.get('/siteloop/agents/runs', { params: { project_id: projectId, agent_code: agentCode } }) as Resp<AgentRun[]>,
  suggestions: (params: { project_id: string; status?: string; agent_code?: string; kind?: string; audience?: string; subject_id?: string; limit?: number }) =>
    client.get('/siteloop/agents/suggestions', { params }) as Resp<Suggestion[]>,
  decide: (id: string, body: { decision: string; note?: string; correction?: Record<string, unknown> }) =>
    client.post(`/siteloop/agents/suggestions/${id}/decide`, body) as Resp<Suggestion>,
  confirmIssue: (id: string, body: Record<string, unknown>) => client.post(`/siteloop/agents/suggestions/${id}/confirm-issue`, body) as Resp<{ issue: any; suggestion: Suggestion }>,
  applyPrice: (id: string, body: { currency: string; unit_price?: string; price_basis?: string; note?: string }) =>
    client.post(`/siteloop/agents/suggestions/${id}/apply-price`, body) as Resp<any>,
  reportTemplates: () => client.get('/siteloop/reports/templates') as Resp<{ templates: Record<string, any>; metrics: Record<string, any> }>,
  reports: (projectId: string, templateCode?: string) => client.get('/siteloop/reports', { params: { project_id: projectId, template_code: templateCode } }) as Resp<ReportEdition[]>,
  report: (id: string) => client.get(`/siteloop/reports/${id}`) as Resp<ReportEdition>,
  generateReport: (body: { project_id: string; template_code: string; any_day: string }) => client.post('/siteloop/reports/generate', body, { timeout: 180000 }) as Resp<ReportEdition>,
  editNarrative: (id: string, body: { section_key: string; text: string }) => client.post(`/siteloop/reports/${id}/narrative`, body) as Resp<ReportEdition>,
  publishReport: (id: string) => client.post(`/siteloop/reports/${id}/publish`) as Resp<ReportEdition>,
  trace: (id: string, metric: string) => client.get(`/siteloop/reports/${id}/trace/${metric}`) as Resp<{ metric: string; definition: any; value: unknown; data_cutoff: string; items: any[]; note?: string }>,
  valueRecords: (projectId: string) => client.get('/siteloop/value-records', { params: { project_id: projectId } }) as Resp<any[]>,
  importValueRecords: (form: FormData) => client.post('/siteloop/value-records/import', form, { headers: { 'Content-Type': 'multipart/form-data' } }) as Resp<any>,
  captureDraft: (body: { project_id: string; client_draft_id: string; text: string; channel: string; image_ids: string[] }) =>
    client.post('/siteloop/capture/drafts', body) as Resp<CaptureDraft>,
  submitDraft: (id: string, body: Record<string, unknown>) => client.post(`/siteloop/capture/drafts/${id}/submit`, body) as Resp<any>,
}

export const SEVERITY_LABEL: Record<string, string> = { critical: '严重', high: '高', medium: '中', low: '低', info: '提示' }
export const SEVERITY_COLOR: Record<string, string> = { critical: '#8E1B1B', high: '#C0392B', medium: '#E0A100', low: '#5A6675', info: '#5A6675' }
export const RISK_LABEL: Record<string, string> = { high: '高风险', medium: '中风险', low: '正常', unknown: '数据不足', milestone: '里程碑' }
export const RISK_COLOR: Record<string, string> = { high: '#C0392B', medium: '#E0A100', low: '#2E7D5B', unknown: '#8A94A0', milestone: '#1565A0' }
export const STATUS_LABEL: Record<string, string> = { open: '待处置', accepted: '已采纳', rejected: '已驳回', corrected: '已修正采纳', resolved: '已解决', expired: '已过期' }
export const ENGINE_LABEL = (engine?: string | null) => {
  if (!engine) return '未知引擎'
  if (engine.startsWith('sim-annotation')) return '仿真标注（非模型识别）'
  if (engine.startsWith('vision:')) return `视觉模型 ${engine.slice(7)}`
  if (engine.includes('llm:')) return `规则计算 + 语言模型（${engine}）`
  if (engine.startsWith('rules')) return '规则/计算引擎（未用语言模型）'
  return engine
}

export const fmtNum = (v: number | null | undefined, digits = 0) =>
  v === null || v === undefined || Number.isNaN(v) ? '—' : v.toLocaleString('zh-CN', { maximumFractionDigits: digits, minimumFractionDigits: 0 })
export const fmtMoney = (v: number | null | undefined, currency = '') =>
  v === null || v === undefined ? '—' : `${currency ? currency + ' ' : ''}${v >= 1e6 ? (v / 1e6).toFixed(2) + 'M' : v >= 1e3 ? (v / 1e3).toFixed(1) + 'k' : v.toFixed(0)}`
