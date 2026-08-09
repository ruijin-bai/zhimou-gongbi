/** 看板 API — kpi/heatmap/trend/input/issues/pilot-metrics */
import client from './client'
import type { KpiData, SubmissionHeatmapData, InputSummaryItem, IssueItem, WorkpointSummaryItem, PilotMetrics } from '../types'

export const dashboardApi = {
  getKpi: (projectId?: string) =>
    client.get('/dashboard/kpi', { params: { project_id: projectId } }) as Promise<{ code: number; data: KpiData }>,

  getSubmissionHeatmap: (days = 7, projectId?: string) =>
    client.get('/dashboard/submission-heatmap', { params: { days, project_id: projectId } }) as Promise<{ code: number; data: SubmissionHeatmapData }>,

  getProgressTrend: (days = 14, projectId?: string) =>
    client.get('/dashboard/progress-trend', { params: { days, project_id: projectId } }) as Promise<{ code: number; data: { items: any[] } }>,

  getInputSummary: (projectId?: string) =>
    client.get('/dashboard/input-summary', { params: { project_id: projectId } }) as Promise<{ code: number; data: { items: InputSummaryItem[] } }>,

  getIssuesDistribution: (projectId?: string) =>
    client.get('/dashboard/issues-distribution', { params: { project_id: projectId } }) as Promise<{ code: number; data: { items: IssueItem[] } }>,

  getWorkpointSummary: (projectId?: string) =>
    client.get('/dashboard/workpoint-summary', { params: { project_id: projectId } }) as Promise<{ code: number; data: { items: WorkpointSummaryItem[] } }>,

  getPilotMetrics: (days = 30, projectId?: string) =>
    client.get('/dashboard/pilot-metrics', { params: { days, project_id: projectId } }) as Promise<{ code: number; data: PilotMetrics }>,
}
