import type { QueuedUpload } from './types'
import type { LocalCaptureDraft } from '../types/capture'

const DB_NAME = 'zhimou-mobile-capture'
const STORE_NAME = 'upload-queue'
/** v2：队列记录新增 ownerId / clientRecordId 并按 ownerId 建索引，支持"按账号看谁还压着活" */
const DB_VERSION = 3
const CAPTURE_STORE = 'capture-drafts'

function openDb(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open(DB_NAME, DB_VERSION)
    request.onupgradeneeded = () => {
      const db = request.result
      const store = db.objectStoreNames.contains(STORE_NAME)
        ? request.transaction!.objectStore(STORE_NAME)
        : db.createObjectStore(STORE_NAME, { keyPath: 'id' })
      // 旧库升级：已有记录保持原样（**不猜测归属**），只补索引；
      // 缺 ownerId 的历史记录由 queuePolicy 判为 legacy-unassigned，要求用户显式处理。
      if (!store.indexNames.contains('ownerId')) store.createIndex('ownerId', 'ownerId', { unique: false })
      if (!db.objectStoreNames.contains(CAPTURE_STORE)) db.createObjectStore(CAPTURE_STORE, { keyPath: 'id' })
    }
    request.onsuccess = () => resolve(request.result)
    request.onerror = () => reject(request.error || new Error('无法打开本地待传队列'))
  })
}

async function transact<T>(mode: IDBTransactionMode, run: (store: IDBObjectStore) => IDBRequest<T>, storeName = STORE_NAME): Promise<T> {
  const db = await openDb()
  return new Promise((resolve, reject) => {
    const fail = (error: unknown) => { db.close(); reject(error) }
    try {
      const tx = db.transaction(storeName, mode)
      const request = run(tx.objectStore(storeName))
      // request.success 仍可能随后事务 abort；只有 commit 才代表安全暂存。
      request.onerror = () => fail(request.error || new Error('本地队列操作失败'))
      tx.oncomplete = () => { db.close(); resolve(request.result) }
      tx.onerror = () => fail(tx.error || new Error('本地队列事务失败'))
      tx.onabort = () => fail(tx.error || new Error('本地队列事务被中止'))
    } catch (error) {
      fail(error)
    }
  })
}

async function mutateRecord(id: string, change: (item: QueuedUpload) => QueuedUpload | null) {
  const db = await openDb()
  return new Promise<QueuedUpload | null>((resolve, reject) => {
    let result: QueuedUpload | null = null
    let validationError: unknown
    const tx = db.transaction(STORE_NAME, 'readwrite')
    const store = tx.objectStore(STORE_NAME)
    const request = store.get(id)
    request.onsuccess = () => {
      try {
        if (!request.result) throw new Error('该待传数据已不存在')
        result = change(request.result as QueuedUpload)
        if (result) store.put(result)
        else store.delete(id)
      } catch (error) {
        validationError = error
        tx.abort()
      }
    }
    tx.oncomplete = () => { db.close(); resolve(result) }
    tx.onabort = tx.onerror = () => {
      db.close()
      reject(validationError || tx.error || new Error('本地队列事务失败'))
    }
  })
}

export const offlineQueue = {
  list: () => transact<QueuedUpload[]>('readonly', (store) => store.getAll()),
  put: (item: QueuedUpload) => transact<IDBValidKey>('readwrite', (store) => store.put(item)),
  removeOwned: (id: string, scope: { ownerId: string; projectId: string }) => mutateRecord(id, item => {
    if (!scope.ownerId || item.ownerId !== scope.ownerId || item.projectId !== scope.projectId) {
      throw new Error('只能移除当前账号、当前项目的待传数据；请切回采集账号与项目')
    }
    return null
  }),
  /**
   * 显式归属：把一条没有采集账号的历史记录补上归属与幂等键根。
   * 只在用户明确选择"这条是我在这个账号下拍的"时调用 —— 系统不自动猜测。
   */
  assignOwner: (id: string, owner: { id: string; name: string }, projectId: string) => mutateRecord(id, target => {
    if (target.ownerId) throw new Error('该记录已有采集账号，不能改写归属')
    if (!owner.id || target.projectId !== projectId) throw new Error('请切换到采集项目再确认归属')
    return {
      ...target, ownerId: owner.id, ownerName: owner.name,
      clientRecordId: target.clientRecordId || target.id,
      status: 'pending', error: undefined,
    }
  }),
}

export const captureDrafts = {
  list: async (ownerId: string, projectId: string) => (await transact<LocalCaptureDraft[]>('readonly', store => store.getAll(), CAPTURE_STORE))
    .filter(item => item.schema === 1 && item.ownerId === ownerId && item.projectId === projectId && typeof item.clientRecordId === 'string'
      && typeof item.date === 'string' && typeof item.savedAt === 'string' && typeof item.rawText === 'string' && Array.isArray(item.imageIds)
      && Array.isArray(item.items) && item.items.every(row => typeof row.description === 'string'))
    .sort((a, b) => b.savedAt.localeCompare(a.savedAt)),
  put: (item: LocalCaptureDraft) => transact<IDBValidKey>('readwrite', store => store.put(item), CAPTURE_STORE),
}
