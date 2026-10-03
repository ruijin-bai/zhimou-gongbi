/**
 * P6 计划对齐 API — 导入 XER、作业对齐、计划 vs 实际偏差
 *
 * 严格遵循后端契约（字段名一字不改）。所有请求走现有 axios 封装（自动带 token），
 * 不裸 fetch。接口未就绪时（404/500）页面负责优雅降级，这里只负责拼请求与解包。
 */
import client from './client'

/* ============================== 类型 ============================== */

export type P6AlignMethod = 'code_exact' | 'name_match' | 'manual' | 'none'
export type P6AlignConfidence = 'high' | 'medium' | 'low' | null
export type P6VarianceStatus = 'ahead' | 'on_track' | 'lagging' | 'no_data'

/** 历史导入列表项 / 导入响应共有字段 */
export interface P6ImportItem {
  id: string
  file_name: string
  xer_project_name: string
  task_count: number
  aligned_count: number
  imported_at: string
  imported_by_name?: string
  project_id?: string
}

/** GET /p6/imports/{id} 单条详情，补充聚合计数 */
export interface P6ImportDetail extends P6ImportItem {
  task_total: number
  aligned_total: number
  excluded_total: number
  network_metadata?: P6NetworkResponse['metadata']
}

/** POST /p6/imports 201 响应（重复导入会带 replaced_import_id） */
export interface P6ImportCreateResponse extends P6ImportItem {
  project_id: string
  sha256: string
  replaced_import_id: string | null
}

/** GET /p6/tasks item */
export interface P6Task {
  id: string
  task_id: string
  task_code: string
  task_name: string
  wbs_path: string
  planned_start: string | null
  planned_end: string | null
  planned_duration_days: number | null
  planned_quantity: number | null
  quantity_unit: string | null
  phys_complete_pct: number | null
  workpoint_id: string | null
  workpoint_name: string | null
  align_method: P6AlignMethod
  align_confidence: P6AlignConfidence
  excluded: boolean
  planned_duration_hours?: number | string | null
  source_status?: 'captured' | 'legacy_unknown'
}

export interface P6TaskListResponse {
  items: P6Task[]
}

/** POST /p6/alignments body item */
export interface P6AlignItem {
  task_id: string
  workpoint_id: string | null
  excluded: boolean
}

export interface P6AlignResponse {
  updated: number
  failed: Array<{ task_id: string; reason: string }>
}

/** GET /p6/variance 偏差 */
export interface P6VarianceItem {
  is_critical?: boolean | null
  total_float_hours?: number | string | null
  critical_basis?: string
  task_id: string
  task_code: string
  task_name: string
  wbs_path: string
  workpoint_id: string | null
  workpoint_name: string | null
  quantity_unit: string | null
  planned_quantity: number | null
  actual_quantity: number | null
  quantity_gap: number | null
  planned_percent: number | null
  actual_percent: number | null
  percent_gap: number | null
  planned_finish: string | null
  forecast_finish: string | null
  schedule_gap_days: number | null
  planned_value: number | null
  actual_value: number | null
  value_gap: number | null
  status: P6VarianceStatus
  note: string | null
  p6_task_id?: string
  import_id?: string
  actual_basis?: string
  planned_percent_basis?: string
  planned_quantity_reference?: number | null
  percent_gap_reference?: number | null
  currency?: string | null
  source_kinds?: string[]
  amounts?: P6AmountGroup[]
  planned_amounts?: Array<{ currency: string; amount: number | string }>
  actual_groups?: Array<{ unit: string | null; metric_code: string; source_kind: string; net_quantity: number | string }>
  mappings?: Array<{ id: string; version: number; work_task_id: string; workpoint_id: string; allocation_ratio: number; confirmed_at: string; target_quantity: number | null; unit: string | null }>
  daily_log_ids?: string[]
}

export interface P6AmountGroup { currency: string; source_kind: string; amount: number | string }

export interface P6VarianceSummary {
  task_total: number
  aligned_total: number
  excluded_total: number
  lagging_count: number
  on_track_count: number
  ahead_count: number
  no_data_count: number
  planned_quantity_total: number | null
  actual_quantity_total: number | null
  planned_value_total: number | null
  actual_value_total: number | null
  currency?: string | null
  source_kinds?: string[]
  amounts?: P6AmountGroup[]
}

export interface P6VarianceResponse {
  project_id: string
  as_of: string
  import: {
    id: string
    file_name: string
    xer_project_name: string
    imported_at: string
  }
  summary: P6VarianceSummary
  items: P6VarianceItem[]
  notes: string[]
  basis?: string
  fact_cutoff?: string | null
  approved_logs_without_ledger?: Array<{ id: string; source_kind: string; reason: string }>
}

export interface P6RawRow {
  line_number: number
  table_row_number: number
  raw_line: string
  field_names: string[]
  raw_values: string[]
  fields: Record<string, string>
}
export interface P6NetworkTask {
  id: string
  task_id: string
  task_code: string | null
  task_name: string | null
  calendar_id: string | null
  planned_duration_hours: string | null
  source_snapshot: { sha256: string; source: string; captured_at: string; row: P6RawRow } | null
  criticality: { basis: string; is_critical: boolean | null; total_float_hours: string | null; free_float_hours: string | null; remaining_duration_hours: string | null; source_verification: string; potential_conflict: boolean; note: string }
}
export interface P6NetworkRelation {
  id: string
  source_row_number: number
  predecessor_task_id: string | null
  successor_task_id: string | null
  predecessor_source_id: string | null
  successor_source_id: string | null
  relation_type: 'FS' | 'SS' | 'FF' | 'SF' | null
  relation_type_raw: string | null
  lag_hours: string | null
  lag_raw: string | null
  parse_status: string
  reasons: string[]
  raw_fields: P6RawRow
  captured_at: string
}
export interface P6NetworkCalendar {
  id: string
  source_calendar_id: string | null
  name: string | null
  day_hours: string | null
  week_hours: string | null
  month_hours: string | null
  year_hours: string | null
  calendar_data_raw: string | null
  parse_status: string
  reasons: string[]
  raw_fields: { rows: P6RawRow[] }
  captured_at: string
}
export interface P6NetworkResponse {
  project_id: string
  import_id: string
  sha256: string | null
  source_status: string
  metadata: { source: string; captured_at: string; network_status: string; calendar_status: string; relation_rows: number; calendar_rows: number; task_issues?: Array<{reason: string; source_id?: string}>; wbs_issues?: Array<{reason: string}> } | null
  selected_task: P6NetworkTask | null
  tasks: P6NetworkTask[]
  tasks_truncated: boolean
  task_total: number
  relations: P6NetworkRelation[]
  relation_total: number
  relations_truncated: boolean
  calendars: P6NetworkCalendar[]
  downstream: { basis: string; items: P6NetworkTask[]; limit: number; truncated: boolean; has_cycle: boolean; impact_days: null; critical_path: null }
  notes: string[]
}

export type P6AlignFilter = 'all' | 'yes' | 'no'

/* ============================== API ============================== */

export const p6Api = {
  /** 历史导入列表 */
  listImports: (projectId?: string) =>
    client.get('/p6/imports', { params: { project_id: projectId } }) as Promise<{ code: number; data: P6ImportItem[] }>,

  /** 单条导入详情 */
  getImport: (id: string, projectId: string) =>
    client.get(`/p6/imports/${id}`, { params: { project_id: projectId } }) as Promise<{ code: number; data: P6ImportDetail }>,

  /** 固定批次的原始关系/日历出处；p6TaskId为内部UUID。 */
  getNetwork: (importId: string, projectId: string, p6TaskId?: string) =>
    client.get(`/p6/imports/${importId}/network`, { params: { project_id: projectId, p6_task_id: p6TaskId } }) as Promise<{ code: number; data: P6NetworkResponse }>,

  /** 删除导入（204，无响应体） */
  deleteImport: (id: string) =>
    client.delete(`/p6/imports/${id}`) as Promise<{ code: number }>,

  /**
   * 导入 XER：multipart/form-data，file + project_id。
   * 复用影像上传的写法（显式 multipart 头），确保 token 仍由拦截器注入。
   */
  createImport: (file: File, projectId?: string) => {
    const formData = new FormData()
    formData.append('file', file)
    if (projectId) formData.append('project_id', projectId)
    return client.post('/p6/imports', formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
    }) as Promise<{ code: number; data: P6ImportCreateResponse }>
  },

  /** 作业列表（支持对齐筛选与名称搜索） */
  listTasks: async (params: { project_id?: string; import_id?: string; aligned?: P6AlignFilter; q?: string }) => {
    // The live backend puts an array in ApiResponse.data. Older callers/mocks
    // use { items }; normalize once here without dropping source task fields.
    const response = await client.get('/p6/tasks', { params }) as unknown as { code: number; data: P6Task[] | P6TaskListResponse }
    const data = response?.data
    const items = Array.isArray(data) ? data : data?.items
    if (response?.code !== 200 || !Array.isArray(items) || items.some(item => !item || typeof item !== 'object' ||
      typeof item.id !== 'string' || !item.id.trim() || typeof item.task_id !== 'string' || !item.task_id.trim())) {
      throw new Error('P6 作业列表响应格式无效，请重新读取。')
    }
    return { ...response, data: Array.isArray(data) ? { items } : data } as { code: number; data: P6TaskListResponse }
  },

  /** 批量保存对齐（含排除开关） */
  saveAlignments: (items: P6AlignItem[]) =>
    client.post('/p6/alignments', { items }) as Promise<{ code: number; data: P6AlignResponse }>,

  /** 计划 vs 实际偏差（as_of 不传后端默认今天） */
  getVariance: (params: { project_id?: string; import_id?: string; as_of?: string; fact_cutoff?: string }) =>
    client.get('/p6/variance', { params }) as Promise<{ code: number; data: P6VarianceResponse }>,
}
