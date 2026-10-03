/** 生产驾驶舱 API — 计划兑现、工程量产值及现场证据的轻量闭环。 */
import client from './client'
import type { ProductionCockpitSummary, WeeklyPlanTask } from '../types'

export interface ProductionCockpitParams {
  project_id?: string
  /** 技术员可用的分项统计口径；其他角色维持项目汇总。 */
  workpoint_id?: string
  period_start?: string
  period_end?: string
}

export interface WeeklyPlanTaskPayload {
  project_id?: string
  workpoint_id?: string
  week_start?: string
  name?: string
  description?: string | null
  target_quantity?: number
  quantity_unit?: string
  unit_price?: number | null
  target_output_value?: number | null
  owner_name?: string | null
}

export const productionCockpitApi = {
  /**
   * 后端契约：汇集已确认的计划、日报工程量、产值与日报/影像证据。
   * 计划不存在时返回 null 指标和空差异清单，前端明确提示补录计划，不以零值伪造进度。
   */
  getSummary: (params: ProductionCockpitParams = {}) =>
    client.get('/production-cockpit/summary', { params }) as Promise<{ code: number; data: ProductionCockpitSummary }>,

  listPlans: (params: { project_id?: string; week_start?: string } = {}) =>
    client.get('/production-cockpit/plans', { params }) as Promise<{ code: number; data: WeeklyPlanTask[] }>,

  createPlan: (data: Required<Pick<WeeklyPlanTaskPayload, 'project_id' | 'workpoint_id' | 'week_start' | 'name' | 'target_quantity' | 'quantity_unit'>> & WeeklyPlanTaskPayload) =>
    client.post('/production-cockpit/plans', data) as Promise<{ code: number; data: WeeklyPlanTask }>,

  /** 复制某周计划到目标周（可整体调量），替代每周重录 */
  copyFromWeek: (data: {
    project_id: string
    from_week_start: string
    to_week_start: string
    workpoint_id?: string
    quantity_factor?: number
    overwrite?: boolean
  }) =>
    client.post('/production-cockpit/plans/copy-from-week', data) as Promise<{
      code: number; message: string
      data: { created: number; updated: number; skipped: number; skipped_detail: any[] }
    }>,

  updatePlan: (id: string, data: WeeklyPlanTaskPayload) =>
    client.patch(`/production-cockpit/plans/${id}`, data) as Promise<{ code: number; data: WeeklyPlanTask }>,

  deletePlan: (id: string) =>
    client.delete(`/production-cockpit/plans/${id}`) as Promise<{ code: number }>,
}


/* ==================== 周产值对账 ==================== */

export interface WeeklyValueItem {
  workpoint_id: string
  name: string | null
  chapter: string | null
  unit: string | null
  unit_price: number | null
  week_planned_qty: number | null
  week_planned_value: number | null
  week_qty: number | null
  week_value: number
  total_qty: number | null
  total_value: number
  contract_qty: number | null
  contract_value: number | null
  percent: number | null
  daily_log_count: number
}

export interface WeeklyValueData {
  week_start: string
  week_end: string
  items: WeeklyValueItem[]
  chapters: { name: string; week_value: number; total_value: number; contract_value: number | null; percent: number | null }[]
  totals: {
    week_planned_value: number
    week_value: number
    total_value: number
    contract_value: number
    item_count: number
    log_count: number
    week_rate: number | null
    percent: number | null
  }
}

export const weeklyValueApi = {
  /** 周产值对账单：本周量×单价、累计 vs 合同、按章节汇总（只认已审核日报） */
  get: (projectId: string, weekStart?: string) =>
    client.get('/production-cockpit/weekly-value', { params: { project_id: projectId, week_start: weekStart } }) as
      Promise<{ code: number; data: WeeklyValueData }>,

  /** 导出对账 Excel（活表公式）。返回 Blob，由调用方触发下载。 */
  exportExcel: (projectId: string, weekStart: string) =>
    client.get('/export/weekly-value', { params: { project_id: projectId, week_start: weekStart }, responseType: 'blob' }) as
      Promise<{ data: Blob }>,
}
