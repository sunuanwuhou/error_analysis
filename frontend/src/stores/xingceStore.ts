import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import { xingceApi } from '@/api/xingce'
import type { ErrorEntry, KnowledgeNode, AttemptSummary, DirTree, TypeRule } from '@/api/xingce'
import { cloneDefaultDirTree, cloneDefaultTypeRules } from '@/lib/xingceDefaults'

// ── 知识树工具 ────────────────────────────────────────────────────────────────

// 与旧版一级知识目录对齐：旧版保留 9 个一级根（含未分类/其他/行政执法/政治理论），
// 仅把明显的题型别名（如“片段阅读”）折叠到对应根下。此前这里只列 6 个，
// 导致 buildTree 把未分类/行政执法/政治理论当作“脏根”折叠进“其他”。
const FIXED_ROOT_ORDER = [
  '言语理解与表达',
  '判断推理',
  '数量关系',
  '资料分析',
  '常识判断',
  '未分类',
  '其他',
  '行政执法',
  '政治理论',
]
const KNOWLEDGE_EXPANDED_STORAGE_KEY = 'xc_vue_knowledge_expanded_ids'
const ACTIVE_NODE_STORAGE_KEY = 'xc_vue_active_node_id'
const INVALID_NODE_TITLES = new Set(['undefined', 'null', 'nan', '[object object]'])
const NOISY_ROOT_REMAP = new Map<string, string>([
  ['片段阅读', '言语理解与表达'],
  ['数字推理', '数量关系'],
  ['数学运算', '数量关系'],
  ['和差倍比', '数量关系'],
  ['核心思维纯笔记', '数量关系'],
  ['比例法', '数量关系'],
  ['混合', '数量关系'],
  ['鸡兔', '数量关系'],
  ['年龄问题', '数量关系'],
  ['容斥', '数量关系'],
  ['数列', '数量关系'],
  ['数推', '数量关系'],
  ['植树问题', '数量关系'],
  ['最不利', '数量关系'],
  ['逻辑判断', '判断推理'],
  ['物理', '常识判断'],
  ['未细分', '其他'],
  ['未分类', '其他'],
])

function normalizeKnowledgeTitleForCleanup(title: string): string {
  return String(title || '')
    .replace(/\uFEFF/g, '')
    .replace(/\u200B/g, '')
    .replace(/\u00A0/g, '')
    .replace(/[()（）【】\[\]·•,，.:：;；!?！？-]/g, '')
    .replace(/\s+/g, '')
    .trim()
}

function resolveNoisyRootAlias(title: string): string {
  return NOISY_ROOT_REMAP.get(normalizeKnowledgeTitleForCleanup(title)) || ''
}

function makeVirtualRoot(title: string, order: number): TreeNode {
  return {
    id: `__virtual_root__${title}`,
    parentId: null,
    title,
    level: 1,
    order,
    children: [],
    _mergedIds: [`__virtual_root__${title}`],
  }
}

type TreeNode = KnowledgeNode & {
  children: TreeNode[]
  _mergedIds?: string[]
}

function normalizeDisplayTitle(raw: unknown, fallback: string): string {
  const text = String(raw || '')
    .replace(/\u0000/g, '')
    .replace(/\uFFFD/g, '')
    .trim()
  if (!text) return fallback
  const cleaned = text
    .replace(/^[“”"'‘’`]+/, '')
    .replace(/[“”"'‘’`]+$/, '')
    .trim()
  if (!cleaned) return fallback
  if (/^\?+$/.test(cleaned)) return fallback
  if (/^(?:\?{2,}|未分类\?|未细分\?|知识点\?)$/i.test(cleaned)) return fallback
  return cleaned
}

function getNodeMergedIds(node: KnowledgeNode): string[] {
  const merged = (node as TreeNode)._mergedIds
  if (!Array.isArray(merged) || merged.length === 0) return [node.id]
  return merged
}

function mergeDuplicateSiblings(nodes: TreeNode[]) {
  if (!nodes.length) return
  nodes.forEach(n => mergeDuplicateSiblings(n.children ?? []))
  const seen = new Map<string, TreeNode>()
  const next: TreeNode[] = []
  for (const node of nodes) {
    const key = normalizeKnowledgeTitleForCleanup(node.title)
    if (!key) {
      next.push(node)
      continue
    }
    const existing = seen.get(key)
    if (!existing) {
      seen.set(key, node)
      next.push(node)
      continue
    }
    const mergedIds = new Set<string>([...getNodeMergedIds(existing), ...getNodeMergedIds(node)])
    existing._mergedIds = [...mergedIds]
    existing.children = [...(existing.children ?? []), ...(node.children ?? [])]
  }
  nodes.splice(0, nodes.length, ...next)
}

function collapseSameTitleChildren(nodes: TreeNode[]) {
  nodes.forEach(node => {
    collapseSameTitleChildren(node.children ?? [])
    const normalizedSelf = normalizeKnowledgeTitleForCleanup(node.title)
    if (!normalizedSelf || !(node.children ?? []).length) return

    const remained: TreeNode[] = []
    for (const child of node.children ?? []) {
      const normalizedChild = normalizeKnowledgeTitleForCleanup(child.title)
      if (normalizedChild && normalizedChild === normalizedSelf) {
        const mergedIds = new Set<string>([...getNodeMergedIds(node), ...getNodeMergedIds(child)])
        node._mergedIds = [...mergedIds]
        remained.push(...(child.children ?? []))
        continue
      }
      remained.push(child)
    }
    node.children = remained
  })
}

function rebalanceDepth1ByAlias(roots: TreeNode[]) {
  const rootByTitle = new Map<string, TreeNode>()
  roots.forEach(root => {
    rootByTitle.set(normalizeKnowledgeTitleForCleanup(root.title), root)
  })

  for (const root of roots) {
    if (!Array.isArray(root.children) || root.children.length === 0) continue
    const remained: TreeNode[] = []
    for (const child of root.children) {
      const alias = resolveNoisyRootAlias(child.title)
      if (!alias) {
        remained.push(child)
        continue
      }
      const target = rootByTitle.get(normalizeKnowledgeTitleForCleanup(alias))
      if (!target || target.id === root.id) {
        remained.push(child)
        continue
      }
      child.parentId = target.id
      child.level = 2
      target.children = [...(target.children ?? []), child]
    }
    root.children = remained
  }
}

/** 把扁平节点列表组装成树（父子引用） */
function buildTree(flatNodes: KnowledgeNode[]): KnowledgeNode[] {
  const map = new Map<string, TreeNode>()
  const roots: TreeNode[] = []

  // 仅清洗展示层结构，不改写原始 knowledgeNodes，避免误伤历史数据。
  for (const raw of flatNodes) {
    const id = String(raw.id || '').trim()
    const title = normalizeDisplayTitle(raw.title, '未分类')
    if (!id || !title) continue
    if (INVALID_NODE_TITLES.has(title.toLowerCase())) continue
    const parentIdRaw = raw.parentId == null ? null : String(raw.parentId).trim()
    const parentId = parentIdRaw && parentIdRaw !== id ? parentIdRaw : null
    if (map.has(id)) continue
    map.set(id, { ...raw, id, title, parentId, children: [], _mergedIds: [id] })
  }

  // 父节点已失效（引用不存在）的节点先降级为 root，再参与后续根归并。
  for (const node of map.values()) {
    if (node.parentId && !map.has(node.parentId)) {
      node.parentId = null
    }
  }

  // 旧版行为收口：
  // 1) 固定 6 根始终存在（缺失则补虚拟根，仅用于展示层）
  // 2) 脏根/重复根一律归并到目标根下，避免根层污染
  const rootByTitle = new Map<string, TreeNode>()
  for (const node of map.values()) {
    if (node.parentId) continue
    const normalized = normalizeKnowledgeTitleForCleanup(node.title)
    if (!rootByTitle.has(normalized)) {
      rootByTitle.set(normalized, node)
    }
  }
  FIXED_ROOT_ORDER.forEach((title, idx) => {
    const normalized = normalizeKnowledgeTitleForCleanup(title)
    if (!rootByTitle.has(normalized)) {
      const virtualRoot = makeVirtualRoot(title, idx)
      map.set(virtualRoot.id, virtualRoot)
      rootByTitle.set(normalized, virtualRoot)
    }
  })

  for (const node of map.values()) {
    if (node.parentId) continue
    const normalized = normalizeKnowledgeTitleForCleanup(node.title)
    const canonicalSameTitle = rootByTitle.get(normalized)
    const isFixedRootTitle = FIXED_ROOT_ORDER.some(t => normalizeKnowledgeTitleForCleanup(t) === normalized)

    // 重复固定根：只保留一个根，其余收编到 canonical 根下。
    if (isFixedRootTitle && canonicalSameTitle && canonicalSameTitle.id !== node.id) {
      node.parentId = canonicalSameTitle.id
      node.level = 2
      continue
    }

    if (isFixedRootTitle) continue

    const alias = resolveNoisyRootAlias(node.title) || '其他'
    const targetRoot = rootByTitle.get(normalizeKnowledgeTitleForCleanup(alias))
    if (targetRoot && targetRoot.id !== node.id) {
      node.parentId = targetRoot.id
      node.level = 2
    }
  }

  for (const n of map.values()) {
    if (n.parentId && map.has(n.parentId)) {
      map.get(n.parentId)!.children!.push(n)
    } else {
      roots.push(n)
    }
  }

  // 同父同名节点合并，减少二级脏节点重复。
  rebalanceDepth1ByAlias(roots)
  mergeDuplicateSiblings(roots)
  // 折叠“父子同名”包裹层（对齐旧版 collapseDuplicateKnowledgeWrappers 思路）。
  collapseSameTitleChildren(roots)
  // 包裹层折叠后可能再次产生同级同名，补一轮去重。
  mergeDuplicateSiblings(roots)

  // 按旧版稳定排序思路：根按固定顺序；其余按 order（有值优先）+ 标题 + id。
  const sortChildren = (nodes: TreeNode[], isRoot = false) => {
    nodes.sort((a, b) => {
      if (isRoot) {
        const ai = FIXED_ROOT_ORDER.indexOf(a.title)
        const bi = FIXED_ROOT_ORDER.indexOf(b.title)
        const av = ai === -1 ? 999 : ai
        const bv = bi === -1 ? 999 : bi
        if (av !== bv) return av - bv
      }
      const ao = Number.isFinite(a.order as number) ? Number(a.order) : null
      const bo = Number.isFinite(b.order as number) ? Number(b.order) : null
      if (ao != null && bo != null && ao !== bo) return ao - bo
      if (ao != null && bo == null) return -1
      if (ao == null && bo != null) return 1
      const byTitle = String(a.title || '').localeCompare(String(b.title || ''), 'zh-CN')
      if (byTitle !== 0) return byTitle
      return String(a.id || '').localeCompare(String(b.id || ''), 'zh-CN')
    })
    nodes.forEach(n => n.children && sortChildren(n.children as TreeNode[]))
  }
  sortChildren(roots, true)
  return roots as KnowledgeNode[]
}

/**
 * 对齐旧版 resolveErrorKnowledgeNodeId（legacy-app.bundle.js:13772）：
 * noteNodeId 在节点库中仍存在时直接用；否则按 type/subtype/subSubtype（优先）
 * 或 knowledgePathTitles 逐级匹配原始节点。匹配基于原始扁平节点，避免展示层
 * 的别名合并影响归属。
 */
function resolveErrorKnowledgeNodeId(e: ErrorEntry, flatNodes: KnowledgeNode[]): string {
  const byId = new Map<string, KnowledgeNode>()
  flatNodes.forEach(n => byId.set(String(n.id || ''), n))
  const nid = String(e.noteNodeId || '').trim()
  if (nid && byId.has(nid)) return nid

  const rec = e as Record<string, unknown>
  const seq = [e.type, e.subtype, e.subSubtype]
    .map(v => String(v ?? '').trim())
    .filter(Boolean)
  const collapsed = seq.filter((t, i) => i === 0 || t !== seq[i - 1]).slice(0, 5)

  const candidates: string[][] = []
  if (collapsed.length) candidates.push(collapsed)
  const kpt = rec.knowledgePathTitles
  if (Array.isArray(kpt)) {
    const arr = kpt.map(v => String(v ?? '').trim()).filter(Boolean).slice(0, 5)
    if (arr.length) candidates.push(arr)
  }

  for (const titles of candidates) {
    let siblings = flatNodes.filter(n => {
      const pid = String(n.parentId || '').trim()
      return !pid || !byId.has(pid)
    })
    let matched: KnowledgeNode | null = null
    for (const title of titles) {
      matched = siblings.find(n => String(n.title || '').trim() === title) || null
      if (!matched) break
      const curId = String(matched.id)
      siblings = flatNodes.filter(n => String(n.parentId || '') === curId)
    }
    if (matched) return String(matched.id)
  }
  return ''
}

/** 把原始节点 id 映射到展示树节点 id（兼容别名合并后的 _mergedIds） */
function mapToDisplayNodeId(id: string, tree: KnowledgeNode[]): string {
  const walk = (nodes: KnowledgeNode[]): string => {
    for (const n of nodes) {
      const merged = (n as unknown as Record<string, unknown>)._mergedIds
      if (String(n.id) === id || (Array.isArray(merged) && merged.map(String).includes(id))) {
        return String(n.id)
      }
      const hit = walk(n.children || [])
      if (hit) return hit
    }
    return ''
  }
  return walk(tree)
}

/** 收集节点及所有子孙的 id */
function collectDescendantIds(node: KnowledgeNode): string[] {
  const ids: string[] = [...getNodeMergedIds(node)]
  for (const c of node.children ?? []) {
    ids.push(...collectDescendantIds(c))
  }
  return ids
}

/** 在树中找节点 */
function findNodeInTree(nodes: KnowledgeNode[], id: string): KnowledgeNode | null {
  for (const n of nodes) {
    if (n.id === id) return n
    const found = findNodeInTree(n.children ?? [], id)
    if (found) return found
  }
  return null
}

/** 在树中查找节点路径标题 */
function findNodePathTitles(nodes: KnowledgeNode[], id: string, parentTitles: string[] = []): string[] | null {
  for (const n of nodes) {
    const nextTitles = [...parentTitles, n.title]
    if (n.id === id) return nextTitles
    const found = findNodePathTitles(n.children ?? [], id, nextTitles)
    if (found) return found
  }
  return null
}

function isVirtualKnowledgeNodeId(id: string | null | undefined): boolean {
  return String(id || '').startsWith('__virtual_root__')
}

// ── Store ─────────────────────────────────────────────────────────────────────

export type XingceLoadOptions = {
  /** 后台刷新，不显示全屏 loading */
  silent?: boolean
  /** 强制全屏 loading（手动 Cloud Load / 重试） */
  force?: boolean
}

export const useXingceStore = defineStore('xingce', () => {
  // ── 原始数据 ────────────────────────────────────────────────────────────────
  const errors = ref<ErrorEntry[]>([])
  const knowledgeNodes = ref<KnowledgeNode[]>([])
  const notesByType = ref<Record<string, unknown>>({})
  const noteImages = ref<Record<string, string>>({})
  const typeRules = ref<TypeRule[]>(cloneDefaultTypeRules())
  const dirTree = ref<DirTree>(cloneDefaultDirTree())

  // ── 加载状态 ────────────────────────────────────────────────────────────────
  const loading = ref(false)
  const saving = ref(false)
  const loadError = ref<string | null>(null)
  const lastSavedAt = ref<string | null>(null)
  /** Cloud Load 成功时间（与旧版「上次同步」对照） */
  const lastPulledAt = ref<string | null>(null)
  const currentUser = ref<{ id: string; username: string } | null>(null)

  /** 错题列表批量模式（对齐 legacy `batchMode`） */
  const batchMode = ref(false)
  const batchSelectedIds = ref<string[]>([])

  // ── 练习统计缓存 ─────────────────────────────────────────────────────────────
  const practiceSummaries = ref<Record<string, AttemptSummary | null>>({})
  let _summaryLoadTimer: ReturnType<typeof setTimeout> | null = null
  const _pendingSummaryIds = new Set<string>()

  // ── 练习面板状态 ─────────────────────────────────────────────────────────────
  const quizBadge = ref(0)          // 今日训练题数
  const reviewBadge = ref(0)        // 待复盘题数
  const retrainBadge = ref(0)       // 待复训题数
  const todayDone = ref(0)          // 今日已练
  const todayTotal = ref(0)         // 今日计划总数
  const practiceLoading = ref(false)

  /** 可参与「全量练习」的题量（未掌握类） */
  const eligibleFullPracticeCount = computed(() =>
    workspaceErrors.value.filter(e => e.status !== 'mastered' && e.masteryLevel !== 'mastered').length,
  )

  const workspaceErrors = computed(() => errors.value.filter(isWorkspaceErrorEntry))

  function isClaudeBankEntry(e: ErrorEntry): boolean {
    return !isWorkspaceErrorEntry(e)
  }

  const claudeBankEntries = computed(() => errors.value.filter(isClaudeBankEntry))

  // ── 筛选状态 ────────────────────────────────────────────────────────────────
  const activeType = ref<string | null>(null)
  /** 对齐 legacy `typeFilter` subtype / subSubtype（与知识节点 AND） */
  const activeSubtype = ref<string | null>(null)
  const activeSubSubtype = ref<string | null>(null)
  const activeNodeId = ref<string | null>(null)
  const statusFilter = ref<'all' | 'focus' | 'review' | 'mastered'>('all')
  const taskFilter = ref<'all' | 'diagnose' | 'review_ready' | 'retrain'>('all')
  const reasonFilter = ref<string | null>(null)
  const dateFrom = ref('')
  const dateTo = ref('')
  const searchQuery = ref('')

  /** 与 legacy `15-filters.js` errorSortBy / errorSortOrder 对齐 */
  const errorSortBy = ref<'created_at' | 'wrong_count'>('created_at')
  const errorSortOrder = ref<'asc' | 'desc'>('desc')

  // ── 知识树 UI 状态 ──────────────────────────────────────────────────────────
  const knowledgeExpandedIds = ref<Set<string>>(new Set())
  const knowledgeTreeSearch = ref('')
  const knowledgeFocusMode = ref(false)

  /** 待推送的 tombstone（对齐 legacy `recordOp(..._delete)`，避免服务端幽灵实体） */
  type PendingSyncDeleteOp =
    | 'error_delete'
    | 'knowledge_node_delete'
    | 'note_type_delete'
    | 'note_image_delete'
  const pendingSyncDeletes = ref<Map<string, { op_type: PendingSyncDeleteOp; entity_id: string }>>(new Map())

  function queueSyncDelete(opType: PendingSyncDeleteOp, entityId: string) {
    const eid = String(entityId || '').trim()
    if (!eid) return
    const next = new Map(pendingSyncDeletes.value)
    next.set(`${opType}:${eid}`, { op_type: opType, entity_id: eid })
    pendingSyncDeletes.value = next
  }

  // ── 计算属性 ────────────────────────────────────────────────────────────────
  const knowledgeTree = computed(() => buildTree(knowledgeNodes.value))

  /** 每个节点直接挂载的错题数（与旧版口径一致，含 mastered） */
  const errorCountByNode = computed(() => {
    const counts: Record<string, number> = {}
    const flat = knowledgeNodes.value
    const tree = knowledgeTree.value
    for (const e of workspaceErrors.value) {
      const rawId = resolveErrorKnowledgeNodeId(e, flat)
      if (!rawId) continue
      const displayId = mapToDisplayNodeId(rawId, tree) || rawId
      counts[displayId] = (counts[displayId] ?? 0) + 1
    }
    return counts
  })

  /** 每个节点（含所有子孙）的非掌握错题聚合数 */
  const errorCountByNodeAgg = computed(() => {
    const direct = errorCountByNode.value
    const agg: Record<string, number> = {}

    function walk(node: KnowledgeNode): number {
      const own = getNodeMergedIds(node).reduce((sum, id) => sum + (direct[id] ?? 0), 0)
      const childSum = (node.children ?? []).reduce((sum, c) => sum + walk(c), 0)
      agg[node.id] = own + childSum
      return agg[node.id]
    }

    knowledgeTree.value.forEach(root => walk(root))
    return agg
  })

  const knowledgeSearchTerms = computed(() =>
    String(knowledgeTreeSearch.value || '')
      .toLowerCase()
      .trim()
      .split(/\s+/)
      .filter(Boolean)
  )

  function hasKnowledgeSearch() {
    return knowledgeSearchTerms.value.length > 0
  }

  function getNodePathText(nodeId: string): string {
    if (!nodeId) return ''
    const titles = findNodePathTitles(knowledgeTree.value, nodeId) ?? []
    return titles.join(' ')
  }

  function isNodeSearchMatch(node: KnowledgeNode): boolean {
    const terms = knowledgeSearchTerms.value
    if (!terms.length) return false
    const text = `${node.title || ''} ${getNodePathText(node.id)}`.toLowerCase()
    return terms.every(term => text.includes(term))
  }

  function isNodeVisibleBySearch(node: KnowledgeNode): boolean {
    if (!hasKnowledgeSearch()) return true
    if (isNodeSearchMatch(node)) return true
    return (node.children ?? []).some(child => isNodeVisibleBySearch(child))
  }

  const visibleKnowledgeNodeCount = computed(() => {
    function walk(nodes: KnowledgeNode[]): number {
      return nodes.reduce((sum, node) => {
        if (!isNodeVisibleBySearch(node)) return sum
        return sum + 1 + walk(node.children ?? [])
      }, 0)
    }
    return walk(knowledgeTree.value)
  })

  /** 与旧版 `getFiltered` 搜索文本口径对齐（题目/选项/解析/知识路径/来源等） */
  function buildErrorSearchText(e: ErrorEntry): string {
    const rec = e as Record<string, unknown>
    const knowledgePath = e.noteNodeId ? getNodePathText(e.noteNodeId) : ''
    return [
      e.question,
      e.options,
      e.analysis,
      knowledgePath,
      e.type,
      e.subtype,
      e.subSubtype,
      e.errorReason,
      e.rootReason,
      e.tip,
      rec.srcYear,
      rec.srcProvince,
      rec.srcOrigin,
    ]
      .filter(v => v != null && String(v).trim() !== '')
      .map(v => String(v))
      .join(' ')
      .toLowerCase()
  }

  function nodeTitleById(id: string | null): string | null {
    if (!id) return null
    const n = findNodeInTree(knowledgeTree.value, id)
    return n?.title ? String(n.title) : null
  }

  /** 与 legacy `normalizeEntryKind` / `isErrorEntry` 对齐（清空题库时保留 Claude bank） */
  function normalizeWorkspaceEntryKind(raw: unknown, fallback: 'error' | 'claude_bank'): 'error' | 'claude_bank' {
    if (raw === 'claude_bank') return 'claude_bank'
    if (raw === 'error') return 'error'
    return fallback === 'claude_bank' ? 'claude_bank' : 'error'
  }

  function isWorkspaceErrorEntry(e: ErrorEntry): boolean {
    const rec = e as Record<string, unknown>
    return normalizeWorkspaceEntryKind(rec.entryKind, 'error') === 'error'
  }

  function toSortableTimestamp(raw: unknown): number {
    if (!raw) return 0
    const ts = Date.parse(String(raw))
    return Number.isFinite(ts) ? ts : 0
  }

  function getErrorCreatedTimestamp(e: ErrorEntry): number {
    return (
      toSortableTimestamp(e.createdAt)
      || toSortableTimestamp(e.addDate)
      || toSortableTimestamp(e.updatedAt)
      || 0
    )
  }

  function getErrorWrongCountForSort(e: ErrorEntry): number {
    const sum = practiceSummaries.value[e.id]
    const fromSum = Number(sum?.recentWrongCount ?? sum?.wrongCount ?? NaN)
    if (Number.isFinite(fromSum) && fromSum > 0) return fromSum
    const rec = e as Record<string, unknown>
    const direct = Number(rec.recentWrongCount ?? rec.wrongCount ?? 0)
    return Number.isFinite(direct) && direct > 0 ? direct : 0
  }

  /** 与 legacy `sortFilteredErrors` 一致（含 wrong_count 打破平局规则） */
  function sortFilteredErrorsList(list: ErrorEntry[]): ErrorEntry[] {
    const sortBy = errorSortBy.value
    const order = errorSortOrder.value
    const orderSign = order === 'asc' ? 1 : -1
    const decorated = list.map((item, index) => ({ item, index }))
    decorated.sort((a, b) => {
      let cmp = 0
      if (sortBy === 'wrong_count') {
        const aWrong = getErrorWrongCountForSort(a.item)
        const bWrong = getErrorWrongCountForSort(b.item)
        cmp = (aWrong - bWrong) * orderSign
        if (cmp !== 0) return cmp
        cmp = (getErrorCreatedTimestamp(a.item) - getErrorCreatedTimestamp(b.item)) * -1
        if (cmp !== 0) return cmp
      } else {
        cmp = (getErrorCreatedTimestamp(a.item) - getErrorCreatedTimestamp(b.item)) * orderSign
        if (cmp !== 0) return cmp
      }
      return a.index - b.index
    })
    return decorated.map(d => d.item)
  }

  function setErrorSortBy(next: string) {
    errorSortBy.value = String(next || '').trim() === 'wrong_count' ? 'wrong_count' : 'created_at'
    if (errorSortBy.value === 'wrong_count' && !errorSortOrder.value) {
      errorSortOrder.value = 'desc'
    }
  }

  function toggleErrorSortOrder(explicit?: 'asc' | 'desc') {
    if (explicit === 'asc' || explicit === 'desc') {
      errorSortOrder.value = explicit
    } else {
      errorSortOrder.value = errorSortOrder.value === 'desc' ? 'asc' : 'desc'
    }
  }

  /** 侧栏 / 头图共用的活跃筛选条（可点除） */
  const activeFilterCrumbs = computed(() => {
    const crumbs: { key: string; label: string }[] = []
    const nt = nodeTitleById(activeNodeId.value)
    if (nt) crumbs.push({ key: 'node', label: nt })
    if (activeType.value) {
      crumbs.push({ key: 'moduleType', label: `大类: ${activeType.value}` })
      if (activeSubtype.value) crumbs.push({ key: 'moduleSubtype', label: `二级: ${activeSubtype.value}` })
      if (activeSubSubtype.value) crumbs.push({ key: 'moduleSubSubtype', label: `三级: ${activeSubSubtype.value}` })
    }
    if (taskFilter.value !== 'all') {
      const tmap: Record<string, string> = {
        diagnose: '待判因',
        review_ready: '待复盘',
        retrain: '待复训',
      }
      crumbs.push({ key: 'task', label: tmap[taskFilter.value] ?? taskFilter.value })
    }
    if (statusFilter.value !== 'all') {
      const sm: Record<string, string> = { focus: '重点复习', review: '待复习', mastered: '已掌握' }
      crumbs.push({ key: 'status', label: sm[statusFilter.value] ?? statusFilter.value })
    }
    if (reasonFilter.value) {
      crumbs.push({ key: 'reason', label: `错因: ${reasonFilter.value}` })
    }
    if (dateFrom.value || dateTo.value) {
      crumbs.push({
        key: 'date',
        label: `${dateFrom.value || '…'} ~ ${dateTo.value || '…'}`,
      })
    }
    const sq = searchQuery.value.trim()
    if (sq) crumbs.push({ key: 'search', label: `"${sq}"` })
    return crumbs
  })

  const filteredErrors = computed(() => {
    let list = workspaceErrors.value

    // 任务阶段筛选（workflowStage）
    if (taskFilter.value !== 'all') {
      list = list.filter(e => {
        const stage = String(e.workflowStage ?? '')
        if (taskFilter.value === 'diagnose') return stage === 'captured' || stage === 'diagnosing'
        if (taskFilter.value === 'review_ready') return stage === 'review_ready'
        if (taskFilter.value === 'retrain') return stage === 'retrain_due'
        return true
      })
    }

    // 知识节点筛选（含子孙）— 与 legacy `getFiltered` 一致：可与题型筛选 AND
    if (activeNodeId.value) {
      const node = findNodeInTree(knowledgeTree.value, activeNodeId.value)
      const ids = node ? new Set(collectDescendantIds(node)) : new Set([activeNodeId.value])
      list = list.filter(e => e.noteNodeId != null && ids.has(e.noteNodeId))
    }
    if (activeType.value) {
      const t = activeType.value
      list = list.filter(e => e.type === t)
      if (activeSubtype.value) {
        const st = activeSubtype.value
        list = list.filter(e => String(e.subtype || '').trim() === st)
      }
      if (activeSubSubtype.value) {
        const s2 = activeSubSubtype.value
        list = list.filter(e => String(e.subSubtype || '').trim() === s2)
      }
    }

    if (statusFilter.value !== 'all') {
      list = list.filter(e => e.status === statusFilter.value)
    }

    // 错因筛选
    if (reasonFilter.value) {
      const r = reasonFilter.value
      list = list.filter(e => {
        const reason = String(e.rootReason ?? e.errorReason ?? '').trim()
        return reason === r
      })
    }

    // 日期范围（addDate 字段，格式 YYYY-MM-DD）
    if (dateFrom.value) {
      list = list.filter(e => e.addDate != null && String(e.addDate) >= dateFrom.value)
    }
    if (dateTo.value) {
      list = list.filter(e => e.addDate != null && String(e.addDate) <= dateTo.value)
    }

    if (searchQuery.value.trim()) {
      const terms = searchQuery.value.trim().toLowerCase().split(/\s+/).filter(Boolean)
      list = list.filter(e => {
        const text = buildErrorSearchText(e)
        return terms.every(t => text.includes(t))
      })
    }

    return sortFilteredErrorsList([...list])
  })

  /**
   * 「清空当前模块」作用域：对齐 legacy `36a-workspace-data-actions.js` → `resolveCurrentErrorScope`。
   * 注意：仅任务阶段筛选时 legacy 返回 null，不能只凭 taskFilter 清空。
   */
  function resolveClearModuleScope(): { label: string; ids: string[] } | null {
    if (activeNodeId.value) {
      const node = findNodeInTree(knowledgeTree.value, activeNodeId.value)
      const nodeIds = node ? new Set(collectDescendantIds(node)) : new Set([activeNodeId.value])
      const matched = workspaceErrors.value.filter(e => {
        const nid = String(e.noteNodeId || '')
        return !!nid && nodeIds.has(nid)
      })
      const title = nodeTitleById(activeNodeId.value) || '当前知识范围'
      return {
        label: `知识点「${title}」及其下级`,
        ids: matched.map(e => e.id),
      }
    }
    if (activeType.value) {
      let matched = workspaceErrors.value.filter(e => e.type === activeType.value)
      if (activeSubtype.value) {
        const st = activeSubtype.value
        matched = matched.filter(e => String(e.subtype || '').trim() === st)
      }
      if (activeSubSubtype.value) {
        const s2 = activeSubSubtype.value
        matched = matched.filter(e => String(e.subSubtype || '').trim() === s2)
      }
      const parts = [activeType.value, activeSubtype.value, activeSubSubtype.value].filter(Boolean)
      return {
        label: `题型「${parts.join(' › ')}」`,
        ids: matched.map(e => e.id),
      }
    }
    const sq = searchQuery.value.trim()
    if (
      statusFilter.value !== 'all' ||
      reasonFilter.value ||
      sq ||
      dateFrom.value ||
      dateTo.value
    ) {
      return {
        label: '当前筛选结果',
        ids: filteredErrors.value.map(e => e.id),
      }
    }
    return null
  }

  /** 与旧版 `renderStats(list)` 一致：基于当前可见列表 */
  const errorListStats = computed(() => {
    const list = filteredErrors.value
    let focus = 0
    let review = 0
    let mastered = 0
    for (const e of list) {
      if (e.status === 'focus') focus++
      else if (e.status === 'review') review++
      else if (e.status === 'mastered') mastered++
    }
    return { total: list.length, focus, review, mastered }
  })

  const errorListBreadcrumb = computed(() => {
    const crumbs = activeFilterCrumbs.value
    if (!crumbs.length) return '全部题目'
    return `全部 › ${crumbs.map(c => c.label).join(' › ')}`
  })

  /** 各任务阶段的错题数量（全量，不受其他筛选影响） */
  const taskCounts = computed(() => {
    const counts = { diagnose: 0, review_ready: 0, retrain: 0 }
    for (const e of workspaceErrors.value) {
      const stage = String(e.workflowStage ?? '')
      if (stage === 'captured' || stage === 'diagnosing') counts.diagnose++
      else if (stage === 'review_ready') counts.review_ready++
      else if (stage === 'retrain_due') counts.retrain++
    }
    return counts
  })

  /** 当前数据中出现的错因列表（含计数，降序） */
  const reasonOptions = computed(() => {
    const map = new Map<string, number>()
    for (const e of workspaceErrors.value) {
      const r = String(e.rootReason ?? e.errorReason ?? '').trim()
      if (r) map.set(r, (map.get(r) ?? 0) + 1)
    }
    return [...map.entries()]
      .sort((a, b) => b[1] - a[1])
      .map(([reason, count]) => ({ reason, count }))
  })

  const errorCountByType = computed(() => {
    const counts: Record<string, number> = {}
    for (const e of workspaceErrors.value) {
      if (e.status !== 'mastered') {
        counts[e.type] = (counts[e.type] ?? 0) + 1
      }
    }
    return counts
  })

  const totalCountByType = computed(() => {
    const counts: Record<string, number> = {}
    for (const e of workspaceErrors.value) {
      counts[e.type] = (counts[e.type] ?? 0) + 1
    }
    return counts
  })

  // ── Actions ──────────────────────────────────────────────────────────────────
  let _loadPromise: Promise<void> | null = null

  async function load(options?: XingceLoadOptions) {
    if (_loadPromise && !options?.force) {
      return _loadPromise
    }

    const run = async () => {
      const silent = options?.silent === true
      const force = options?.force === true
      const hasCache = Boolean(lastPulledAt.value)
      const showBlockingLoading = force || (!silent && !hasCache)

      if (showBlockingLoading) {
        loading.value = true
      }
      if (!silent) {
        loadError.value = null
      }

      try {
        const snapshot = await xingceApi.load()
        errors.value = snapshot.errors
        knowledgeNodes.value = snapshot.knowledgeNodes
        notesByType.value = snapshot.notesByType
        noteImages.value = snapshot.noteImages
        typeRules.value = snapshot.typeRules
        dirTree.value = snapshot.dirTree
        lastPulledAt.value = new Date().toISOString()
        loadError.value = null
      } catch (e) {
        const msg = e instanceof Error ? e.message : '加载失败'
        if (!silent || !hasCache) {
          loadError.value = msg
        }
      } finally {
        if (showBlockingLoading) {
          loading.value = false
        }
        if (!loadError.value) {
          loadKnowledgeExpandedState()
          restoreActiveNodeFromStorage()
        }
      }
    }

    _loadPromise = run().finally(() => {
      _loadPromise = null
    })
    return _loadPromise
  }

  let _saveTimer: ReturnType<typeof setTimeout> | null = null

  function scheduleSave() {
    if (_saveTimer) clearTimeout(_saveTimer)
    _saveTimer = setTimeout(() => flushSave(), 2000)
  }

  async function flushSave() {
    if (saving.value) return
    saving.value = true
    try {
      const tombstones = [...pendingSyncDeletes.value.values()].map(d => ({
        op_type: d.op_type,
        entity_id: d.entity_id,
        payload: {},
      }))
      const syncTs = new Date().toISOString()
      const noteTypeOps = Object.entries(notesByType.value).map(([key, value]) => ({
        op_type: 'note_type_upsert' as const,
        entity_id: key,
        payload: { key, value, updatedAt: syncTs },
      }))
      const noteImageOps = Object.entries(noteImages.value).map(([key, data]) => ({
        op_type: 'note_image_upsert' as const,
        entity_id: key,
        payload: { id: key, data, updatedAt: syncTs },
      }))
      const ops = [
        ...tombstones,
        ...errors.value.map(e => ({
          op_type: 'error_upsert' as const,
          entity_id: e.id,
          payload: e,
        })),
        ...knowledgeNodes.value.map(n => ({
          op_type: 'knowledge_node_upsert' as const,
          entity_id: n.id,
          payload: n,
        })),
        ...noteTypeOps,
        ...noteImageOps,
        {
          op_type: 'setting_upsert' as const,
          entity_id: 'type_rules',
          payload: { key: 'type_rules', value: typeRules.value, updatedAt: syncTs },
        },
        {
          op_type: 'setting_upsert' as const,
          entity_id: 'dir_tree',
          payload: { key: 'dir_tree', value: dirTree.value, updatedAt: syncTs },
        },
      ]
      await xingceApi.push(ops)
      pendingSyncDeletes.value = new Map()
      lastSavedAt.value = new Date().toISOString()
    } catch (e) {
      console.error('xingce save failed', e)
    } finally {
      saving.value = false
    }
  }

  function updateError(id: string, patch: Partial<ErrorEntry>) {
    const idx = errors.value.findIndex(e => e.id === id)
    if (idx === -1) return
    errors.value[idx] = { ...errors.value[idx], ...patch, updatedAt: new Date().toISOString() }
    scheduleSave()
  }

  function deleteError(id: string) {
    queueSyncDelete('error_delete', id)
    errors.value = errors.value.filter(e => e.id !== id)
    scheduleSave()
  }

  function updateKnowledgeNode(id: string, patch: Partial<KnowledgeNode>) {
    knowledgeNodes.value = knowledgeNodes.value.map(n =>
      n.id === id
        ? ({ ...n, ...patch, updatedAt: new Date().toISOString() } as KnowledgeNode)
        : n,
    )
    scheduleSave()
  }

  /** 对齐旧版知识点重命名：同级重名校验 */
  function renameKnowledgeNode(nodeId: string, newTitle: string) {
    const t = newTitle.trim()
    if (!t) {
      window.alert('标题不能为空')
      return
    }
    const node = knowledgeNodes.value.find(n => n.id === nodeId)
    if (!node) return
    if (t === node.title) return
    const siblings = knowledgeNodes.value.filter(n => n.parentId === node.parentId && n.id !== nodeId)
    if (siblings.some(s => s.title === t)) {
      if (!window.confirm(`同级下已存在「${t}」，仍要重命名吗？`)) return
    }
    updateKnowledgeNode(nodeId, { title: t })
  }

  function toggleBatchMode() {
    batchMode.value = !batchMode.value
    if (!batchMode.value) batchSelectedIds.value = []
  }

  function toggleBatchSelect(id: string) {
    const arr = [...batchSelectedIds.value]
    const i = arr.indexOf(id)
    if (i >= 0) arr.splice(i, 1)
    else arr.push(id)
    batchSelectedIds.value = arr
  }

  function batchApplyNoteNode(noteNodeId: string | null | undefined) {
    const ids = new Set(batchSelectedIds.value)
    if (!ids.size) return
    const nid = noteNodeId || undefined
    errors.value = errors.value.map(e =>
      ids.has(e.id)
        ? { ...e, noteNodeId: nid, updatedAt: new Date().toISOString() }
        : e,
    )
    scheduleSave()
  }

  function batchDeleteSelectedErrors() {
    const n = batchSelectedIds.value.length
    if (!n) return
    if (!confirm(`删除选中的 ${n} 题？不可撤销。`)) return
    const rm = new Set(batchSelectedIds.value)
    for (const id of rm) queueSyncDelete('error_delete', id)
    errors.value = errors.value.filter(e => !rm.has(e.id))
    batchSelectedIds.value = []
    batchMode.value = false
    scheduleSave()
  }

  /** 对齐 legacy `deleteKnowledgeNode`：扁平 knowledgeNodes + 校验下级与直属错题 */
  function deleteKnowledgeNode(nodeId: string) {
    const node = knowledgeNodes.value.find(n => n.id === nodeId)
    if (!node) return
    const childCount = knowledgeNodes.value.filter(n => n.parentId === nodeId).length
    const directErrors = errors.value.filter(e => e.noteNodeId === nodeId).length
    if (childCount > 0 || directErrors > 0) {
      window.alert(
        `不能直接删除「${node.title}」：还有 ${childCount} 个下级、${directErrors} 道直属题目。请先移动或清理后再删。`,
      )
      return
    }
    const rec = node as Record<string, unknown>
    const hasNote = String(rec.contentMd || rec.noteContent || '').trim()
    const noteFlag = hasNote ? '\n- 当前节点有笔记内容' : ''
    if (!window.confirm(`确认删除知识点「${node.title}」吗？${noteFlag}\n\n此操作不可撤销。`)) return
    const isRoot = !node.parentId
    if (isRoot) {
      if (
        !window.confirm(
          `你正在删除一级知识点「${node.title}」。\n\n这会影响整组知识树结构和挂载错题，请再次确认。`,
        )
      ) {
        return
      }
    }
    queueSyncDelete('knowledge_node_delete', nodeId)
    knowledgeNodes.value = knowledgeNodes.value.filter(n => n.id !== nodeId)
    if (knowledgeExpandedIds.value.has(nodeId)) {
      knowledgeExpandedIds.value.delete(nodeId)
      knowledgeExpandedIds.value = new Set(knowledgeExpandedIds.value)
      saveKnowledgeExpandedState()
    }
    if (activeNodeId.value === nodeId) clearActiveNodeId()
    scheduleSave()
  }

  function canMoveKnowledgeNode(nodeId: string): boolean {
    const node = knowledgeNodes.value.find(n => n.id === nodeId)
    if (!node) return false
    if (isVirtualKnowledgeNodeId(node.id)) return false
    const isRoot = !node.parentId
    if (!isRoot) return true
    return !FIXED_ROOT_ORDER.includes(String(node.title || ''))
  }

  function getKnowledgeMoveTargetOptions(nodeId: string): Array<{ id: string; label: string }> {
    const source = findNodeInTree(knowledgeTree.value, nodeId)
    if (!source) return []
    const blocked = new Set(collectDescendantIds(source))
    blocked.add(nodeId)
    const options: Array<{ id: string; label: string }> = []
    const walk = (nodes: KnowledgeNode[], trail: string[]) => {
      for (const n of nodes) {
        const nextTrail = [...trail, n.title]
        if (!blocked.has(n.id) && !isVirtualKnowledgeNodeId(n.id)) {
          options.push({ id: n.id, label: nextTrail.join(' > ') })
        }
        if (n.children?.length) walk(n.children, nextTrail)
      }
    }
    walk(knowledgeTree.value, [])
    return options
  }

  function moveKnowledgeNode(nodeId: string, targetParentId: string) {
    if (!canMoveKnowledgeNode(nodeId)) {
      window.alert('基础一级节点不支持移动')
      return false
    }
    const node = knowledgeNodes.value.find(n => n.id === nodeId)
    if (!node) return false
    if (!targetParentId || targetParentId === nodeId) return false
    if (isVirtualKnowledgeNodeId(targetParentId)) {
      window.alert('目标节点无效，请选择真实节点')
      return false
    }
    const sourceInTree = findNodeInTree(knowledgeTree.value, nodeId)
    if (!sourceInTree) return false
    const descendantIds = new Set(collectDescendantIds(sourceInTree))
    if (descendantIds.has(targetParentId)) {
      window.alert('不能移动到自己的下级节点')
      return false
    }
    const target = knowledgeNodes.value.find(n => n.id === targetParentId)
    if (!target) {
      window.alert('目标节点不存在')
      return false
    }
    const duplicate = knowledgeNodes.value.find(n =>
      n.id !== node.id &&
      n.parentId === targetParentId &&
      String(n.title || '').trim() === String(node.title || '').trim()
    )
    if (duplicate) {
      window.alert('目标父节点下已存在同名节点，请先重命名后再移动')
      return false
    }
    updateKnowledgeNode(nodeId, { parentId: targetParentId })
    expandKnowledgeNode(targetParentId)
    return true
  }

  /** 全局搜索：与错题列表筛选同为 AND 词匹配（沿用 buildErrorSearchText） */
  function globalSearchMatchError(e: ErrorEntry, terms: string[]): boolean {
    if (!terms.length) return false
    const text = buildErrorSearchText(e)
    return terms.every(t => text.includes(t))
  }

  function globalSearchMatchKnowledgeNode(n: KnowledgeNode, terms: string[]): boolean {
    if (!terms.length) return false
    const md = String(n.contentMd ?? n.noteContent ?? '')
    const path = getNodePathText(n.id)
    const blob = `${n.title} ${path} ${md}`.toLowerCase()
    return terms.every(t => blob.includes(t.toLowerCase()))
  }

  /** 对齐旧版 `setTaskFilter`：切换任务视角时清空其它筛选条件 */
  function setTaskFilter(mode: 'all' | 'diagnose' | 'review_ready' | 'retrain') {
    const key = String(mode || 'all')
    taskFilter.value =
      key === 'diagnose' || key === 'review_ready' || key === 'retrain'
        ? (key as typeof taskFilter.value)
        : 'all'
    statusFilter.value = 'all'
    activeType.value = null
    activeSubtype.value = null
    activeSubSubtype.value = null
    clearActiveNodeId()
    reasonFilter.value = null
    searchQuery.value = ''
    dateFrom.value = ''
    dateTo.value = ''
  }

  /** 对齐旧版 `setStatusFilter`：选中状态时退出任务视角并清空大类/知识节点 */
  function setStatusFilter(s: typeof statusFilter.value) {
    taskFilter.value = 'all'
    statusFilter.value = s
    activeType.value = null
    activeSubtype.value = null
    activeSubSubtype.value = null
    clearActiveNodeId()
  }

  /** 对齐旧版 `setReasonFilter`：切换错因时退出任务视角并清空知识节点 */
  function toggleReasonFilter(reason: string) {
    taskFilter.value = 'all'
    clearActiveNodeId()
    reasonFilter.value = reasonFilter.value === reason ? null : reason
  }

  /** 侧栏 breadcrumb 单项移除 */
  function removeFilterCrumb(key: string) {
    if (key === 'node') {
      clearActiveNodeId()
      return
    }
    if (key === 'task') {
      setTaskFilter('all')
      return
    }
    if (key === 'status') {
      setStatusFilter('all')
      return
    }
    if (key === 'reason') {
      reasonFilter.value = null
      return
    }
    if (key === 'date') {
      dateFrom.value = ''
      dateTo.value = ''
      return
    }
    if (key === 'search') {
      searchQuery.value = ''
      return
    }
    if (key === 'moduleType') {
      clearModuleFilters()
      return
    }
    if (key === 'moduleSubtype') {
      activeSubSubtype.value = null
      activeSubtype.value = null
      return
    }
    if (key === 'moduleSubSubtype') {
      activeSubSubtype.value = null
      return
    }
  }

  function clearModuleFilters() {
    activeType.value = null
    activeSubtype.value = null
    activeSubSubtype.value = null
  }

  function setActiveType(type: string | null) {
    taskFilter.value = 'all'
    clearActiveNodeId()
    activeType.value = type
    activeSubtype.value = null
    activeSubSubtype.value = null
  }

  function setActiveSubtype(subtype: string | null) {
    if (subtype != null && !activeType.value) return
    clearActiveNodeId()
    activeSubtype.value = subtype
    activeSubSubtype.value = null
  }

  function setActiveSubSubtype(subSubtype: string | null) {
    if (subSubtype != null && !activeSubtype.value) return
    clearActiveNodeId()
    activeSubSubtype.value = subSubtype
  }

  function saveActiveNodeId(nodeId: string | null) {
    try {
      if (nodeId) localStorage.setItem(ACTIVE_NODE_STORAGE_KEY, nodeId)
      else localStorage.removeItem(ACTIVE_NODE_STORAGE_KEY)
    } catch {
      // ignore storage quota / privacy errors
    }
  }

  function clearActiveNodeId() {
    activeNodeId.value = null
    saveActiveNodeId(null)
  }

  /** 数据加载后从 localStorage 还原选中节点，与旧版工作区行为一致 */
  function restoreActiveNodeFromStorage() {
    try {
      const raw = localStorage.getItem(ACTIVE_NODE_STORAGE_KEY)?.trim()
      if (raw && findNodeInTree(knowledgeTree.value, raw)) {
        activeNodeId.value = raw
        return
      }
    } catch {
      // ignore storage parse errors
    }
    const first = knowledgeTree.value[0]
    if (first?.id) {
      activeNodeId.value = first.id
      saveActiveNodeId(first.id)
    } else {
      activeNodeId.value = null
      saveActiveNodeId(null)
    }
  }

  /** 与 legacy `setCurrentKnowledgeNode`：点树节点时清空题型筛选 */
  function setActiveNode(nodeId: string | null) {
    if (nodeId) {
      taskFilter.value = 'all'
      clearModuleFilters()
    }
    activeNodeId.value = nodeId
    saveActiveNodeId(nodeId)
  }

  function toggleKnowledgeNode(id: string) {
    if (knowledgeExpandedIds.value.has(id)) {
      knowledgeExpandedIds.value.delete(id)
    } else {
      knowledgeExpandedIds.value.add(id)
    }
    // 触发响应式更新
    knowledgeExpandedIds.value = new Set(knowledgeExpandedIds.value)
    saveKnowledgeExpandedState()
  }

  function expandKnowledgeNode(id: string) {
    if (!knowledgeExpandedIds.value.has(id)) {
      knowledgeExpandedIds.value = new Set([...knowledgeExpandedIds.value, id])
      saveKnowledgeExpandedState()
    }
  }

  function loadKnowledgeExpandedState() {
    try {
      const raw = localStorage.getItem(KNOWLEDGE_EXPANDED_STORAGE_KEY)
      if (!raw) return
      const ids = JSON.parse(raw)
      if (!Array.isArray(ids)) return
      knowledgeExpandedIds.value = new Set(
        ids.map(v => String(v || '').trim()).filter(Boolean)
      )
    } catch {
      // ignore storage parse errors
    }
  }

  function saveKnowledgeExpandedState() {
    try {
      localStorage.setItem(
        KNOWLEDGE_EXPANDED_STORAGE_KEY,
        JSON.stringify([...knowledgeExpandedIds.value])
      )
    } catch {
      // ignore storage quota errors
    }
  }

  /** 加载练习面板数据（badge 计数、今日进度） */
  async function loadPracticePanel() {
    if (practiceLoading.value) return
    practiceLoading.value = true
    try {
      const [wb, daily] = await Promise.all([
        xingceApi.getWorkbench(12),
        xingceApi.getDaily(30),
      ])
      const dailyItems = (daily.items ?? []) as unknown[]
      const dueN = dailyItems.length
      quizBadge.value = dueN
      reviewBadge.value = Number((wb.reviewQueue ?? []).length || 0)
      retrainBadge.value = Number((wb.retrainQueue ?? []).length || 0)
      const done = daily.practicedTodayCount ?? 0
      todayDone.value = done
      todayTotal.value = done + dueN
    } catch {
      // 静默失败
    } finally {
      practiceLoading.value = false
    }
  }

  async function loadMe() {
    try {
      const r = await xingceApi.getMe()
      currentUser.value = r.authenticated && r.user ? r.user : null
    } catch {
      currentUser.value = null
    }
  }

  function clearErrorsByFilter(ids: string[]) {
    if (!ids.length) return
    const drop = new Set(ids)
    for (const id of drop) queueSyncDelete('error_delete', id)
    errors.value = errors.value.filter(e => !drop.has(e.id))
    scheduleSave()
  }

  function clearAllErrors() {
    const victims = errors.value.filter(e => isWorkspaceErrorEntry(e))
    for (const e of victims) queueSyncDelete('error_delete', e.id)
    errors.value = errors.value.filter(e => !isWorkspaceErrorEntry(e))
    scheduleSave()
  }

  function resetAllStudyFields() {
    errors.value = errors.value.map(e => ({
      ...e,
      status: 'focus' as const,
      masteryLevel: 'not_mastered',
      workflowStage: 'captured',
      updatedAt: new Date().toISOString(),
    }))
    scheduleSave()
  }

  function replaceWorkspaceSnapshot(nextErrors: ErrorEntry[], nextNodes: KnowledgeNode[]) {
    for (const key of Object.keys(notesByType.value)) {
      queueSyncDelete('note_type_delete', key)
    }
    for (const key of Object.keys(noteImages.value)) {
      queueSyncDelete('note_image_delete', key)
    }
    notesByType.value = {}
    noteImages.value = {}
    const prevE = new Set(errors.value.map(e => e.id))
    const prevN = new Set(knowledgeNodes.value.map(n => n.id))
    const nextE = new Set(nextErrors.map(e => e.id))
    const nextN = new Set(nextNodes.map(n => n.id))
    for (const id of prevE) {
      if (!nextE.has(id)) queueSyncDelete('error_delete', id)
    }
    for (const id of prevN) {
      if (!nextN.has(id)) queueSyncDelete('knowledge_node_delete', id)
    }
    errors.value = nextErrors
    knowledgeNodes.value = nextNodes
    scheduleSave()
  }

  /** 批量加载练习统计，只请求缓存中没有的 id，防抖 80ms */
  function queuePracticeSummaries(ids: string[]) {
    const missing = ids.filter(id => !Object.prototype.hasOwnProperty.call(practiceSummaries.value, id))
    if (!missing.length) return
    missing.forEach(id => _pendingSummaryIds.add(id))
    if (_summaryLoadTimer) return
    _summaryLoadTimer = setTimeout(async () => {
      _summaryLoadTimer = null
      const batch = [..._pendingSummaryIds]
      _pendingSummaryIds.clear()
      if (!batch.length) return
      try {
        const res = await xingceApi.getAttemptSummaries(batch)
        const next = { ...practiceSummaries.value }
        batch.forEach(id => { next[id] = res.items[id] ?? null })
        practiceSummaries.value = next
      } catch {
        // 静默失败，下次触发时重试
      }
    }, 80)
  }

  /** 清除练习摘要缓存（单题练习提交后需重拉，与旧版 `invalidatePracticeAttemptSummaries` 类似） */
  function invalidatePracticeSummaries(ids?: string[]) {
    if (!ids?.length) {
      practiceSummaries.value = {}
      return
    }
    const next = { ...practiceSummaries.value }
    for (const id of ids) {
      delete next[id]
    }
    practiceSummaries.value = next
  }

  /** 添加新错题并触发同步 */
  function addError(fields: Partial<ErrorEntry> & { question: string; type: string; subtype: string }) {
    const newEntry: ErrorEntry = {
      ...fields,
      id: crypto.randomUUID(),
      entryKind: 'error',
      addDate: new Date().toISOString().slice(0, 10),
      updatedAt: new Date().toISOString(),
      masteryLevel: fields.masteryLevel ?? 'not_mastered',
      status: fields.status ?? 'focus',
      workflowStage: fields.workflowStage ?? 'captured',
    }
    errors.value = [newEntry, ...errors.value]
    scheduleSave()
    return newEntry
  }

  function getKnowledgeNodeInTree(nodeId: string | null | undefined): KnowledgeNode | null {
    if (!nodeId) return null
    return findNodeInTree(knowledgeTree.value, nodeId)
  }

  function isTopLevelKnowledgeNode(node: KnowledgeNode | null | undefined): boolean {
    if (!node) return false
    return !node.parentId
  }

  function countErrorsForKnowledgeNode(nodeId: string, includeDescendants: boolean): number {
    if (!nodeId) return 0
    if (!includeDescendants) {
      return errors.value.filter(e => e.noteNodeId === nodeId).length
    }
    const node = findNodeInTree(knowledgeTree.value, nodeId)
    if (!node) return 0
    const ids = new Set(collectDescendantIds(node))
    ids.add(nodeId)
    return errors.value.filter(e => e.noteNodeId && ids.has(e.noteNodeId)).length
  }

  /** 对齐 legacy `collectNodeErrors`：当前筛选下节点及子孙挂载错题 */
  function collectErrorsForKnowledgeNode(node: KnowledgeNode | null): ErrorEntry[] {
    if (!node) return []
    const ids = new Set(collectDescendantIds(node))
    ids.add(node.id)
    return filteredErrors.value.filter(e => e.noteNodeId && ids.has(e.noteNodeId))
  }

  function createKnowledgeChildNode(parentId: string, title: string): KnowledgeNode | null {
    const parent = knowledgeNodes.value.find(n => n.id === parentId)
    if (!parent) return null
    const t = title.trim()
    if (!t) {
      window.alert('标题不能为空')
      return null
    }
    const dup = knowledgeNodes.value.find(
      n => n.parentId === parentId && String(n.title || '').trim() === t,
    )
    if (dup) {
      window.alert('同级已存在同名节点，请先重命名后再创建')
      return null
    }
    const level = Number(parent.level || 0) + 1
    const newNode: KnowledgeNode = {
      id: crypto.randomUUID(),
      parentId,
      title: t,
      level,
      contentMd: '',
      updatedAt: new Date().toISOString(),
    }
    knowledgeNodes.value = [...knowledgeNodes.value, newNode]
    expandKnowledgeNode(parentId)
    scheduleSave()
    return newNode
  }

  function clearActiveKnowledgeNote() {
    if (!activeNodeId.value) return
    const id = activeNodeId.value
    if (!confirm('清空当前知识点的笔记内容？此操作不可撤销。')) return
    if (Object.prototype.hasOwnProperty.call(notesByType.value, id)) {
      queueSyncDelete('note_type_delete', id)
      const nt = { ...notesByType.value }
      delete nt[id]
      notesByType.value = nt
    }
    const next = knowledgeNodes.value.map(n => {
      if (n.id !== id) return n
      const rec = { ...n } as Record<string, unknown>
      rec.contentMd = ''
      rec.noteContent = ''
      return rec as unknown as KnowledgeNode
    })
    knowledgeNodes.value = next
    scheduleSave()
  }

  function setTypeRules(rules: TypeRule[]) {
    typeRules.value = rules.map(r => ({
      keywords: [...r.keywords],
      type: r.type,
      subtype: r.subtype || '',
    }))
    scheduleSave()
  }

  function resetTypeRules() {
    setTypeRules(cloneDefaultTypeRules())
  }

  function setDirTree(tree: DirTree) {
    dirTree.value = JSON.parse(JSON.stringify(tree)) as DirTree
    scheduleSave()
  }

  function resetDirTree() {
    setDirTree(cloneDefaultDirTree())
  }

  function getDirSubs(type: string): string[] {
    const tree = dirTree.value[type]
    return tree ? Object.keys(tree) : []
  }

  function getDirSub2s(type: string, sub: string): string[] {
    const tree = dirTree.value[type]
    if (!tree || !sub) return []
    return tree[sub] ? [...tree[sub]] : []
  }

  function getSubtypeSuggestions(type: string): string[] {
    const fromDir = getDirSubs(type)
    const fromData = new Set(
      workspaceErrors.value.filter(e => e.type === type).map(e => String(e.subtype || '').trim()).filter(Boolean),
    )
    return [...new Set([...fromDir, ...fromData])].sort()
  }

  function getSubSubtypeSuggestions(type: string, subtype: string): string[] {
    const fromDir = getDirSub2s(type, subtype)
    const fromData = new Set(
      workspaceErrors.value
        .filter(e => e.type === type && String(e.subtype || '').trim() === subtype)
        .map(e => String(e.subSubtype || '').trim())
        .filter(Boolean),
    )
    return [...new Set([...fromDir, ...fromData])].sort()
  }

  function autoDetectType(text: string): { type?: string; subtype?: string } | null {
    const raw = String(text || '')
    if (raw.length < 5) return null
    for (const rule of typeRules.value) {
      for (const kw of rule.keywords) {
        if (kw && raw.includes(kw)) {
          return { type: rule.type, subtype: rule.subtype || undefined }
        }
      }
    }
    return null
  }

  function mergeClaudeImport(items: Record<string, unknown>[]): { added: number; updated: number } {
    const normalizeKey = (kind: string, q: string) => `${kind}::${String(q || '').trim().slice(0, 100)}`
    const questionMap = new Map<string, number>()
    const idMap = new Map<string, number>()
    errors.value.forEach((e, i) => {
      const kind = normalizeWorkspaceEntryKind((e as Record<string, unknown>).entryKind, 'error')
      questionMap.set(normalizeKey(kind, e.question || ''), i)
      idMap.set(e.id, i)
    })
    let added = 0
    let updated = 0
    const today = new Date().toISOString().slice(0, 10)
    for (const raw of items) {
      const id = String(raw.id || crypto.randomUUID())
      const imp: ErrorEntry = {
        ...(raw as ErrorEntry),
        id,
        entryKind: 'claude_bank',
        type: String(raw.type || '其他'),
        subtype: String(raw.subtype || '未分类'),
        subSubtype: String(raw.subSubtype || '').trim() || undefined,
        question: String(raw.question || ''),
        status: (raw.status as ErrorEntry['status']) || 'focus',
        masteryLevel: (raw.masteryLevel as ErrorEntry['masteryLevel']) || 'not_mastered',
        addDate: String(raw.addDate || today),
        updatedAt: new Date().toISOString(),
      }
      const k = normalizeKey('claude_bank', String(imp.question || ''))
      const idx = idMap.has(id) ? idMap.get(id)! : questionMap.get(k)
      if (idx !== undefined) {
        const old = errors.value[idx]!
        errors.value[idx] = {
          ...old,
          ...imp,
          id: old.id,
          entryKind: 'claude_bank',
          addDate: old.addDate || imp.addDate,
        }
        updated++
      } else {
        errors.value.push(imp)
        const newIdx = errors.value.length - 1
        questionMap.set(k, newIdx)
        idMap.set(imp.id, newIdx)
        added++
      }
    }
    scheduleSave()
    return { added, updated }
  }

  function convertClaudeBankToError(id: string) {
    const idx = errors.value.findIndex(e => e.id === id)
    if (idx === -1) return
    const item = errors.value[idx]!
    if (!isClaudeBankEntry(item)) return
    errors.value[idx] = {
      ...item,
      entryKind: 'error',
      status: item.status || 'focus',
      masteryLevel: item.masteryLevel || 'not_mastered',
      addDate: item.addDate || new Date().toISOString().slice(0, 10),
      updatedAt: new Date().toISOString(),
    }
    scheduleSave()
  }

  function getErrorGroupingPathTitles(e: ErrorEntry): string[] {
    if (e.noteNodeId) {
      const titles = findNodePathTitles(knowledgeTree.value, e.noteNodeId)
      if (titles?.length) return titles
    }
    return [e.type || '其他', e.subtype || '未分类', e.subSubtype || '未细分'].filter(Boolean)
  }

  function clearFilters() {
    activeType.value = null
    activeSubtype.value = null
    activeSubSubtype.value = null
    clearActiveNodeId()
    statusFilter.value = 'all'
    taskFilter.value = 'all'
    reasonFilter.value = null
    dateFrom.value = ''
    dateTo.value = ''
    searchQuery.value = ''
  }

  return {
    // 数据
    errors,
    knowledgeNodes,
    notesByType,
    noteImages,
    typeRules,
    dirTree,
    workspaceErrors,
    claudeBankEntries,
    // 加载状态
    loading,
    saving,
    loadError,
    lastSavedAt,
    lastPulledAt,
    currentUser,
    batchMode,
    batchSelectedIds,
    // 筛选
    activeType,
    activeSubtype,
    activeSubSubtype,
    activeNodeId,
    statusFilter,
    taskFilter,
    reasonFilter,
    dateFrom,
    dateTo,
    searchQuery,
    errorSortBy,
    errorSortOrder,
    setErrorSortBy,
    toggleErrorSortOrder,
    // 知识树 UI
    knowledgeExpandedIds,
    knowledgeTreeSearch,
    knowledgeFocusMode,
    knowledgeSearchTerms,
    visibleKnowledgeNodeCount,
    // 练习统计
    practiceSummaries,
    queuePracticeSummaries,
    invalidatePracticeSummaries,
    // 练习面板
    quizBadge,
    reviewBadge,
    retrainBadge,
    todayDone,
    todayTotal,
    practiceLoading,
    loadPracticePanel,
    loadMe,
    eligibleFullPracticeCount,
    resolveClearModuleScope,
    clearErrorsByFilter,
    clearAllErrors,
    resetAllStudyFields,
    replaceWorkspaceSnapshot,
    // 计算
    knowledgeTree,
    filteredErrors,
    errorListStats,
    errorListBreadcrumb,
    errorCountByType,
    totalCountByType,
    errorCountByNode,
    errorCountByNodeAgg,
    taskCounts,
    reasonOptions,
    activeFilterCrumbs,
    // 动作
    load,
    flushSave,
    updateError,
    deleteError,
    updateKnowledgeNode,
    renameKnowledgeNode,
    canMoveKnowledgeNode,
    getKnowledgeMoveTargetOptions,
    moveKnowledgeNode,
    deleteKnowledgeNode,
    globalSearchMatchError,
    globalSearchMatchKnowledgeNode,
    toggleBatchMode,
    toggleBatchSelect,
    batchApplyNoteNode,
    batchDeleteSelectedErrors,
    setActiveType,
    setActiveSubtype,
    setActiveSubSubtype,
    clearModuleFilters,
    setActiveNode,
    toggleKnowledgeNode,
    expandKnowledgeNode,
    hasKnowledgeSearch,
    getNodePathText,
    getKnowledgeNodeInTree,
    isTopLevelKnowledgeNode,
    countErrorsForKnowledgeNode,
    collectErrorsForKnowledgeNode,
    createKnowledgeChildNode,
    isNodeSearchMatch,
    isNodeVisibleBySearch,
    loadKnowledgeExpandedState,
    saveKnowledgeExpandedState,
    addError,
    clearActiveKnowledgeNote,
    getErrorGroupingPathTitles,
    clearFilters,
    setTaskFilter,
    setStatusFilter,
    toggleReasonFilter,
    removeFilterCrumb,
    setTypeRules,
    resetTypeRules,
    setDirTree,
    resetDirTree,
    getDirSubs,
    getDirSub2s,
    getSubtypeSuggestions,
    getSubSubtypeSuggestions,
    autoDetectType,
    mergeClaudeImport,
    convertClaudeBankToError,
    isClaudeBankEntry,
  }
})
