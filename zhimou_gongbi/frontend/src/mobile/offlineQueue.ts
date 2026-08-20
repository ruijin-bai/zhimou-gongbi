import type { QueuedUpload } from './types'

const DB_NAME = 'zhimou-mobile-capture'
const STORE_NAME = 'upload-queue'
const DB_VERSION = 1

function openDb(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open(DB_NAME, DB_VERSION)
    request.onupgradeneeded = () => {
      const db = request.result
      if (!db.objectStoreNames.contains(STORE_NAME)) db.createObjectStore(STORE_NAME, { keyPath: 'id' })
    }
    request.onsuccess = () => resolve(request.result)
    request.onerror = () => reject(request.error || new Error('无法打开本地待传队列'))
  })
}

async function transact<T>(mode: IDBTransactionMode, run: (store: IDBObjectStore) => IDBRequest<T>): Promise<T> {
  const db = await openDb()
  return new Promise((resolve, reject) => {
    const tx = db.transaction(STORE_NAME, mode)
    const request = run(tx.objectStore(STORE_NAME))
    request.onsuccess = () => resolve(request.result)
    request.onerror = () => reject(request.error || new Error('本地队列操作失败'))
    tx.oncomplete = () => db.close()
    tx.onerror = () => reject(tx.error || new Error('本地队列事务失败'))
  })
}

export const offlineQueue = {
  list: () => transact<QueuedUpload[]>('readonly', (store) => store.getAll()),
  put: (item: QueuedUpload) => transact<IDBValidKey>('readwrite', (store) => store.put(item)),
  remove: (id: string) => transact<undefined>('readwrite', (store) => store.delete(id)),
}
