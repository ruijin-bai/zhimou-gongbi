import type { LocalCaptureDraft } from '../types/capture'

export interface LegacyDraft { v: number; ownerId: string; projectId: string; workpointId: string; taskId: string; date: string;
  logId?: string; captureRecordId?: string; status?: string; savedAt?: string; imageIds?: string[]; values: Record<string, string> }
export function legacyDraft(ownerId: string, projectId: string, read: (key: string) => string | null) {
  try {
    const last = JSON.parse(read(`zhimou:mobile:daily-last:${JSON.stringify([ownerId, projectId])}`) || 'null')
    if (!last?.workpointId || !last.date) return null
    const key = `zhimou:mobile:daily:${JSON.stringify([ownerId, projectId, last.workpointId, last.date, last.taskId || ''])}`
    const item = JSON.parse(read(key) || 'null') as LegacyDraft | null
    if (item?.v !== 1 || item.ownerId !== ownerId || item.projectId !== projectId || item.captureRecordId || !['draft', 'returned'].includes(item.status || 'draft')) return null
    return { key, item }
  } catch { return null }
}
export function adaptLegacy(found: ReturnType<typeof legacyDraft>, existing: LocalCaptureDraft[], makeId: () => string): LocalCaptureDraft | null {
  if (!found || found.item.logId || existing.some(draft => draft.legacyKey === found.key)) return null
  const { item, key } = found, values = item.values || {}
  const description = [values.process, values.completion, values.issues].filter(value => value?.trim()).join('；')
  if (!description && !values.quantity_done?.trim()) return null
  return { id: makeId(), schema: 1, ownerId: item.ownerId, projectId: item.projectId, clientRecordId: makeId(),
    date: item.date, rawText: JSON.stringify({ legacy_schema: 'mobile-daily-v1', fields: Object.fromEntries(
      ['process', 'completion', 'issues', 'quantity_done', 'quantity_unit', 'personnel_count', 'machinery_count']
        .filter(name => typeof values[name] === 'string').map(name => [name, values[name]])) }),
    legacyKey: key, savedAt: item.savedAt || new Date().toISOString(), status: 'local_draft',
    imageIds: (item.imageIds || []).filter(value => typeof value === 'string'),
    items: [{ kind: values.quantity_done?.trim() ? 'quantity_report' : 'activity_note', description,
      process: values.process || null, quantity: values.quantity_done?.trim() || null, unit: values.quantity_unit || null,
      workpoint_id: item.workpointId || null, work_task_id: item.taskId || null }] }
}
