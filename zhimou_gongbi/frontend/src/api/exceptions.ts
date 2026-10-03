import client from './client'

export interface ExceptionItem {
  kind: 'issue' | 'recognition' | 'daily_log'
  severity: 'critical' | 'warning' | 'info'
  title: string
  detail: string
  workpoint_name: string
  occurred_at: string | null
  route: string
  entity_id: string
}

export interface ExceptionOverview {
  summary: { critical: number; warning: number; info: number; total: number }
  items: ExceptionItem[]
}

export const exceptionsApi = {
  overview: (projectId?: string) => client.get('/exceptions', { params: { project_id: projectId } }) as Promise<{ code: number; data: ExceptionOverview }>,
}
