/**
 * 面试知识树笔记：IndexedDB 持久化（容量远大于 localStorage）。
 * 与申论 shenlunNoteIdb 同构：内存镜像 + 脏标记 + 编辑即本地落盘，联网后批量上传。
 */
const DB_NAME = 'ib_knowledge_notes_v1'
const DB_VERSION = 1
const STORE_NOTES = 'notes'
const STORE_META = 'meta'

type NoteRow = { id: string; body: string; updatedAt: string }

const noteMem = new Map<string, string>()
const noteUpdatedAtMem = new Map<string, string>()
const dirtyMem = new Set<string>()
let dbPromise: Promise<IDBDatabase> | null = null
let hydratePromise: Promise<void> | null = null
let hydrated = false

function key(nodeId: string): string {
  return nodeId || '_root_'
}

function openDb(): Promise<IDBDatabase> {
  if (dbPromise) return dbPromise
  dbPromise = new Promise((resolve, reject) => {
    if (typeof indexedDB === 'undefined') {
      reject(new Error('IndexedDB unavailable'))
      return
    }
    const req = indexedDB.open(DB_NAME, DB_VERSION)
    req.onupgradeneeded = () => {
      const db = req.result
      if (!db.objectStoreNames.contains(STORE_NOTES)) db.createObjectStore(STORE_NOTES, { keyPath: 'id' })
      if (!db.objectStoreNames.contains(STORE_META)) db.createObjectStore(STORE_META, { keyPath: 'key' })
    }
    req.onsuccess = () => resolve(req.result)
    req.onerror = () => reject(req.error || new Error('IndexedDB open failed'))
  })
  return dbPromise
}

function idbReq<T>(req: IDBRequest<T>): Promise<T> {
  return new Promise((resolve, reject) => {
    req.onsuccess = () => resolve(req.result)
    req.onerror = () => reject(req.error || new Error('IndexedDB request failed'))
  })
}

function idbTxDone(tx: IDBTransaction): Promise<void> {
  return new Promise((resolve, reject) => {
    tx.oncomplete = () => resolve()
    tx.onerror = () => reject(tx.error || new Error('IndexedDB tx failed'))
    tx.onabort = () => reject(tx.error || new Error('IndexedDB tx aborted'))
  })
}

async function idbPutNote(row: NoteRow): Promise<void> {
  const db = await openDb()
  const tx = db.transaction(STORE_NOTES, 'readwrite')
  tx.objectStore(STORE_NOTES).put(row)
  await idbTxDone(tx)
}

async function idbSetDirty(ids: string[]): Promise<void> {
  const db = await openDb()
  const tx = db.transaction(STORE_META, 'readwrite')
  tx.objectStore(STORE_META).put({ key: 'dirty', value: ids })
  await idbTxDone(tx)
}

export function hydrateIbNotes(): Promise<void> {
  if (hydratePromise) return hydratePromise
  hydratePromise = (async () => {
    try {
      const db = await openDb()
      const tx = db.transaction(STORE_NOTES, 'readonly')
      const all = (await idbReq(tx.objectStore(STORE_NOTES).getAll())) as NoteRow[]
      for (const row of all || []) {
        if (!row?.id) continue
        noteMem.set(row.id, String(row.body || ''))
        if (row.updatedAt) noteUpdatedAtMem.set(row.id, String(row.updatedAt))
      }
      const metaTx = db.transaction(STORE_META, 'readonly')
      const dirtyRow = (await idbReq(metaTx.objectStore(STORE_META).get('dirty'))) as
        | { key: string; value: string[] }
        | undefined
      for (const id of dirtyRow?.value ?? []) dirtyMem.add(id)
    } catch {
      /* 无 IDB 时退化为内存态 */
    } finally {
      hydrated = true
    }
  })()
  return hydratePromise
}

export function isIbNotesHydrated(): boolean {
  return hydrated
}

export function readIbNoteLocal(nodeId: string): string {
  return noteMem.get(key(nodeId)) ?? ''
}

export function readIbNoteLocalUpdatedAt(nodeId: string): string {
  return noteUpdatedAtMem.get(key(nodeId)) ?? ''
}

/** 本地写入：先更内存，再异步落盘；返回是否接受 */
export function writeIbNoteLocal(nodeId: string, bodyMd: string): boolean {
  const k = key(nodeId)
  noteMem.set(k, String(bodyMd ?? ''))
  noteUpdatedAtMem.set(k, new Date().toISOString())
  void hydrateIbNotes()
    .then(() => idbPutNote({ id: k, body: String(bodyMd ?? ''), updatedAt: noteUpdatedAtMem.get(k) || '' }))
    .catch(() => {
      /* ignore */
    })
  return true
}

export function isIbNoteDirty(nodeId: string): boolean {
  return dirtyMem.has(key(nodeId))
}

export function markIbNoteDirty(nodeId: string): void {
  dirtyMem.add(key(nodeId))
  void idbSetDirty([...dirtyMem]).catch(() => {
    /* ignore */
  })
}

export function clearIbNoteDirty(nodeId: string): void {
  dirtyMem.delete(key(nodeId))
  void idbSetDirty([...dirtyMem]).catch(() => {
    /* ignore */
  })
}

export function listIbDirtyNoteIds(): string[] {
  return [...dirtyMem].map((id) => (id === '_root_' ? '' : id))
}

export function countIbDirtyNotes(): number {
  return dirtyMem.size
}
