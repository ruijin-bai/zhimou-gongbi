/** 本人站内通知：收件人由后端身份确定。 */
import client from './client'

export interface InboxMessage {
  id: string
  project_id: string
  warning_id: string | null
  payload: { issue_id?: string; warning_id?: string; warning_ids?: string[]; title?: string; action?: string; status?: string; round?: number; version?: number; reason?: string; note?: string; route?: string }
  delivered_at: string | null
  read_at: string | null
  created_at: string | null
}
export interface InboxPage { items: InboxMessage[]; total: number; unread: number; page: number; page_size: number }
export const notificationsApi = {
  list: (projectId: string, page = 1, unreadOnly = false) => client.get('/warnings/inbox/messages', {
    params: { project_id: projectId, page, page_size: 20, unread_only: unreadOnly },
  }) as Promise<{ code: number; data: InboxPage }>,
  read: (id: string, projectId: string) => client.post(`/warnings/inbox/messages/${id}/read`, undefined, {
    params: { project_id: projectId },
  }) as Promise<{ code: number; data: InboxMessage }>,
}
