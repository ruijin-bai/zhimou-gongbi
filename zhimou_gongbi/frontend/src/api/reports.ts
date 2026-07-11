/** 报表 API — weekly/monthly generate/CRUD/submit */
import client from './client'
import type { WeeklyReport, MonthlyReport } from '../types'

export const reportsApi = {
  // 周报
  listWeekly: (workpointId?: string, projectId?: string) =>
    client.get('/reports/weekly', { params: { workpoint_id: workpointId, project_id: projectId } }) as Promise<{ code: number; data: WeeklyReport[] }>,

  generateWeekly: (weekStart: string, workpointId: string) =>
    client.post('/reports/weekly/generate', { week_start: weekStart, workpoint_id: workpointId }) as Promise<{ code: number; data: WeeklyReport }>,

  getWeekly: (id: string) =>
    client.get(`/reports/weekly/${id}`) as Promise<{ code: number; data: WeeklyReport }>,

  updateWeekly: (id: string, data: Partial<WeeklyReport>) =>
    client.patch(`/reports/weekly/${id}`, data) as Promise<{ code: number; data: WeeklyReport }>,

  submitWeekly: (id: string) =>
    client.post(`/reports/weekly/${id}/submit`) as Promise<{ code: number; data: WeeklyReport }>,

  // 月报
  listMonthly: (workpointId?: string, projectId?: string) =>
    client.get('/reports/monthly', { params: { workpoint_id: workpointId, project_id: projectId } }) as Promise<{ code: number; data: MonthlyReport[] }>,

  generateMonthly: (month: string, workpointId: string) =>
    client.post('/reports/monthly/generate', { month, workpoint_id: workpointId }) as Promise<{ code: number; data: MonthlyReport }>,

  getMonthly: (id: string) =>
    client.get(`/reports/monthly/${id}`) as Promise<{ code: number; data: MonthlyReport }>,

  updateMonthly: (id: string, data: Partial<MonthlyReport>) =>
    client.patch(`/reports/monthly/${id}`, data) as Promise<{ code: number; data: MonthlyReport }>,

  submitMonthly: (id: string) =>
    client.post(`/reports/monthly/${id}/submit`) as Promise<{ code: number; data: MonthlyReport }>,
}
