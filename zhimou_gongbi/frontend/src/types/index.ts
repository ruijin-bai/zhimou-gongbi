/**
 * TypeScript 类型定义 — 与后端 Pydantic schema 对齐
 */

// ===== 枚举 =====
export type UserRole = 'technician' | 'project_manager' | 'manager' | 'documenter' | 'admin'
export type WorkpointStatus = 'active' | 'completed' | 'suspended'
export type CaptureMethod = 'drone' | 'phone' | 'camera' | 'surveillance'
export type RecognitionStatus = 'pending' | 'recognized' | 'failed'
export type RecognitionSource = 'ai' | 'rule_engine'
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
  is_active: boolean
  workpoint_count?: number | null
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

// ===== 分部分项（多级树节点）=====
export type NodeType = 'single_item' | 'unit' | 'division' | 'subdivision' | 'inspection_batch'

export interface Workpoint {
  id: string
  project_id: string | null
  name: string
  location: string | null
  manager: string | null
  status: WorkpointStatus
  description: string | null
  // 树结构（方案 A：节点即分部分项）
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

/** 产值明细项（裁剪自分部分项节点；用于产值统计聚合页） */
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

/** 周计划任务：由项目经理维护，日报实际量按同一分部分项和计划周自动汇集。 */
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
 * @deprecated 施工部位类型已废弃——节点即分部分项（Workpoint）。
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

// ===== 分部分项共享常量（集中维护，见 ARCHITECTURE 第十一节）=====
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
  created_at: string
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
  confidence: number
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
  image_count: number
  ai_generated?: boolean
  created_at: string
  updated_at: string
  submitted_at: string | null
  submitted_by?: string | null
  approved_by?: string | null
  approved_at?: string | null
}

export interface DailyLogDetail extends DailyLog {
  images: BoundImage[]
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
export interface WeeklyReport {
  id: string
  project_id: string | null
  week_start: string
  week_end: string
  workpoint_id: string
  progress: string | null
  personnel_summary: string | null
  machinery_summary: string | null
  materials_summary: string | null
  issues_summary: string | null
  next_week_plan: string | null
  status: ReportStatus
  version: number
  created_at: string
  updated_at: string
}

export interface MonthlyReport {
  id: string
  project_id: string | null
  month: string
  workpoint_id: string
  progress: string | null
  personnel_summary: string | null
  machinery_summary: string | null
  materials_summary: string | null
  issues_summary: string | null
  next_month_plan: string | null
  status: ReportStatus
  version: number
  created_at: string
  updated_at: string
}

// ===== 看板 =====
export interface KpiData {
  today_submission_rate: number
  active_workpoints: number
  today_personnel: number
  pending_issues: number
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

/** 试点量化指标（编制耗时 + AI 草稿修改比） */
export interface PilotMetrics {
  days: number
  sample_size: number
  avg_edit_minutes: number | null
  ai_draft_count: number
  ai_modified_field_ratio: number | null
  ai_usable_rate: number | null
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
  total_output_value: number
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
  quantity_done?: number | null
  quantity_unit?: string | null
  field_values: Record<string, any>
}

export interface DataAssetOverview {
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
