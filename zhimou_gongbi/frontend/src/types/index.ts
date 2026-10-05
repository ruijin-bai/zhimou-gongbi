/**
 * TypeScript 类型定义 — 与后端 Pydantic schema 对齐
 */

// ===== 枚举 =====
import type { ReportValueSnapshot, ReportPhysicalSnapshot, ReportResourceObservations } from './reportValue'
export type UserRole = 'technician' | 'project_manager' | 'manager' | 'documenter' | 'viewer' | 'admin'
export type WorkpointStatus = 'active' | 'completed' | 'suspended'
export type CaptureMethod = 'drone' | 'phone' | 'camera' | 'surveillance'
export type RecognitionStatus = 'pending' | 'recognized' | 'failed'
export type RecognitionSource = 'ai' | 'unknown' | 'rule_engine' | 'demo'
/**
 * 来源种类（R13）：演示、合成、真实采集、历史未知全程可辨。
 * 默认 `legacy_unknown` —— 没有可判定证据就不是真实采集。
 */
export type SourceKind = 'real_capture' | 'demo' | 'synthetic' | 'legacy_unknown'
export type DailyLogStatus = 'draft' | 'pending_review' | 'submitted' | 'returned'
export type ReportStatus = 'draft' | 'submitted'
export type ProjectStatus = 'active' | 'completed' | 'paused'

// ===== 通用响应 =====
export interface ApiResponse<T = any> {
  code: number
  message: string
  data: T
}

export interface PaginatedResponse<T> {
  items: T[]
  total: number
  page: number
  page_size: number
}

// ===== 项目 =====
export interface Project {
  id: string
  name: string
  code: string
  country: string | null
  location: string | null
  manager: string | null
  status: ProjectStatus
  description: string | null
  start_date: string | null
  timezone?: string | null
  weekly_report_end_weekday?: number | null
  data_environment?: 'production' | 'demo' | 'legacy_unknown'
  is_active: boolean
  workpoint_count?: number | null
  daily_log_count?: number | null
  created_at: string
  updated_at: string
}

// ===== 用户 =====
export interface User {
  id: string
  username: string
  full_name: string
  role: UserRole
  is_active: boolean
  project_id?: string | null   // «deprecated»：保留兼容，取 project_ids[0] 或 null
  project_ids?: string[]       // 新增：多项目 ID 列表
  created_at: string
  updated_at: string
}

export interface UserBrief {
  id: string
  username: string
  full_name: string
  role: UserRole
  project_id?: string | null   // «deprecated»
  project_ids?: string[]       // 新增：多项目 ID 列表
}

// ===== 认证 =====
export interface LoginRequest {
  username: string
  password: string
}

export interface TokenResponse {
  access_token: string
  token_type: string
  user: UserBrief
}

// ===== 分项（多级树节点）=====
export type NodeType = 'single_item' | 'unit' | 'division' | 'subdivision' | 'inspection_batch'

export interface Workpoint {
  id: string
  project_id: string | null
  name: string
  location: string | null
  manager: string | null
  status: WorkpointStatus
  description: string | null
  // 树结构（方案 A：节点即分项）
  parent_id: string | null
  hierarchy_level: number
  node_type: NodeType
  code: string | null
  // 进度产值（WP0-05）
  start_date: string | null
  planned_end_date: string | null
  progress_percent: number | null
  quantity_value: number | null
  quantity_unit: string | null
  unit_price: number | null
  output_value: number | null
  created_at: string
  updated_at: string
}

/** 嵌套树节点（children 递归） */
export interface WorkpointNode extends Workpoint {
  children: WorkpointNode[]
}

/** 产值明细项（裁剪自分项节点；用于产值统计聚合页） */
export interface OutputValueItem {
  id: string
  name: string
  node_type: string
  hierarchy_level: number
  progress_percent?: number | null
  progress_source?: string | null
  contract_value?: number | null
  completed_value?: number | null
  quantity_done?: number | null
  quantity_unit?: string | null
  output_value?: number | null
}

/** 项目产值汇总（合同 + 已完成 + 完成度） */
export interface OutputValueSummary {
  total_output_value: number
  total_completed_value: number
  overall_progress: number | null
  workpoint_count: number
  total_workpoint_count?: number
  hidden_empty_count?: number
  items: OutputValueItem[]
}

// ===== 生产驾驶舱：计划兑现 / 工程量产值 / 影像证据 =====
export type ProductionTaskStatus = 'on_track' | 'behind' | 'not_started' | 'at_risk'

export interface ProductionEvidence {
  daily_log_id: string | null
  daily_log_date: string | null
  daily_log_status: DailyLogStatus | null
  image_count: number
  latest_image_id: string | null
  recognition_count: number
}

export interface ProductionTaskVariance {
  id: string
  workpoint_id: string
  workpoint_name: string
  wbs_code: string | null
  owner_name: string | null
  quantity_unit: string | null
  planned_quantity: number | null
  actual_quantity: number | null
  planned_value: number | null
  actual_value: number | null
  completion_rate: number | null
  variance_rate: number | null
  status: ProductionTaskStatus
  evidence: ProductionEvidence
}

export interface ProductionCockpitSummary {
  period_start: string
  period_end: string
  unit_label: string | null
  planned_quantity: number | null
  actual_quantity: number | null
  planned_value: number | null
  actual_value: number | null
  completion_rate: number | null
  variance_rate: number | null
  contract_value: number | null
  completed_value: number | null
  measureable_value: number | null
  pending_measurement_value: number | null
  total_task_count: number
  on_track_task_count: number
  behind_task_count: number
  evidence_coverage_rate: number | null
  variance_tasks: ProductionTaskVariance[]
}

/** 周计划任务：由项目经理维护，日报实际量按同一分项和计划周自动汇集。 */
export interface WeeklyPlanTask {
  id: string
  project_id: string
  workpoint_id: string
  workpoint_name?: string | null
  workpoint_code?: string | null
  week_start: string
  week_end?: string | null
  name: string
  description: string | null
  target_quantity: number
  quantity_unit: string
  unit_price: number | null
  target_output_value: number | null
  owner_name: string | null
  created_by: string | null
  created_at: string
  updated_at: string
}

/**
 * @deprecated 施工部位类型已废弃——节点即分项（Workpoint）。
 * 保留类型定义仅为向后兼容，新代码请勿使用。
 */
export interface ConstructionPart {
  id: string
  workpoint_id: string
  name: string
  parent_id: string | null
  level: number
  created_at: string
  children?: ConstructionPart[]
}

// ===== 分项共享常量（集中维护，见 ARCHITECTURE 第十一节）=====
export const NODE_TYPE_LABELS: Record<NodeType, string> = {
  single_item: '单项工程',
  unit: '单位工程',
  division: '分部工程',
  subdivision: '分项工程',
  inspection_batch: '检验批',
}

export const STATUS_LABELS: Record<WorkpointStatus, string> = {
  active: '在建',
  completed: '完工',
  suspended: '暂停',
}

/** 工程量单位预设（Q3）+ 允许自定义 */
export const QUANTITY_UNITS: string[] = ['m³', 't', '㎡', '个', 'm', 'kg', '延米']

// ===== 影像 =====
export interface SiteImage {
  id: string
  project_id: string | null
  workpoint_id: string
  part_id: string | null
  file_path: string
  thumbnail_path: string | null
  original_filename: string | null
  file_size: string | null
  file_type: string | null
  capture_time: string | null
  capture_method: CaptureMethod
  recognition_status: RecognitionStatus
  uploaded_by: string
  uploader_name?: string
  exif_data: Record<string, any> | null
  remark: string | null
  /** 来源种类（R13）：后端返回 label 与 counts_as_real，前端不自行解释 */
  source_kind?: SourceKind
  source_kind_label?: string
  counts_as_real?: boolean
  created_at: string
  workpoint_name?: string | null
}

export interface ImageDetail extends SiteImage {
  recognition_result?: RecognitionResult | null
}

/** 去重上传人（用于筛选下拉 / 点击筛选） */
export interface UploaderBrief {
  id: string
  name: string
}

// ===== 识别结果 =====
export interface RecognitionResult {
  id: string
  image_id: string
  construction_part: string | null
  process: string | null
  personnel: string | null
  machinery: string | null
  materials: string | null
  completion_status: string | null
  issues: string | null
  /** 识别置信度。模型未返回时为 null——后端不编造数字，前端显示「未评估」 */
  confidence: number | null
  /** 模型的判断依据（依据画面哪些可见特征）。为 null 表示模型未给出——如实提示，不编造 */
  rationale?: string | null
  source: RecognitionSource
  ai_provider: string | null
  original_elements: Record<string, any> | null
  created_at: string
  updated_at: string
}

export interface AIStatus {
  provider: string
  mode: string
  available: boolean
  api_key_configured: boolean
}

/** 单次 AI 识别的可追溯任务记录。 */
export interface RecognitionJob {
  id: string
  project_id: string
  image_id: string
  recognition_result_id: string | null
  status: 'queued' | 'running' | 'succeeded' | 'failed'
  retry_of_job_id?: string | null
  attempt?: number
  input_bytes?: number | null
  cost_cents?: number | null
  cost_status?: 'reported' | 'unreported'
  provider: string | null
  model_name: string | null
  prompt_version: string | null
  latency_ms: number | null
  failure_code: string | null
  failure_reason: string | null
  human_feedback: Record<string, any> | null
  created_at: string | null
  completed_at: string | null
}

// ===== 日报 =====
export interface DailyLog {
  id: string
  project_id: string | null
  date: string
  workpoint_id: string
  /** 所属分项名（列表接口批量补齐；草稿阶段 construction_part/process 尚空时用它识别是哪条） */
  workpoint_name?: string | null
  /** 事实归属的施工任务；旧记录可为空，不自动推断。 */
  work_task_id?: string | null
  /** 草稿固定的识别观察与字段来源，重识别不替换旧引用。 */
  ai_observation_refs?: Array<{ observation_id: string; [key: string]: unknown }>
  /** 服务端记录的人工确认事实，AI建议与已确认值分开。 */
  confirmed_facts?: Record<string, unknown>
  weather: string | null
  crew?: string | null
  construction_part: string | null
  process: string | null
  personnel: string | null
  machinery: string | null
  materials: string | null
  completion: string | null
  issues: string | null
  next_day_plan: string | null
  // 结构化数据字段（产值汇集与周月报汇总用）
  personnel_count: number | null
  machinery_count: number | null
  quantity_done: number | null
  quantity_unit: string | null
  completion_percent: number | null
  daily_output_value: number | null
  template_id?: string | null
  template_version?: number | null
  template_snapshot?: { name?: string; fields?: TemplateSection[] } | null
  field_values?: Record<string, any>
  status: DailyLogStatus
  created_by: string
  version: number
  /** 内容修订号（R06：更正要留痕） */
  revision_number?: number
  /** 来源种类（R13）；后端返回 label 与 counts_as_real，前端不自行解释 */
  source_kind?: SourceKind
  source_kind_label?: string
  counts_as_real?: boolean
  image_count: number
  ai_generated?: boolean
  /** 进入数据资产前还缺什么（复核卡点；由后端按门禁同一份口径返回） */
  missing?: string[]
  /** 证据是否已闭环（missing 为空） */
  ready?: boolean
  created_at: string
  updated_at: string
  submitted_at: string | null
  submitted_by?: string | null
  approved_by?: string | null
  approved_at?: string | null
  /** 最近一次退回信息（详情/列表接口返回；技术员不用翻审核日志） */
  last_return?: { reason: string; operator_name?: string | null; returned_at?: string | null } | null
  /** 审批人姓名（已批准正式视图） */
  approved_by_name?: string | null
  /** 产值进入统计的时间（批准时置位） */
  output_value_published_at?: string | null
  /** 正式留底签名（已批准日报才有） */
  archive_signature?: { revision: number; signed_at?: string | null } | null
}

export interface DailyLogDetail extends DailyLog {
  images: BoundImage[]
  /**
   * AI 草稿原始快照（仅详情接口返回，列表不返回以控制体积）。
   * 填报工作台用它做「AI 原稿 vs 当前稿」对照；口径与看板「AI 字段修改率」同源。
   */
  ai_draft_snapshot?: Record<string, string | null> | null
}

export interface BoundImage {
  id: string
  file_path: string
  thumbnail_path: string | null
  original_filename: string | null
  recognition_status: RecognitionStatus
  capture_time: string | null
}

// ===== 报表 =====
export interface ReportIssueItem {
  title: string
  category?: string | null
  risk_level?: string | null
  responsibility?: string | null
  status?: string | null
  status_label?: string | null
  created_date?: string | null
  age_days?: number | null
  deadline?: string | null
  overdue_days?: number
  ageing?: boolean
}

export interface IssueStats {
  new_count: number
  closed_count: number
  open_count: number
  overdue_count: number
  ageing_count: number
  items: ReportIssueItem[]
}

export interface NarrativeMeasurement {
  measurement_id: string
  role: 'task_target_quantity' | 'approved_net_quantity' | 'priced_amount' | 'entries_without_price' | 'internal_value' | 'internal_value_known_subtotal'
    | 'physical_actual_percent' | 'physical_planned_percent' | 'physical_comparison_actual_percent' | 'physical_gap_pp' | 'physical_coverage_percent' | 'physical_known_subscope_percent'
  period: 'configured' | 'period' | 'cumulative' | 'annual' | 'previous_period' | 'physical'
  project_id: string
  workpoint_id: string | null
  work_task_id: string | null
  object_name: string | null
  metric_code: string | null
  value: string
  unit: string | null
  currency: string | null
  source_kind: string | null
  start_date: string | null
  as_of: string | null
  fact_cutoff: string | null
  entries_without_price: number | null
  fact_ids: string[]
  basis_id?: string
  basis_version?: number
  scope_name?: string
  comparison_as_of?: string
}

export interface AINarrative {
  summary: string
  risks: string[]
  next_plan: string
  model?: string | null
  provider?: string | null
  generated_at?: string | null
  period_label?: string | null
  daily_log_count?: number
  run_id?: string
  ai_trace?: { run_id: string; input_sha256: string; prompt_version: string; schema_version: string; usage: Record<string, number> | null; attempts: number }
  claims?: Array<{
    id: string
    section: 'summary' | 'risks' | 'next_plan'
    kind: 'fact' | 'proposal'
    text: string
    explanation?: string
    measurements?: NarrativeMeasurement[]
    references: Array<{ fact_id: string; source_kind: string; source_id: string; field: string; value: unknown; source_sha256: string }>
  }>
  grounding?: {
    schema_version: number
    context_sha256: string
    ledger_sha256: string
    report_id: string
    revision_number: number
    as_of: string
    fact_cutoff: string
    reference_validation: 'passed' | 'failed' | 'unverifiable'
    quantitative_validation?: 'passed' | 'failed' | 'unverifiable'
    claim_rendering?: string
    status: 'current' | 'stale' | 'unverifiable'
    can_apply: boolean
    stale_reasons: string[]
    source_verdict: 'intact' | 'changed' | 'unverifiable'
    limits: string[]
  }
}

export interface EvidenceBrief {
  image_id: string
  date: string | null
  filename: string | null
}

export interface EvidenceItem {
  workpoint_id: string | null
  workpoint_name: string
  count: number
  first: EvidenceBrief
  last: EvidenceBrief
}

export interface ReportEvidence {
  total_images: number
  workpoint_count: number
  items: EvidenceItem[]
  truncated?: boolean
}

export interface WorkpointBreakdownItem {
  workpoint_id: string
  name: string
  log_days: number
  log_count: number
  person_days: number
  machinery_shifts: number
  quantity: number | null
  unit: string | null
  output_value: number
  completion_percent: number | null
  plan_target_quantity: number | null
  plan_rate: number | null
  variance_quantity: number | null
  owner_name: string | null
  /** on_track 达标 / at_risk 预警 / behind 滞后 / no_data 无实际 / no_plan 无计划 */
  status: string
}

export interface WorkpointBreakdown {
  active_workpoints: number
  total_daily_logs: number
  items: WorkpointBreakdownItem[]
}

export interface PlanComparisonItem {
  workpoint_name: string
  task_name: string
  unit: string | null
  planned_quantity: number
  actual_quantity: number | null
  completion_rate: number | null
  variance_quantity: number | null
  planned_value: number | null
  actual_value: number
  owner_name: string | null
  status: string
}

/** 报告版本中的冻结净账本，不从当前日报或现价重算。 */
export interface ReportLedgerQuantity {
  work_task_id: string
  work_task_name?: string | null
  metric_code: string
  unit: string | null
  source_kind: string
  net_quantity: number | string | null
  entry_count?: number
}

export interface ReportLedgerAmount {
  currency: string | null
  source_kind: string
  amount: number | string | null
}

export interface ReportLedgerStatistics {
  actuals: ReportLedgerQuantity[]
  amounts: ReportLedgerAmount[]
  entry_count: number
  entries_without_price: number
  total_amount?: number | string | null
  currency?: string | null
  approved_logs_without_ledger?: Array<{ id: string; source_kind: string; reason: string }>
  entry_ids?: string[]
}

export interface ReportFieldNote {
  text: string; source_kind?: string; record_id?: string; capture_revision_id?: string; capture_version?: number
  item_id?: string; occurrence_date?: string; run_id?: string; clue_index?: number; image_id?: string
  image_sha256?: string; received_date?: string; limitations?: string; suggested_check?: string
  decision_id?: string | null; issue_id?: string | null; reason?: string | null; disposition?: { reason?: string } | null
}
export interface ReportFieldNotes {
  version: string; basis: string; data_gaps: string[]
  counts?: Record<string, number>
  activity_notes?: ReportFieldNote[]; pending_text_clues?: ReportFieldNote[]; registered_text_clues?: ReportFieldNote[]
  not_registered_text_clues?: ReportFieldNote[]; pending_image_clues?: ReportFieldNote[]
  registered_image_clues?: ReportFieldNote[]; not_registered_image_clues?: ReportFieldNote[]
}

export interface ReportLedgerSnapshot {
  field_notes?: ReportFieldNotes
  generated_text?: Record<string, string | null>
  preserved_manual_fields?: string[]
  value_changes?: Array<{ metric: 'period' | 'annual' | 'cumulative'; previous: import('./reportValue').ReportValueAmount[]; current: import('./reportValue').ReportValueAmount[] }>
  value_report?: ReportValueSnapshot
  physical_progress?: ReportPhysicalSnapshot
  resource_observations?: ReportResourceObservations
  metric_version: string
  basis: string
  scope: { project_id: string; workpoint_id: string | null; start_date: string; as_of: string; fact_cutoff: string }
  period: ReportLedgerStatistics
  cumulative: ReportLedgerStatistics
  previous_period: ReportLedgerStatistics
  records: Array<{ source_kind: string; source_id: string; data: Record<string, unknown>; content_sha256: string }>
  task_configuration?: Record<string, Record<string, unknown>>
  resource_basis?: string
  content_sha256?: string
  missing_sources?: Array<{ source_kind: string; source_id: string }>
  limits?: string[]
  correction?: { original_entry_id: string; correction_entry_ids: string[]; reason: string; actor_id: string }
  p6?: {
    import?: { id: string; file_name?: string; sha256?: string } | null
    notes?: string[]
    items?: Array<{
      p6_task_id: string; task_code?: string; task_name?: string; quantity_unit?: string | null
      planned_quantity?: number | string | null; actual_quantity?: number | string | null
      planned_percent?: number | null; actual_percent?: number | null; status?: string; note?: string
      actual_groups?: Array<Omit<ReportLedgerQuantity, 'work_task_id'>>
      amounts?: ReportLedgerAmount[]
      mappings?: Array<{ work_task_id: string; allocation_ratio: number; unit?: string | null; target_quantity?: number | string | null }>
    }>
  }
}

export interface WeeklyReport {
  value_report?: ReportValueSnapshot | null
  physical_progress?: ReportPhysicalSnapshot | null
  resource_observations?: ReportResourceObservations | null
  resource_policy?: string
  period_basis?: 'iso_week' | 'legacy_period' | 'business_week'
  canonical_week_start?: string
  ledger_snapshot?: ReportLedgerSnapshot | null
  as_of?: string | null
  fact_cutoff?: string | null
  metric_version?: string | null
  source_state?: string | null
  source_cutoff_at?: string | null
  revision_number?: number
  revision_of_id?: string | null
  revision_reason?: string | null
  id: string
  project_id: string | null
  week_start: string
  week_end: string
  workpoint_id: string
  progress: string | null
  personnel_summary: string | null
  machinery_summary: string | null
  materials_summary: string | null
  /** 材料栏实际语义：material 材料名 / quantity 工程量填报 / mixed 混合 */
  materials_kind?: string | null
  // 数据完整性（缺报预警）
  expected_days?: number | null
  reported_days?: number | null
  missing_dates?: string[] | null
  issue_stats?: IssueStats | null
  workpoint_breakdown?: WorkpointBreakdown | null
  evidence?: ReportEvidence | null
  ai_narrative?: AINarrative | null
  issues_summary: string | null
  next_week_plan: string | null
  plan_status?: string | null
  target_quantity?: number | null
  target_output_value?: number | null
  plan_quantity_rate?: number | null
  plan_output_rate?: number | null
  plan_comparison?: PlanComparisonItem[]
  // 结构化汇总（报表业务价值重构）
  total_person_days?: number | null
  total_machinery_days?: number | null
  total_quantity?: number | null
  quantity_unit?: string | null
  total_output_value?: number | null
  completion_percent?: number | null
  completion_percent_start?: number | null
  progress_delta?: number | null
  cumulative_quantity?: number | null
  cumulative_output_value?: number | null
  contract_quantity?: number | null
  contract_value?: number | null
  status: ReportStatus
  version: number
  created_at: string
  updated_at: string
}

export interface MonthlyReport {
  value_report?: ReportValueSnapshot | null
  physical_progress?: ReportPhysicalSnapshot | null
  resource_observations?: ReportResourceObservations | null
  resource_policy?: string
  ledger_snapshot?: ReportLedgerSnapshot | null
  as_of?: string | null
  fact_cutoff?: string | null
  metric_version?: string | null
  source_state?: string | null
  source_cutoff_at?: string | null
  revision_number?: number
  revision_of_id?: string | null
  revision_reason?: string | null
  id: string
  project_id: string | null
  month: string
  workpoint_id: string
  progress: string | null
  personnel_summary: string | null
  machinery_summary: string | null
  materials_summary: string | null
  /** 材料栏实际语义：material 材料名 / quantity 工程量填报 / mixed 混合 */
  materials_kind?: string | null
  // 数据完整性（缺报预警）
  expected_days?: number | null
  reported_days?: number | null
  missing_dates?: string[] | null
  issue_stats?: IssueStats | null
  workpoint_breakdown?: WorkpointBreakdown | null
  evidence?: ReportEvidence | null
  ai_narrative?: AINarrative | null
  issues_summary: string | null
  next_month_plan: string | null
  plan_status?: string | null
  target_quantity?: number | null
  target_output_value?: number | null
  plan_quantity_rate?: number | null
  plan_output_rate?: number | null
  plan_comparison?: PlanComparisonItem[]
  // 结构化汇总（报表业务价值重构）
  total_person_days?: number | null
  total_machinery_days?: number | null
  total_quantity?: number | null
  quantity_unit?: string | null
  total_output_value?: number | null
  completion_percent?: number | null
  completion_percent_start?: number | null
  progress_delta?: number | null
  cumulative_quantity?: number | null
  cumulative_output_value?: number | null
  contract_quantity?: number | null
  contract_value?: number | null
  status: ReportStatus
  version: number
  created_at: string
  updated_at: string
}

// ===== 看板 =====
export interface KpiData {
  today_submission_rate: number
  /** 今日日报条数：提交率 0 时用于区分「今天还没人报」与「报了都没提交」 */
  today_log_count?: number
  active_workpoints: number
  total_workpoints?: number
  today_personnel: number
  pending_issues: number
  /** 待复核日报数（全量积压口径，不限日期） */
  pending_review_count: number
  total_images: number
  total_daily_logs: number
}

export interface HeatmapItem {
  workpoint_name: string
  date: string
  status: string
}

export interface SubmissionHeatmapData {
  items: HeatmapItem[]
  workpoints: string[]
  dates: string[]
}

export interface TrendItem {
  date: string
  progress: number
  workpoint_name: string
}

export interface InputSummaryItem {
  workpoint_name: string
  personnel: number
  machinery: number
}

export interface IssueItem {
  category: string
  count: number
}

/** 日报使用参考；保留旧字段兼容，但不能用墙钟或文本差异声称成效。 */
export interface PilotMetrics {
  days: number
  sample_size: number
  avg_edit_minutes: number | null
  ai_draft_count: number
  ai_modified_field_ratio: number | null
  ai_usable_rate: number | null
  reference_only?: boolean
  basis?: 'daily_log_lifecycle_reference'
  wall_clock_basis?: 'created_at_to_latest_submitted_at'
  date_from?: string
  date_to?: string
  project_id?: string | null
  active_edit_minutes?: number | null
  paired_savings_percent?: number | null
  can_claim_real_effectiveness?: boolean
  source_groups?: Array<{
    source_kind: string
    source_label: string
    sample_size: number
    wall_clock_avg_minutes: number | null
    wall_clock_sample_count: number
    missing_timestamp_count: number
    invalid_timestamp_count: number
    ai_draft_count: number
    ai_comparable_draft_count: number
    ai_without_comparable_snapshot_count: number
    text_compared_field_count: number
    text_modified_field_count: number
    text_edit_ratio: number | null
  }>
  note?: string
}

// ===== 日报模板 =====
export interface TemplateSection {
  key: string
  label: string
  enabled?: boolean
  field_type?: 'text' | 'textarea' | 'number' | 'date' | 'select' | 'multiselect' | 'boolean'
  required?: boolean
  unit?: string | null
  options?: string[]
  aggregation?: 'none' | 'sum' | 'avg' | 'latest' | 'count'
  analysis_enabled?: boolean
  ai_assist?: boolean
}

export interface DailyLogTemplate {
  id: string | null
  name: string
  project_id: string | null
  sections: TemplateSection[]
  is_active: boolean
  version?: number
  created_at?: string | null
  updated_at?: string | null
}

// ===== 跨项目对比 =====
export interface ProjectCompareItem {
  project_id: string
  name: string
  code: string
  total_daily_logs: number
  submitted_daily_logs: number
  submission_rate: number
  total_output_value: number | null
  currency?: string | null
  amounts?: Array<{ currency: string; source_kind: string; amount: number }>
  active_workpoints: number
  total_images: number
}

// ===== 数据资产 / 分析 =====
export interface DataAssetMetric {
  key: string
  label: string
  aggregation: string
  unit: string
  value: number | string | null
  sample_count: number
}

export interface DataAssetRecord {
  id: string
  date: string
  workpoint_id: string
  workpoint_name: string
  crew?: string | null
  daily_output_value?: number | null
  currency?: string | null
  source_kind?: string
  quantity_done?: number | null
  quantity_unit?: string | null
  field_values: Record<string, any>
}

export interface DataAssetOverview {
  basis?: string
  ledger?: { amounts: Array<{ currency: string; source_kind: string; amount: number }>; approved_logs_without_ledger: Array<{ id: string; source_kind: string; reason: string }>; entries_without_price: number }
  summary: { approved_log_count: number; workpoint_count: number }
  quality?: {
    evidence_ready_count: number
    evidence_coverage_rate: number | null
    structured_ready_count: number
    structured_coverage_rate: number | null
  }
  metrics: DataAssetMetric[]
  fields: Array<{ key: string; label: string; field_type?: string; unit?: string | null }>
  records: DataAssetRecord[]
}
