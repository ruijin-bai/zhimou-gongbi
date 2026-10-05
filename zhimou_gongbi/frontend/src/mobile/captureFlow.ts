import type { CaptureAction, CaptureCreate, CaptureItemInput, CaptureRecord, LocalCaptureDraft } from '../types/capture'

interface Transport {
  byClientId: (token: string, projectId: string, clientId: string) => Promise<CaptureRecord>
  create: (token: string, body: CaptureCreate) => Promise<CaptureRecord>
  patch: (token: string, id: string, body: { expected_version: number; raw_text?: string | null; occurrence_date?: string; image_ids?: string[]; items: CaptureItemInput[] }) => Promise<CaptureRecord>
  submit: (token: string, id: string, body: CaptureAction) => Promise<CaptureRecord>
}
export const captureInput = (item: CaptureItemInput, id?: string): CaptureItemInput => ({
  ...(id ? { id } : {}), kind: item.kind, description: item.description, location_text: item.location_text || null,
  process: item.process || null, quantity: item.quantity === '' || item.quantity == null ? null : item.quantity,
  unit: item.unit || null, work_task_id: item.work_task_id || null, workpoint_id: item.workpoint_id || null,
})

/** Save immutable request before sending; a response loss always replays the same key/body. */
export async function submitCapture(draft: LocalCaptureDraft, token: string, transport: Transport,
  save: (draft: LocalCaptureDraft) => Promise<void>, current: () => boolean, requestId: () => string): Promise<LocalCaptureDraft> {
  let state = structuredClone(draft)
  const persist = async () => { state.savedAt = new Date().toISOString(); await save(structuredClone(state)) }
  const assertScope = (record: CaptureRecord) => {
    const norm = (value: string) => value.replace(/-/g, '').toLowerCase()
    if (norm(record.project_id) !== norm(draft.projectId) || norm(record.created_by) !== norm(draft.ownerId)) throw new Error('服务端回执账号或项目不一致，输入已保留')
  }
  if (state.ownerId !== draft.ownerId || state.projectId !== draft.projectId) throw new Error('采集作用域不一致')
  if (!current()) return state
  if (state.submitAttempt) {
    const result = await transport.submit(token, state.submitAttempt.recordId, state.submitAttempt.body)
    if (!current()) return state
    assertScope(result)
    if (result.id !== state.submitAttempt.recordId) throw new Error('受理回执标识不一致')
    state = { ...state, record: result, status: 'accepted', submitAttempt: undefined }
    await persist()
    return state
  }
  if (!state.createAttempt && !state.record) {
    state.createAttempt = { project_id: state.projectId, client_record_id: state.clientRecordId,
      occurrence_date: state.date, raw_text: state.rawText || null, input_channel: 'structured_form',
      image_ids: state.imageIds, items: state.items.map(item => captureInput(item)), ...(state.parseRunId ? { parse_run_id: state.parseRunId } : {}) }
    state.status = 'pending_receipt'
    await persist()
  }
  let record: CaptureRecord
  try { record = await transport.byClientId(token, state.projectId, state.clientRecordId) }
  catch (error) {
    if ((error as { status?: number }).status !== 404 || !state.createAttempt) throw error
    if (!current()) return state
    record = await transport.create(token, state.createAttempt)
  }
  if (!current()) return state
  assertScope(record)
  if (state.record && state.record.version !== record.version) throw new Error('服务器版本已变化，请回读当前内容后核对；本机输入仍保留')
  const eligible = record.items.map((item, index) => ({ item, index })).filter(row => ['draft', 'confirmed'].includes(row.item.state))
  if (!eligible.length) throw new Error('记录已受理，请回读已有记录，不能再次创建或覆盖')
  state = { ...state, record, status: 'server_draft', createAttempt: undefined }
  await persist()
  const items = state.items.map((item, index) => captureInput(item, record.items[index]?.id))
  if (items.some(item => !item.id) || items.length !== record.items.length) throw new Error('服务器采集项发生变化，请回读后核对')
  const previous = record.items.map(item => captureInput(item, item.id))
  const editable = eligible.filter(row => row.item.state === 'draft').map(row => items[row.index])
  const previousEditable = eligible.filter(row => row.item.state === 'draft').map(row => previous[row.index])
  const fullDraft = record.status === 'draft'
  if (JSON.stringify(editable) !== JSON.stringify(previousEditable) || (fullDraft && (state.rawText !== (record.raw_text || '') || state.date !== record.occurrence_date || JSON.stringify(state.imageIds) !== JSON.stringify(record.image_ids || [])))) {
    record = await transport.patch(token, record.id, { expected_version: record.version, items: editable,
      ...(fullDraft ? { raw_text: state.rawText || null, occurrence_date: state.date, image_ids: state.imageIds } : {}) })
    if (!current()) return state
    assertScope(record)
    state.record = record
    await persist()
  }
  const body: CaptureAction = { expected_version: record.version, request_id: requestId(),
    selected_item_ids: eligible.map(row => row.item.id), items: eligible.map(row => captureInput(state.items[row.index], row.item.id)) }
  state.submitAttempt = { recordId: record.id, body }
  state.status = 'pending_receipt'
  await persist()
  if (!current()) return state
  const result = await transport.submit(token, record.id, body)
  if (!current()) return state
  assertScope(result)
  if (result.id !== record.id) throw new Error('受理回执标识不一致')
  state = { ...state, record: result, status: 'accepted', submitAttempt: undefined }
  await persist()
  return state
}
