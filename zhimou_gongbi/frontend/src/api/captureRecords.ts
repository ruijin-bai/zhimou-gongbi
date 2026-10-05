import type { CaptureAction, CaptureCandidate, CaptureCreate, CaptureItemInput, CaptureRecord } from '../types/capture'

export class CaptureApiError extends Error {
  constructor(message: string, public status = 0) { super(message) }
}
export async function captureRequest<T>(token: string, path: string, method = 'GET', body?: unknown): Promise<T> {
  let response: Response
  try {
    response = await fetch(`/api/v1${path}`, { method, headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
      ...(body === undefined ? {} : { body: JSON.stringify(body) }) })
  } catch { throw new CaptureApiError('网络不可用，现场输入已保留') }
  const result = await response.json().catch(() => null)
  if (!response.ok || result?.code !== 200) throw new CaptureApiError(result?.message || `受理状态未确认 (${response.status})`, response.status)
  return result.data
}
const request = captureRequest
export const captureApi = {
  rejectClue: (token: string, itemId: string, body: { expected_record_version: number; request_id: string; reason: string }) => request<CaptureRecord>(token, `/capture-items/${itemId}/reject-clue`, 'POST', body),
  confirmClue: (token: string, itemId: string, body: { expected_record_version: number; request_id: string; title: string; risk_level: 'low' | 'medium' | 'high' | 'critical' }) => request<CaptureRecord>(token, `/capture-items/${itemId}/confirm-clue`, 'POST', body),
  get: (token: string, id: string) => request<CaptureRecord>(token, `/capture-records/${encodeURIComponent(id)}`),
  candidates: (token: string, projectId: string, workpointId?: string) => request<CaptureCandidate[]>(token, `/capture-records/task-candidates?project_id=${encodeURIComponent(projectId)}${workpointId ? `&workpoint_id=${encodeURIComponent(workpointId)}` : ''}`),
  byClientId: (token: string, projectId: string, clientId: string) => request<CaptureRecord>(token, `/capture-records/by-client-id?project_id=${encodeURIComponent(projectId)}&client_record_id=${encodeURIComponent(clientId)}`),
  create: (token: string, body: CaptureCreate) => request<CaptureRecord>(token, '/capture-records', 'POST', body),
  patch: (token: string, id: string, body: { expected_version: number; raw_text?: string | null; occurrence_date?: string; image_ids?: string[]; items: CaptureItemInput[] }) => request<CaptureRecord>(token, `/capture-records/${id}`, 'PATCH', body),
  submit: (token: string, id: string, body: CaptureAction) => request<CaptureRecord>(token, `/capture-records/${id}/submit`, 'POST', body),
  list: (token: string, projectId: string, state?: string, mine = false, page = 1) => request<{ items: CaptureRecord[]; total: number }>(token, `/capture-records?project_id=${encodeURIComponent(projectId)}${state ? `&state=${state}` : ''}${mine ? '&mine=true' : ''}&page=${page}`),
  associate: (token: string, itemId: string, body: { expected_record_version: number; request_id: string; work_task_id: string }) => request<CaptureRecord>(token, `/capture-items/${itemId}/associate`, 'POST', body),
}
