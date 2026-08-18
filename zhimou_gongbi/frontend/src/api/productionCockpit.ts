/** 生产驾驶舱 API — 计划兑现、工程量产值及现场证据的轻量闭环。 */
import client from './client'
import type { ProductionCockpitSummary, WeeklyPlanTask } from '../types'

export interface ProductionCockpitParams {
  project_id?: string
  /** 技术员可用的分部分项统计口径；其他角色维持项目汇总。 */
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

  updatePlan: (id: string, data: WeeklyPlanTaskPayload) =>
    client.patch(`/production-cockpit/plans/${id}`, data) as Promise<{ code: number; data: WeeklyPlanTask }>,

  deletePlan: (id: string) =>
    client.delete(`/production-cockpit/plans/${id}`) as Promise<{ code: number }>,
}
