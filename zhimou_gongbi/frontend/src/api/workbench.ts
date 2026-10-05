import client from './client'
import type { ProgressMetrics } from './progress'
export type WorkbenchSection = 'summary' | 'progress' | 'attention' | 'todos' | 'configuration' | 'reports' | 'association'
export interface ValueTotal { currency: string; amount: string | null; known_subtotal: string | null; missing_amount_records: number }
export interface WorkbenchSummary {
  cumulative_value: ValueTotal[]; annual_value: ValueTotal[]; approved_week_increment: ValueTotal[]
  annual_year: number; week_start: string; period_label: string; week_entries_without_price: number
  week_increment_state: string; opening_cutoff: string | null; opening_ids: string[]; overlap_entries: string[]
  quantities: { unit: string; metric_code: string; source_kind: string; net_quantity: string }[]
}
export interface WorkItem { id: string; title: string; state: string; kind: string; next_action: string; href: string; occurrence_date?: string; reason?: string; deadline?: string | null; owner_name?: string | null; risk_level?: string }
export interface AssociationItem { item_id: string; record_id: string; record_version: number; description: string; location_text: string | null; process: string | null; quantity: string | null; unit: string | null; author_id: string; occurrence_date: string; created_at: string }
export interface WorkbenchData {
  summary: WorkbenchSummary
  progress: ProgressMetrics
  attention: { items: WorkItem[]; total: number; state_basis: string; no_items_mean: string }
  todos: { items: WorkItem[]; read_only?: boolean; scope?: string }
  configuration: { items: { task_id: string; title: string; gaps: string[]; href: string; next_action: string }[]; available?: boolean; active_task_count?: number; gap_task_count?: number | null; known_gap_task_count?: number; coverage_state?: string }
  reports: { items: { id: string; kind: string; status: string; revision: number; href: string; created_at: string; next_action: string }[]; can_generate: boolean }
  association: { items: AssociationItem[]; total: number }
}
export type WorkbenchModules = { [K in WorkbenchSection]?: { state: 'ready' | 'failed'; data: WorkbenchData[K] | null; read_at?: string; error?: string } }
export interface WorkbenchResult { project_id: string; role: string; as_of: string; fact_cutoff: string | null; read_at: string; timezone: string | null; timezone_state: string; data_environment: string; modules: WorkbenchModules }
export const workbenchApi = {
  get: (projectId: string, asOf?: string, factCutoff?: string, section?: WorkbenchSection) => client.get('/workbench', { params: { project_id: projectId, ...(asOf ? { as_of: asOf } : {}), ...(factCutoff ? { fact_cutoff: factCutoff } : {}), ...(section ? { section } : {}) } }) as Promise<{ data: WorkbenchResult }>,
}
