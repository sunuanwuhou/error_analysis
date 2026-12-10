/**
 * 申论 Hub 笔记：IndexedDB 持久化（容量远大于 localStorage）。
 * 同步读写走内存镜像；启动时 hydrate，并把旧 localStorage 笔记迁过来。
 */

const DB_NAME = 'shenlun_hub_notes_v1'
const DB_VERSION = 1
const STORE_NOTES = 'notes'
const STORE_META = 'meta'

const LS_NOTES_PREFIX = 'shenlun:hubNotes:v1:'
const LS_CACHE_PREFIX = 'shenlun:cache:v1:'

type NoteRow = {
  id: string
  body: string
  updatedAt: string
}

const noteMem = new Map<string, string>()
const noteUpdatedAtMem = new Map<string, string>()
const serverUpdatedAtMem = new Map<string, string>()
const dirtyMem = new Set<string>()
let dbPromise: Promise<IDBDatabase> | null = null
let hydratePromise: Promise<void> | null = null
let hydrated = false
let lastWriteError = ''

function noteId(nodeId: string): string {
  return nodeId === '' ? '_uncategorized_' : nodeId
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
      if (!db.objectStoreNames.contains(STORE_NOTES)) {
        db.createObjectStore(STORE_NOTES, { keyPath: 'id' })
      }
      if (!db.objectStoreNames.contains(STORE_META)) {
        db.createObjectStore(STORE_META, { keyPath: 'key' })
      }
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

async function idbPutNote(row: NoteRow): Promise<void> {
  const db = await openDb()
  const tx = db.transaction(STORE_NOTES, 'readwrite')
  await idbReq(tx.objectStore(STORE_NOTES).put(row))
}

async function idbGetDirty(): Promise<string[]> {
  const db = await openDb()
  const tx = db.transaction(STORE_META, 'readonly')
  const row = (await idbReq(tx.objectStore(STORE_META).get('dirtyIds'))) as
    | { key: string; value: string[] }
    | undefined
  return Array.isArray(row?.value) ? row!.value.filter((x) => typeof x === 'string') : []
}

async function idbSetDirty(ids: string[]): Promise<void> {
  const db = await openDb()
  const tx = db.transaction(STORE_META, 'readwrite')
  await idbReq(tx.objectStore(STORE_META).put({ key: 'dirtyIds', value: ids }))
}

async function idbGetMetaValue(key: string): Promise<string> {
  const db = await openDb()
  const tx = db.transaction(STORE_META, 'readonly')
  const row = (await idbReq(tx.objectStore(STORE_META).get(key))) as
    | { key: string; value: string }
    | undefined
  return typeof row?.value === 'string' ? row.value : ''
}

async function idbSetMetaValue(key: string, value: string): Promise<void> {
  const db = await openDb()
  const tx = db.transaction(STORE_META, 'readwrite')
  await idbReq(tx.objectStore(STORE_META).put({ key, value }))
}

function serverMetaKey(id: string): string {
  return `serverAt:${id}`
}

function migrateLocalStorageNotesIntoMem(): string[] {
  const migrated: string[] = []
  if (typeof localStorage === 'undefined') return migrated
  try {
    const keys: string[] = []
    for (let i = 0; i < localStorage.length; i++) {
      const k = localStorage.key(i)
      if (k && k.startsWith(LS_NOTES_PREFIX)) keys.push(k)
    }
    for (const k of keys) {
      const id = k.slice(LS_NOTES_PREFIX.length) || '_uncategorized_'
      const body = localStorage.getItem(k)
      if (body == null) continue
      if (!noteMem.has(id)) noteMem.set(id, body)
      migrated.push(id)
    }
    const dirtyRaw = localStorage.getItem(`${LS_CACHE_PREFIX}notesDirty`)
    if (dirtyRaw) {
      try {
        const arr = JSON.parse(dirtyRaw) as unknown
        if (Array.isArray(arr)) {
          for (const x of arr) {
            if (typeof x === 'string') dirtyMem.add(x === '' ? '_uncategorized_' : x)
          }
        }
      } catch {
        /* ignore */
      }
    }
  } catch {
    /* ignore */
  }
  return migrated
}

function clearMigratedLocalStorageNotes(ids: string[]) {
  if (typeof localStorage === 'undefined') return
  for (const id of ids) {
    try {
      localStorage.removeItem(LS_NOTES_PREFIX + id)
    } catch {
      /* ignore */
    }
  }
  try {
    localStorage.removeItem(`${LS_CACHE_PREFIX}notesDirty`)
  } catch {
    /* ignore */
  }
}

/** 启动时调用一次：载入 IDB + 迁移旧 localStorage */
export function hydrateShenlunNotes(): Promise<void> {
  if (hydratePromise) return hydratePromise
  hydratePromise = (async () => {
    const migratedIds = migrateLocalStorageNotesIntoMem()
    try {
      const db = await openDb()
      const tx = db.transaction(STORE_NOTES, 'readonly')
      const all = (await idbReq(tx.objectStore(STORE_NOTES).getAll())) as NoteRow[]
      for (const row of all || []) {
        if (!row?.id) continue
        // IDB 优先；若仅 LS 有、IDB 无，保留 mem 里的迁移值
        if (!noteMem.has(row.id) || (row.body && row.body.length >= (noteMem.get(row.id)?.length || 0))) {
          noteMem.set(row.id, String(row.body || ''))
        }
        if (row.updatedAt) noteUpdatedAtMem.set(row.id, String(row.updatedAt))
      }
      const dirty = await idbGetDirty()
      for (const id of dirty) dirtyMem.add(id)

      const dbMeta = await openDb()
      const metaTx = dbMeta.transaction(STORE_META, 'readonly')
      const metaAll = (await idbReq(metaTx.objectStore(STORE_META).getAll())) as Array<{
        key: string
        value: unknown
      }>
      for (const row of metaAll || []) {
        if (!row?.key?.startsWith('serverAt:') || typeof row.value !== 'string') continue
        const id = row.key.slice('serverAt:'.length)
        if (id) serverUpdatedAtMem.set(id, row.value)
      }

      // 把迁移上来的笔记写回 IDB，并清掉 LS，释放配额给其它缓存
      for (const id of migratedIds) {
        const body = noteMem.get(id) ?? ''
        await idbPutNote({ id, body, updatedAt: new Date().toISOString() })
      }
      if (dirtyMem.size) await idbSetDirty([...dirtyMem])
      if (migratedIds.length) clearMigratedLocalStorageNotes(migratedIds)
    } catch (e) {
      lastWriteError = (e as Error)?.message || 'IndexedDB hydrate failed'
      // 无 IDB 时仍可用 mem（来自 LS 迁移）
    } finally {
      hydrated = true
    }
  })()
  return hydratePromise
}

export function isShenlunNotesHydrated(): boolean {
  return hydrated
}

export function getShenlunNoteWriteError(): string {
  return lastWriteError
}

export function readNoteLocal(nodeId: string): string {
  const id = noteId(nodeId)
  if (noteMem.has(id)) return noteMem.get(id) || ''
  // hydrate 前兜底读 LS
  try {
    return localStorage.getItem(LS_NOTES_PREFIX + id) ?? ''
  } catch {
    return ''
  }
}

export function readNoteLocalUpdatedAt(nodeId: string): string {
  const id = noteId(nodeId)
  return noteUpdatedAtMem.get(id) || ''
}

export function readNoteServerUpdatedAt(nodeId: string): string {
  const id = noteId(nodeId)
  return serverUpdatedAtMem.get(id) || ''
}

export function writeNoteServerUpdatedAt(nodeId: string, iso: string): void {
  const id = noteId(nodeId)
  const value = String(iso || '').trim()
  if (value) serverUpdatedAtMem.set(id, value)
  else serverUpdatedAtMem.delete(id)
  void idbSetMetaValue(serverMetaKey(id), value).catch(() => {
    /* ignore */
  })
}

export async function writeNoteLocalAsync(nodeId: string, bodyMd: string): Promise<boolean> {
  const id = noteId(nodeId)
  const body = String(bodyMd ?? '')
  const updatedAt = new Date().toISOString()
  noteMem.set(id, body)
  noteUpdatedAtMem.set(id, updatedAt)
  lastWriteError = ''
  try {
    await hydrateShenlunNotes()
    await idbPutNote({ id, body, updatedAt })
    // 顺手清掉同 key 的旧 LS，避免双写占空间
    try {
      localStorage.removeItem(LS_NOTES_PREFIX + id)
    } catch {
      /* ignore */
    }
    return true
  } catch (e) {
    lastWriteError = (e as Error)?.message || 'IndexedDB write failed'
    // 降级：尽量写 LS（可能仍因配额失败）
    try {
      localStorage.setItem(LS_NOTES_PREFIX + id, body)
      return true
    } catch {
      return false
    }
  }
}

/** 同步接口：更新内存并异步落盘；返回值表示内存已接受（落盘失败见 getShenlunNoteWriteError） */
export function writeNoteLocal(nodeId: string, bodyMd: string): boolean {
  const id = noteId(nodeId)
  const body = String(bodyMd ?? '')
  noteMem.set(id, body)
  noteUpdatedAtMem.set(id, new Date().toISOString())
  void writeNoteLocalAsync(nodeId, bodyMd).then((ok) => {
    if (!ok) {
      /* Hub 侧可通过 getShenlunNoteWriteError 展示 */
    }
  })
  return true
}

function readDirtyNoteIds(): string[] {
  return [...dirtyMem]
}

export function isNoteDirty(nodeId: string): boolean {
  return dirtyMem.has(noteId(nodeId))
}

export function markNoteDirty(nodeId: string): void {
  dirtyMem.add(noteId(nodeId))
  void idbSetDirty([...dirtyMem]).catch(() => {
    /* ignore */
  })
}

export function clearNoteDirty(nodeId: string): void {
  dirtyMem.delete(noteId(nodeId))
  void idbSetDirty([...dirtyMem]).catch(() => {
    /* ignore */
  })
}

export function listDirtyNoteIds(): string[] {
  // Hub / API 使用原始 nodeId（空串表示未分类）
  return readDirtyNoteIds().map((id) => (id === '_uncategorized_' ? '' : id))
}

export function countDirtyNotes(): number {
  return dirtyMem.size
}
