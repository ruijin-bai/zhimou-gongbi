import client from './client'
import type { ConstructionTaskUpdate } from './factLedger'
export interface ConfigPayload {
  task?: ConstructionTaskUpdate
  mapping?: { p6_task_id: string; allocation_ratio: number }
  remove_mapping_id?: string
  reason: string
}
export interface ConfigChange {
  id: string; task_id: string; author_id: string; status: string; version: number
  baseline: { task: Record<string, unknown>; mappings: { id: string; plan: string; ratio: string; active: boolean }[] }
  payload: ConfigPayload
  events: { action: string; actor_id: string; at: string; detail: { note?: string } | null }[]
}
export const configChangesApi = {
  list: (id: string) => client.get(`/ledger/tasks/${id}/configuration-changes`) as Promise<{ data: ConfigChange[] }>,
  create: (id: string, payload: ConfigPayload) => client.post(`/ledger/tasks/${id}/configuration-changes`, payload) as Promise<{ data: ConfigChange }>,
  action: (row: ConfigChange, action: string, note = '', payload?: ConfigPayload) => client.post(`/ledger/configuration-changes/${row.id}/transition`, {
    expected_version: row.version, action, note, payload,
  }) as Promise<{ data: ConfigChange }>,
}
