/**
 * 现场快报本地存储（IndexedDB）：
 * - draft：正在填写的快报（文字、照片原件、已确认字段），刷新/断电不丢；
 * - outbox：已确认但未送达的快报，联网后按 client_draft_id 幂等重放（服务端同ID只生成一份日报）。
 */
export interface StoredPhoto { name: string; type: string; blob: Blob; uploadedId?: string }

export interface QuickDraft {
  key: string               // `${userId}:${projectId}`
  clientDraftId: string
  projectId: string
  text: string
  channel: 'voice' | 'text' | 'photo'
  photos: StoredPhoto[]
  serverDraftId?: string
  confirmed?: Record<string, unknown>
  updatedAt: number
}

export interface OutboxItem {
  clientDraftId: string
  userId: string
  projectId: string
  text: string
  channel: string
  photos: StoredPhoto[]
  confirmed: Record<string, unknown>
  allowDuplicate?: boolean
  duplicateReason?: string
  createdAt: number
  attempts: number
  lastError?: string
}

const DB = 'zhimou-site'
const VERSION = 1

function open(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(DB, VERSION)
    req.onupgradeneeded = () => {
      const db = req.result
      if (!db.objectStoreNames.contains('draft')) db.createObjectStore('draft', { keyPath: 'key' })
      if (!db.objectStoreNames.contains('outbox')) db.createObjectStore('outbox', { keyPath: 'clientDraftId' })
    }
    req.onsuccess = () => resolve(req.result)
    req.onerror = () => reject(req.error)
  })
}

async function tx<T>(store: string, mode: IDBTransactionMode, fn: (s: IDBObjectStore) => IDBRequest<T> | void): Promise<T | undefined> {
  const db = await open()
  return new Promise((resolve, reject) => {
    const t = db.transaction(store, mode)
    const s = t.objectStore(store)
    const req = fn(s)
    let result: T | undefined
    if (req) req.onsuccess = () => { result = req.result }
    t.oncomplete = () => { db.close(); resolve(result) }
    t.onerror = () => { db.close(); reject(t.error) }
    t.onabort = () => { db.close(); reject(t.error) }
  })
}

export const siteStore = {
  getDraft: (key: string) => tx<QuickDraft>('draft', 'readonly', (s) => s.get(key)),
  saveDraft: (d: QuickDraft) => tx('draft', 'readwrite', (s) => { s.put({ ...d, updatedAt: Date.now() }) }),
  clearDraft: (key: string) => tx('draft', 'readwrite', (s) => { s.delete(key) }),
  listOutbox: async (userId: string) => ((await tx<OutboxItem[]>('outbox', 'readonly', (s) => s.getAll())) || []).filter((i) => i.userId === userId),
  putOutbox: (item: OutboxItem) => tx('outbox', 'readwrite', (s) => { s.put(item) }),
  removeOutbox: (id: string) => tx('outbox', 'readwrite', (s) => { s.delete(id) }),
}

export function newClientId(): string {
  return typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
    ? crypto.randomUUID()
    : `qr-${Date.now()}-${Math.random().toString(16).slice(2)}`
}
