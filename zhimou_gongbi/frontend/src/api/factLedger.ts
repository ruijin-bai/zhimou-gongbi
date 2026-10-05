/** 实绩账本 / 任务中心 API —— /api/v1/ledger */
import client from './client'

export interface TaskPlanMapping {
  mapping_id: string
  p6_task_id: string
  import_id: string
  task_code: string
  task_name: string
  allocation_ratio: number
  version_number?: number
  source_sha256?: string | null
  file_name?: string
  confirmed_at?: string
}

export interface ConstructionTask {
  id: string
  project_id: string
  workpoint_id: string
  process_code: string
  process_name: string | null
  metric_code: string
  unit: string | null
  target_quantity: number | null
  unit_price: number | null
  currency: string | null
  price_basis: string | null
  status: string
  plans: TaskPlanMapping[]
}

export interface PriceComponent {
  boq_code: string
  source_ref: string
  source_version: string
  unit: string
  share: string | null
  rate: string | null
  currency: string | null
  source_mapping_id?: string | null
  conversion_factor?: string | null
}
export interface PriceVersionInput {
  request_id: string
  effective_from: string
  effective_to: string | null
  supersedes_id?: string | null
  note: string
  components: PriceComponent[]
}
export interface PriceVersion {
  id: string
  work_task_id: string
  version_number: number
  effective_from: string
  effective_to: string | null
  supersedes_id: string | null
  superseded_at: string | null
  effective_unit_price: string | null
  currency: string | null
  gaps: string[]
  note: string
  confirmed_by: string
  confirmed_at: string
  basis: { task_unit: string; components: PriceComponent[]; raw_unit_price: string | null; share_total: string }
}

export interface ConstructionTaskCreate {
  project_id: string
  workpoint_id: string
  process_code: string
  process_name?: string
  unit?: string
  target_quantity?: number
  unit_price?: number
  currency?: string
  price_basis?: string
}

export interface ConstructionTaskUpdate {
  process_name?: string | null
  unit?: string | null
  target_quantity?: number | null
  unit_price?: number | null
  currency?: string | null
  price_basis?: string | null
  status?: 'open' | 'closed'
  reason: string
}

export interface TaskActualGroup {
  source_kind?: string
  metric_code: string
  unit: string
  net_quantity: number
  entry_count: number
}

export interface TaskTodo {
  id?: string
  issue_id?: string | null
  association_basis?: string
  title: string
  severity: string
  status: string
  evidence_sufficient: boolean
}

export interface TaskCenterItem {
  work_task_id: string
  project_id: string
  workpoint_id: string | null
  process_code: string
  process_name: string | null
  metric_code: string
  unit: string | null
  status: string | null
  source_kind: string | null
  /** 计划依据：目标量；为 null 表示没有目标（不补零） */
  target_quantity: number | null
  plans?: TaskPlanMapping[]
  pricing?: { unit_price: number | null; currency: string | null; basis: string | null }
  /** 确认实绩：按计量项与单位分行（跨单位不相加） */
  actuals: TaskActualGroup[]
  actual_total: number | null
  evidence: { daily_log_count: number; image_count: number; has_evidence: boolean }
  todos: TaskTodo[]
  report_hint: string
  /** 数据缺口：明确列出，不补零 */
  data_gaps: string[]
}

export interface TaskCenterResult {
  project_id: string
  as_of: string | null
  fact_cutoff: string | null
  items: TaskCenterItem[]
  summary: {
    task_count: number
    with_actual: number
    without_actual: number
    without_evidence: number
    with_todos: number
  }
  notes: string[]
}

export interface TaskFactEntry {
  id: string
  work_task_id: string
  metric_code: string
  unit: string
  quantity: number | string
  occurrence_date: string
  released_at: string
  source_log_id: string | null
  source_revision: number | null
  source_kind: string
  evidence_image_ids: string[]
  kind: string
  corrects_entry_id: string | null
  unit_price?: string | number | null
  currency?: string | null
  amount_snapshot?: string | number | null
  pricing_basis?: { source?: string; policy_version?: string; version_number?: number; version_id?: string; confirmed_by?: string; confirmed_at?: string; gaps?: string[]; components?: PriceComponent[] } | null
}
export interface TaskFactEntries {
  project_id: string
  work_task_id: string
  as_of: string | null
  fact_cutoff: string | null
  items: TaskFactEntry[]
  has_more: boolean
  offset: number
}

export const factLedgerApi = {
  priceVersions: (taskId: string) =>
    client.get(`/ledger/tasks/${encodeURIComponent(taskId)}/price-versions`) as Promise<{ code: number; data: { items: PriceVersion[] } }>,
  createPriceVersion: (taskId: string, data: PriceVersionInput) =>
    client.post(`/ledger/tasks/${encodeURIComponent(taskId)}/price-versions`, data) as Promise<{ code: number; data: PriceVersion }>,
  listTasks: (params: { project_id: string; workpoint_id?: string; include_closed?: boolean }) =>
    client.get('/ledger/tasks', { params }) as Promise<{ code: number; data: { items: ConstructionTask[] } }>,

  createTask: (data: ConstructionTaskCreate) =>
    client.post('/ledger/tasks', data) as Promise<{ code: number; data: ConstructionTask }>,

  updateTask: (taskId: string, data: ConstructionTaskUpdate) =>
    client.patch(`/ledger/tasks/${taskId}`, data) as Promise<{ code: number; data: ConstructionTask }>,

  createPlanMapping: (data: { work_task_id: string; p6_task_id: string; allocation_ratio: number }) =>
    client.post('/ledger/plan-mappings', data) as Promise<{ code: number; data: TaskPlanMapping }>,

  removePlanMapping: (mappingId: string, reason: string) =>
    client.post(`/ledger/plan-mappings/${mappingId}/remove`, { reason }) as Promise<{ code: number; data: unknown }>,

  taskCenter: (params: {
    project_id: string
    as_of?: string
    fact_cutoff?: string
    include_closed?: boolean
    work_task_id?: string[]
  }) => client.get('/ledger/task-center', { params, paramsSerializer: { indexes: null } }) as Promise<{ code: number; data: TaskCenterResult }>,

  taskEntries: (taskId: string, params: { project_id: string; as_of?: string; fact_cutoff?: string; offset?: number; limit?: number }) =>
    client.get(`/ledger/tasks/${encodeURIComponent(taskId)}/entries`, { params }) as Promise<{ code: number; data: TaskFactEntries }>,
}
