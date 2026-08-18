/** 弱网兜底：仅缓存日报文本草稿；影像仍在网络恢复后通过影像中心上传。 */
const prefix = 'zhimou:offline-daily-log:'

export const offlineDrafts = {
  save: (logId: string, data: Record<string, unknown>) => localStorage.setItem(`${prefix}${logId}`, JSON.stringify({ saved_at: new Date().toISOString(), data })),
  get: (logId: string): { saved_at: string; data: Record<string, unknown> } | null => {
    try { return JSON.parse(localStorage.getItem(`${prefix}${logId}`) || 'null') } catch { return null }
  },
  remove: (logId: string) => localStorage.removeItem(`${prefix}${logId}`),
}
