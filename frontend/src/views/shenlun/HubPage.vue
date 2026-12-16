<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import IssueStatsBar from '@/components/shenlun/IssueStatsBar.vue'
import IssueTagChip from '@/components/shenlun/IssueTagChip.vue'
import { shenlunApi, type IssueStats, type ShenlunCustomNode, type SourceSummary } from '@/api/shenlun'
import {
  SL_TREE,
  collectCustomChildIds,
  isNoteOnlyNode,
  mergeTreeWithChildren,
  shenlunNodeTitleFromTree,
  routeQueryToNodeId,
  nodeIdToRouteQuery,
  SL_UNCATEGORIZED_ROUTE,
  type ShenlunTreeNode,
} from '@/data/shenlunTree'
import { savePortalLastModule } from '@/lib/portalPrefs'
import {
  clearNoteDirty,
  countDirtyNotes,
  formatCacheTime,
  listDirtyNoteIds,
  readCacheMeta,
  readIssueStatsCache,
  readKnowledgeTreeCache,
  readNoteLocal,
  readSourcesCache,
  writeCacheMeta,
  writeIssueStatsCache,
  writeKnowledgeTreeCache,
  writeSourcesCache,
} from '@/lib/shenlunLocalCache'

const route = useRoute()
const router = useRouter()

const selectedNodeId = computed(() => routeQueryToNodeId(route.query.node))

const customNodes = ref<ShenlunCustomNode[]>([])
const knowledgeTree = computed(() => mergeTreeWithChildren(customNodes.value))
const customChildIds = computed(() => collectCustomChildIds(customNodes.value))
const isNoteOnlySelected = computed(() =>
  isNoteOnlyNode(selectedNodeId.value, customChildIds.value),
)
const selectedNodeTitle = computed(() =>
  shenlunNodeTitleFromTree(selectedNodeId.value, knowledgeTree.value),
)

const treeActionBusy = ref(false)

const syncBusy = ref(false)
const lastSyncAt = ref<string | null>(readCacheMeta().lastManualSyncAt)
const dirtyNoteCount = ref(countDirtyNotes())

function refreshDirtyCount() {
  dirtyNoteCount.value = countDirtyNotes()
}

function hydrateKnowledgeTreeFromCache() {
  const cached = readKnowledgeTreeCache()
  if (cached?.custom_nodes) customNodes.value = cached.custom_nodes
}

async function createChildNode(parentId: string) {
  const raw = window.prompt('新建子节点名称（仅 Markdown 笔记）')
  if (raw === null) return
  const title = raw.trim()
  if (!title) return
  treeActionBusy.value = true
  try {
    const created = await shenlunApi.createKnowledgeNode(parentId, title)
    customNodes.value = [...customNodes.value, created]
    writeKnowledgeTreeCache(customNodes.value)
    expanded.value = new Set([...expanded.value, parentId])
  } catch (e) {
    alert((e as Error).message || '创建失败')
  } finally {
    treeActionBusy.value = false
  }
}

async function renameChildNode(nodeId: string, currentTitle: string) {
  const raw = window.prompt('重命名子节点', currentTitle)
  if (raw === null) return
  const title = raw.trim()
  if (!title || title === currentTitle) return
  treeActionBusy.value = true
  try {
    await shenlunApi.patchKnowledgeNode(nodeId, title)
    customNodes.value = customNodes.value.map((n) =>
      n.id === nodeId ? { ...n, title } : n,
    )
    writeKnowledgeTreeCache(customNodes.value)
  } catch (e) {
    alert((e as Error).message || '重命名失败')
  } finally {
    treeActionBusy.value = false
  }
}

async function deleteChildNode(nodeId: string, title: string) {
  const ok = window.confirm(`确定删除子节点「${title}」？笔记内容将一并删除。`)
  if (!ok) return
  treeActionBusy.value = true
  try {
    await shenlunApi.deleteKnowledgeNode(nodeId)
    if (selectedNodeId.value === nodeId) {
      const parent = customNodes.value.find((n) => n.id === nodeId)?.parent_id
      if (parent) pickNode(parent)
      else pickUncategorized()
    }
    customNodes.value = customNodes.value.filter((n) => n.id !== nodeId)
    writeKnowledgeTreeCache(customNodes.value)
    clearNoteDirty(nodeId)
    refreshDirtyCount()
  } catch (e) {
    alert((e as Error).message || '删除失败')
  } finally {
    treeActionBusy.value = false
  }
}

const items = ref<SourceSummary[]>([])
const listLoading = ref(false)
const listError = ref<string | null>(null)
const searchQuery = ref('')
const deletingId = ref<string | null>(null)

// 「编辑题目」弹窗状态
const editingRow = ref<SourceSummary | null>(null)
const editQuestion = ref('')
const editMaterial = ref('')
const editYear = ref('')
const editProvince = ref('')
const editSuiteType = ref('')
const editSaving = ref(false)
const editError = ref<string | null>(null)

function openEditSource(row: SourceSummary, ev: Event) {
  ev.stopPropagation()
  editingRow.value = row
  editQuestion.value = row.question_text_raw ?? ''
  editMaterial.value = row.material_text_raw ?? ''
  editYear.value = row.paper_year ?? ''
  editProvince.value = row.paper_province ?? ''
  editSuiteType.value = row.paper_suite_type ?? ''
  editError.value = null
}

function closeEditSource() {
  if (editSaving.value) return
  editingRow.value = null
  editError.value = null
}

async function saveEditSource() {
  const row = editingRow.value
  if (!row || editSaving.value) return
  if (!editQuestion.value.trim() && !editMaterial.value.trim()) {
    editError.value = '题干与材料不能同时为空'
    return
  }
  editSaving.value = true
  editError.value = null
  try {
    await shenlunApi.patchSource(row.id, {
      question_text_raw: editQuestion.value,
      material_text_raw: editMaterial.value,
      paper_year: editYear.value,
      paper_province: editProvince.value,
      paper_suite_type: editSuiteType.value,
    })
    editingRow.value = null
    await loadTopicList(selectedNodeId.value)
  } catch (e) {
    editError.value = (e as Error).message || '保存失败'
  } finally {
    editSaving.value = false
  }
}

const topicListFilter = ref<'all' | 'reviewed' | 'has_issues'>('all')
const issueStats = ref<IssueStats | null>(null)
const topicIssueTagFilter = ref('')

const syncStatusHint = computed(() => {
  if (syncBusy.value) return '正在与云端同步…'
  const parts: string[] = ['题目自动同步']
  const synced = formatCacheTime(lastSyncAt.value)
  if (synced) parts.push(`上次全量同步 ${synced}`)
  if (dirtyNoteCount.value > 0) parts.push(`${dirtyNoteCount.value} 篇笔记待上传`)
  return parts.join(' · ')
})

async function manualSync() {
  if (syncBusy.value) return
  syncBusy.value = true
  listError.value = null
  const nodeId = selectedNodeId.value
  try {
    for (const nid of listDirtyNoteIds()) {
      const md = readNoteLocal(nid)
      await shenlunApi.putHubNote(nid, md)
      clearNoteDirty(nid)
    }
    refreshDirtyCount()

    const treeRes = await shenlunApi.getKnowledgeTree()
    customNodes.value = treeRes.custom_nodes ?? []
    writeKnowledgeTreeCache(customNodes.value)

    const [sourcesRes, statsRes] = await Promise.all([
      shenlunApi.listSources(nodeId, ''),
      shenlunApi.getIssueStats(nodeId),
    ])
    writeSourcesCache(nodeId, sourcesRes.items)
    writeIssueStatsCache(nodeId, statsRes)
    items.value = sourcesRes.items
    issueStats.value = statsRes

    const now = new Date().toISOString()
    writeCacheMeta({ lastManualSyncAt: now })
    lastSyncAt.value = now
  } catch (e) {
    listError.value = (e as Error).message
  } finally {
    syncBusy.value = false
  }
}

onMounted(async () => {
  savePortalLastModule('shenlun')
  hydrateKnowledgeTreeFromCache()
  refreshDirtyCount()
  try {
    const treeRes = await shenlunApi.getKnowledgeTree()
    customNodes.value = treeRes.custom_nodes ?? []
    writeKnowledgeTreeCache(customNodes.value)
  } catch {
    /* 保留本地知识树缓存 */
  }
})

const copyBlinkId = ref<string | null>(null)

function sourceCopyPack(row: SourceSummary): string {
  const material = row.material_text_raw?.trim?.() ?? ''
  const question = row.question_text_raw?.trim?.() ?? ''
  const mBlock = material || '（暂无材料正文）'
  const qBlock = question || '（暂无题干）'
  return `【材料】\n${mBlock}\n\n【题目】\n${qBlock}`
}

async function copySourceProblem(row: SourceSummary, ev?: Event) {
  ev?.preventDefault()
  ev?.stopPropagation()
  const text = sourceCopyPack(row)
  try {
    await navigator.clipboard.writeText(text)
    copyBlinkId.value = row.id
    setTimeout(() => {
      if (copyBlinkId.value === row.id) copyBlinkId.value = null
    }, 1600)
  } catch {
    window.prompt('可复制以下内容（Ctrl+C）：', text)
  }
}

function onTopicTagClick(tag: string, _sourceId: string, ev: Event) {
  ev.preventDefault()
  ev.stopPropagation()
  topicIssueTagFilter.value = topicIssueTagFilter.value === tag ? '' : tag
}

function onStatsTagUpdate(tag: string) {
  topicIssueTagFilter.value = tag
}

function onStatsViewAll() {
  topicListFilter.value = 'has_issues'
}

const expanded = ref<Set<string>>(
  new Set(SL_TREE.map((n) => n.id)),
)

function hasChildren(n: ShenlunTreeNode): boolean {
  return (n.children?.length ?? 0) > 0
}

function applyListFromCache(nodeId: string) {
  const sourcesCached = readSourcesCache(nodeId)
  items.value = sourcesCached?.items ?? []
  const statsCached = readIssueStatsCache(nodeId)
  issueStats.value = statsCached?.stats ?? null
}

async function refreshListFromServer(nodeId: string) {
  const [sourcesRes, statsRes] = await Promise.all([
    shenlunApi.listSources(nodeId, ''),
    shenlunApi.getIssueStats(nodeId).catch(() => null),
  ])
  writeSourcesCache(nodeId, sourcesRes.items)
  items.value = sourcesRes.items
  if (statsRes) {
    writeIssueStatsCache(nodeId, statsRes)
    issueStats.value = statsRes
  }
}

let listLoadSeq = 0

async function loadTopicList(nodeId: string) {
  applyListFromCache(nodeId)
  const seq = ++listLoadSeq
  listLoading.value = true
  listError.value = null
  try {
    await refreshListFromServer(nodeId)
  } catch (e) {
    if (seq === listLoadSeq) {
      listError.value = (e as Error).message
      if (!items.value.length) applyListFromCache(nodeId)
    }
  } finally {
    if (seq === listLoadSeq) listLoading.value = false
  }
}

const filteredItems = computed(() => {
  let rows = items.value
  const needle = searchQuery.value.trim().toLowerCase()
  if (needle) {
    rows = rows.filter((r) => {
      const q = (r.question_text_raw ?? '').toLowerCase()
      const m = (r.material_text_raw ?? '').toLowerCase()
      const meta = [r.paper_year, r.paper_province, r.paper_suite_type]
        .join(' ')
        .toLowerCase()
      return q.includes(needle) || m.includes(needle) || meta.includes(needle)
    })
  }
  if (topicListFilter.value === 'reviewed') {
    rows = rows.filter((r) => (r.cc_success_count ?? 0) > 0 || r.latest_cc_status === 'success')
  } else if (topicListFilter.value === 'has_issues') {
    rows = rows.filter((r) => (r.latest_issue_tags?.length ?? 0) > 0)
  }
  if (topicIssueTagFilter.value) {
    rows = rows.filter((r) => r.latest_issue_tags?.includes(topicIssueTagFilter.value))
  }
  return rows
})

watch(
  () => [route.name, selectedNodeId.value, route.query.saved] as const,
  async ([name, nodeId, saved]) => {
    if (name !== 'ShenlunHub') return
    if (saved === '1') {
      await loadTopicList(nodeId)
      const q = { ...route.query }
      delete q.saved
      void router.replace({ name: 'ShenlunHub', query: q })
      return
    }
    void loadTopicList(nodeId)
  },
  { immediate: true },
)

function paperMetaLine(row: SourceSummary): string {
  const ys = [row.paper_year, row.paper_province, row.paper_suite_type]
    .map((s) => (s ?? '').trim())
    .filter(Boolean)
  return ys.join(' · ') || ''
}

async function confirmDelete(row: SourceSummary, ev: Event) {
  ev.stopPropagation()
  const ok = window.confirm(
    `确定删除这条题目记录？删除后不可恢复。\n「${previewRowForConfirm(row)}」`,
  )
  if (!ok) return
  deletingId.value = row.id
  try {
    await shenlunApi.deleteSource(row.id)
    await loadTopicList(selectedNodeId.value)
  } catch {
    alert('删除失败')
  } finally {
    deletingId.value = null
  }
}

function toggleExpand(id: string) {
  const next = new Set(expanded.value)
  if (next.has(id)) next.delete(id)
  else next.add(id)
  expanded.value = next
}

function pickUncategorized() {
  void router.replace({ name: 'ShenlunHub', query: { node: SL_UNCATEGORIZED_ROUTE } })
}

function pickNode(id: string) {
  void router.replace({ name: 'ShenlunHub', query: { node: nodeIdToRouteQuery(id) } })
}

function goNewPractice() {
  void router.push({
    name: 'ShenlunWorkbench',
    query: { node: nodeIdToRouteQuery(selectedNodeId.value) },
  })
}

function openSource(row: SourceSummary) {
  void router.push({
    name: 'ShenlunSourceDetail',
    params: { sourceId: row.id },
    query: {
      node: nodeIdToRouteQuery(row.node_id || selectedNodeId.value),
    },
  })
}

function collapseLine(s: string): string {
  return s.trim().replace(/\s+/g, ' ')
}

/** 题干优先；题干为空则展示材料（避免「明明材料命中却只能看到无题干」） */
function previewRowLead(row: SourceSummary): string {
  const q = collapseLine(row.question_text_raw ?? '')
  if (q) return q.length > 96 ? `${q.slice(0, 96)}…` : q

  const rawMat = row.material_text_raw ?? ''
  const mat = collapseLine(rawMat)
  if (!mat) return '（无题干）'

  const needleRaw = collapseLine(searchQuery.value)
  if (needleRaw.length > 0) {
    const li = rawMat.toLowerCase().indexOf(needleRaw.toLowerCase())
    if (li !== -1) {
      const start = Math.max(0, li - 28)
      const end = Math.min(rawMat.length, li + needleRaw.length + 64)
      const frag = collapseLine(rawMat.slice(start, end))
      return `[材料命中] ${start ? '…' : ''}${frag}${end < rawMat.length ? '…' : ''}`
    }
  }
  const excerpt = mat.length > 92 ? `${mat.slice(0, 92)}…` : mat
  return `[材料预览] ${excerpt}`
}

function previewRowForConfirm(row: SourceSummary): string {
  const q = collapseLine(row.question_text_raw ?? '')
  if (q) return q.length > 120 ? `${q.slice(0, 120)}…` : q
  const mat = collapseLine(row.material_text_raw ?? '')
  if (mat) return mat.length > 120 ? `${mat.slice(0, 120)}…` : mat
  return '（无题干）'
}

function statusLabel(row: SourceSummary): string {
  const latest = row.latest_cc_status
  const okN = row.cc_success_count ?? 0
  const ac = row.attempt_count ?? 0
  if (latest === 'success') {
    return ac > 1 ? `已复盘 · ${ac} 轮练习` : '已复盘'
  }
  if (okN > 0) {
    return `本轮进行中 · 已成功复盘 ${okN} 次`
  }
  if (row.status === 'raw_draft') return '草稿'
  if (row.status === 'formatted') return '提炼中'
  if (row.status === 'extracted') return '已提炼'
  if (row.status === 'cc_done') return '已复盘'
  return row.status
}
</script>

<template>
  <div class="hub-page">
    <header class="hub-header">
      <div>
        <h1 class="hub-title">申论工作台</h1>
        <p class="hub-sub">题目自动与云端同步，无需手动点「同步」才能查看。</p>
        <p class="hub-sync-hint">{{ syncStatusHint }}</p>
      </div>
      <nav class="hub-nav hub-nav-wrap">
        <button
          type="button"
          class="btn btn-sync"
          :disabled="syncBusy"
          @click="manualSync"
        >
          {{ syncBusy ? '同步中…' : '同步' }}
        </button>
        <a href="/?portal=1" class="hub-module-hero-btn">
          <span class="hmh-main">模块首页</span>
          <span class="hmh-sub">门户切换</span>
        </a>
        <a href="/" class="hub-link hub-link-accent">行测工作台</a>
      </nav>
    </header>

    <div class="hub-shell">
      <aside class="hub-side">
        <div class="hub-side-head">
          <h2>申论知识树</h2>
        </div>
        <button
          type="button"
          class="hub-uncat"
          :class="{ active: selectedNodeId === '' }"
          @click="pickUncategorized"
        >
          未分类
        </button>

        <div class="hub-tree">
          <p v-if="syncBusy" class="hub-tree-muted">同步中…</p>
          <template v-for="n in knowledgeTree" :key="n.id">
            <div class="hub-tree-node">
              <div class="hub-tree-row">
                <button
                  v-if="hasChildren(n)"
                  type="button"
                  class="hub-tree-chevron"
                  @click="toggleExpand(n.id)"
                >
                  {{ expanded.has(n.id) ? '▾' : '▸' }}
                </button>
                <span v-else class="hub-tree-chevron hub-tree-chevron--ghost" />
                <button
                  type="button"
                  class="hub-tree-label hub-tree-label--leaf"
                  :class="{ active: selectedNodeId === n.id }"
                  @click="pickNode(n.id)"
                >
                  {{ n.title }}
                </button>
                <button
                  type="button"
                  class="hub-tree-add"
                  title="新建子节点（仅笔记）"
                  :disabled="treeActionBusy"
                  @click.stop="createChildNode(n.id)"
                >
                  +
                </button>
              </div>

              <div v-if="hasChildren(n) && expanded.has(n.id)" class="hub-tree-children">
                <div v-for="c in n.children" :key="c.id" class="hub-tree-row hub-tree-row--child">
                  <span class="hub-tree-chevron hub-tree-chevron--ghost" />
                  <button
                    type="button"
                    class="hub-tree-label hub-tree-label--leaf"
                    :class="{ active: selectedNodeId === c.id }"
                    @click="pickNode(c.id)"
                  >
                    {{ c.title }}
                  </button>
                  <div class="hub-tree-child-actions">
                    <button
                      type="button"
                      class="hub-tree-action"
                      title="重命名"
                      :disabled="treeActionBusy"
                      @click.stop="renameChildNode(c.id, c.title)"
                    >
                      改
                    </button>
                    <button
                      type="button"
                      class="hub-tree-action hub-tree-action--danger"
                      title="删除"
                      :disabled="treeActionBusy"
                      @click.stop="deleteChildNode(c.id, c.title)"
                    >
                      删
                    </button>
                  </div>
                </div>
              </div>
            </div>
          </template>
        </div>
      </aside>

      <main class="hub-main">
        <div class="hub-main-head">
          <div>
            <h2>当前节点</h2>
            <p class="hub-node-path">{{ selectedNodeTitle }}</p>
          </div>
          <button
            v-if="!isNoteOnlySelected"
            type="button"
            class="btn btn-primary"
            @click="goNewPractice"
          >
            新建练习
          </button>
        </div>

        <p v-if="isNoteOnlySelected" class="hub-note-only-hint">
          本子节点仅用于 Markdown 笔记，当前页面仅展示题目列表。
        </p>

        <template v-if="!isNoteOnlySelected">
          <IssueStatsBar
            :stats="issueStats"
            :node-title="selectedNodeTitle"
            :active-tag="topicIssueTagFilter"
            :loading="listLoading || syncBusy"
            @update:active-tag="onStatsTagUpdate"
            @view-all="onStatsViewAll"
          />
          <div class="hub-toolbar">
            <input
              v-model="searchQuery"
              type="search"
              class="hub-search"
              placeholder="搜索题干、材料或套卷信息…"
              enterkeyhint="search"
            />
            <select v-model="topicListFilter" class="hub-filter-select">
              <option value="all">全部题目</option>
              <option value="reviewed">已复盘</option>
              <option value="has_issues">含弱点标签</option>
            </select>
          </div>
          <p v-if="listLoading && !items.length" class="hub-muted">正在加载题目…</p>
          <p v-else-if="syncBusy" class="hub-muted">正在同步云端数据…</p>
          <p v-else-if="listError" class="hub-error">加载失败：{{ listError }}</p>
          <ul v-else class="hub-list">
            <li v-if="!filteredItems.length" class="hub-empty">
              {{
                items.length && filteredItems.length !== items.length
                  ? '没有符合筛选条件的题目。'
                  : '该知识点下还没有题目，可点击「新建练习」录入。'
              }}
            </li>
            <li v-for="row in filteredItems" :key="row.id" class="hub-row" @click="openSource(row)">
              <div class="hub-row-main">
                <span class="hub-row-title">{{ previewRowLead(row) }}</span>
                <span class="hub-row-meta">
                  <template v-if="paperMetaLine(row)">{{ paperMetaLine(row) }} · </template>
                  {{ statusLabel(row) }} · {{ row.attempt_count }} 次练习 ·
                  {{ new Date(row.updated_at).toLocaleString('zh-CN', { hour12: false }) }}
                </span>
                <div v-if="row.latest_issue_tags?.length" class="hub-row-tags" @click.stop>
                  <IssueTagChip
                    v-for="tag in row.latest_issue_tags.slice(0, 2)"
                    :key="tag"
                    :tag="tag"
                    size="sm"
                    @click="onTopicTagClick(tag, row.id, $event)"
                  />
                  <span v-if="row.latest_issue_tags.length > 2" class="hub-row-tags-more">
                    +{{ row.latest_issue_tags.length - 2 }}
                  </span>
                </div>
              </div>
              <div class="hub-row-actions">
                <button
                  type="button"
                  class="hub-row-del"
                  :disabled="deletingId === row.id"
                  @click.stop="confirmDelete(row, $event)"
                >
                  {{ deletingId === row.id ? '…' : '删除' }}
                </button>
                <button
                  type="button"
                  class="hub-row-copy"
                  @click.stop="copySourceProblem(row, $event)"
                >
                  {{ copyBlinkId === row.id ? '已复制' : '复制题目' }}
                </button>
                <button
                  type="button"
                  class="hub-row-del"
                  title="编辑题干与材料"
                  @click.stop="openEditSource(row, $event)"
                >
                  编辑
                </button>
                <span class="hub-row-go">打开 →</span>
              </div>
            </li>
          </ul>
        </template>
      </main>
    </div>

    <!-- 编辑题目弹窗 -->
    <div v-if="editingRow" class="edit-backdrop" @click.self="closeEditSource">
      <div class="edit-modal" role="dialog" aria-modal="true" aria-label="编辑题目">
        <div class="edit-head">
          <h3>编辑题目</h3>
          <button type="button" class="edit-close" :disabled="editSaving" @click="closeEditSource">×</button>
        </div>
        <div class="edit-body">
          <label class="edit-field">
            <span>题干</span>
            <textarea v-model="editQuestion" class="edit-textarea edit-textarea--q" placeholder="题干（可留空，以材料为主）" />
          </label>
          <label class="edit-field">
            <span>材料</span>
            <textarea v-model="editMaterial" class="edit-textarea edit-textarea--m" placeholder="给定材料全文" />
          </label>
          <div class="edit-meta-row">
            <label class="edit-field">
              <span>年份</span>
              <input v-model="editYear" class="edit-input" placeholder="如 2024" />
            </label>
            <label class="edit-field">
              <span>省份</span>
              <input v-model="editProvince" class="edit-input" placeholder="如 广东" />
            </label>
            <label class="edit-field">
              <span>套卷类型</span>
              <input v-model="editSuiteType" class="edit-input" placeholder="如 国考/省考" />
            </label>
          </div>
          <p class="edit-hint">编辑会保留原记录的练习次数与复盘；若新内容与库中另一题完全相同，将被拒绝以避免重复。</p>
          <p v-if="editError" class="edit-error">{{ editError }}</p>
        </div>
        <div class="edit-foot">
          <button type="button" class="btn btn-secondary" :disabled="editSaving" @click="closeEditSource">取消</button>
          <button type="button" class="btn btn-primary" :disabled="editSaving" @click="saveEditSource">
            {{ editSaving ? '保存中…' : '保存修改' }}
          </button>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.hub-page {
  width: 100%;
  max-width: none;
  margin: 0;
  padding: 28px clamp(12px, 2.5vw, 22px) 64px;
  box-sizing: border-box;
  font-family: 'PingFang SC', 'Hiragino Sans GB', 'Microsoft YaHei', 'Segoe UI', sans-serif;
  color: #1a1a2e;
}

.hub-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 16px;
  margin-bottom: 24px;
  flex-wrap: wrap;
}

.hub-title {
  font-size: 22px;
  font-weight: 700;
  margin: 0 0 6px;
}

.hub-sub {
  margin: 0;
  font-size: 14px;
  color: #6b7280;
}

.hub-sync-hint {
  margin: 6px 0 0;
  font-size: 12px;
  color: #9ca3af;
}

.btn-sync {
  align-self: center;
  padding: 10px 18px;
  border-radius: 10px;
  font-size: 14px;
  font-weight: 700;
  cursor: pointer;
  border: 1px solid #93c5fd;
  background: #eff6ff;
  color: #1d4ed8;
}

.btn-sync:hover:not(:disabled) {
  background: #dbeafe;
}

.btn-sync:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.hub-nav {
  display: flex;
  gap: 12px;
  align-items: stretch;
}

.hub-nav-wrap {
  flex-wrap: wrap;
  justify-content: flex-end;
}

.hub-module-hero-btn {
  display: inline-flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 2px;
  padding: 10px 22px;
  min-height: 48px;
  border-radius: 14px;
  text-decoration: none;
  border: 1px solid rgb(129 140 248);
  background: linear-gradient(135deg, #4338ca 0%, #4f46e5 45%, #7c3aed 100%);
  color: #fff;
  box-shadow: 0 10px 26px rgb(79 70 229 / 0.35);
  transition: filter 0.14s ease, transform 0.12s ease;
}

.hub-module-hero-btn:hover {
  filter: brightness(1.06);
}

.hub-module-hero-btn:active {
  transform: scale(0.99);
}

.hmh-main {
  font-size: 14px;
  font-weight: 800;
  letter-spacing: 0.14em;
  line-height: 1.2;
  text-shadow: 0 1px 0 rgb(0 0 0 / 0.18);
}

.hmh-sub {
  font-size: 11px;
  font-weight: 600;
  opacity: 0.92;
}

.hub-link {
  font-size: 14px;
  font-weight: 700;
  color: #2563eb;
  text-decoration: none;
  align-self: center;
  padding: 8px 4px;
}

.hub-link-accent {
  border: 1px solid #bfdbfe;
  background: #eff6ff;
  border-radius: 10px;
  padding: 10px 16px;
  color: #1d4ed8;
}

.hub-link-accent:hover {
  text-decoration: none;
  background: #dbeafe;
  border-color: #93c5fd;
}

.hub-shell {
  display: grid;
  grid-template-columns: minmax(200px, min(280px, 26vw)) minmax(0, 1fr);
  gap: clamp(14px, 2vw, 24px);
  min-width: 0;
}

@media (max-width: 760px) {
  .hub-shell {
    grid-template-columns: 1fr;
  }

  .hub-nav-wrap {
    width: 100%;
    flex-direction: column;
    align-items: stretch;
    justify-content: flex-start;
  }

  .hub-module-hero-btn {
    width: 100%;
    min-height: 54px;
  }

  .hub-link-accent {
    text-align: center;
    width: 100%;
    box-sizing: border-box;
  }
}

.hub-side {
  border: 1px solid #e5e7eb;
  border-radius: 10px;
  background: #fafafa;
  padding: 12px 10px 16px;
  align-self: start;
}

.hub-side-head h2 {
  margin: 0 0 10px;
  font-size: 14px;
  font-weight: 700;
  color: #374151;
}

.hub-uncat {
  width: 100%;
  text-align: left;
  padding: 8px 10px;
  margin-bottom: 8px;
  border-radius: 6px;
  border: 1px solid transparent;
  background: #fff;
  font-size: 13px;
  cursor: pointer;
  color: #4b5563;
}

.hub-uncat.active {
  border-color: #bfdbfe;
  background: #eff6ff;
  color: #1d4ed8;
  font-weight: 600;
}

.hub-tree-node + .hub-tree-node {
  margin-top: 6px;
}

.hub-tree-row {
  display: flex;
  align-items: center;
  gap: 4px;
}

.hub-tree-row--child {
  padding-left: 14px;
}

.hub-tree-chevron {
  width: 22px;
  height: 28px;
  border: none;
  background: transparent;
  cursor: pointer;
  color: #9ca3af;
  flex-shrink: 0;
  font-size: 12px;
}

.hub-tree-chevron--ghost {
  display: inline-block;
  width: 22px;
  flex-shrink: 0;
}

.hub-tree-label {
  flex: 1;
  text-align: left;
  font-size: 13px;
  border: none;
  background: transparent;
  padding: 6px 8px;
  border-radius: 6px;
  color: #374151;
  cursor: default;
}

.hub-tree-label--leaf {
  cursor: pointer;
}

.hub-tree-label--leaf:hover {
  background: #f3f4f6;
}

.hub-tree-label--leaf.active {
  background: #dbeafe;
  color: #1e40af;
  font-weight: 600;
}

.hub-tree-muted {
  margin: 0 0 8px;
  font-size: 12px;
  color: #9ca3af;
}

.hub-tree-add {
  flex-shrink: 0;
  width: 24px;
  height: 24px;
  border: 1px solid #e5e7eb;
  border-radius: 6px;
  background: #fff;
  color: #6b7280;
  font-size: 16px;
  line-height: 1;
  cursor: pointer;
}

.hub-tree-add:hover:not(:disabled) {
  border-color: #93c5fd;
  color: #2563eb;
  background: #eff6ff;
}

.hub-tree-add:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.hub-tree-child-actions {
  display: flex;
  gap: 4px;
  flex-shrink: 0;
}

.hub-tree-action {
  border: 1px solid #e5e7eb;
  background: #fff;
  color: #6b7280;
  font-size: 11px;
  font-weight: 600;
  padding: 2px 6px;
  border-radius: 5px;
  cursor: pointer;
}

.hub-tree-action:hover:not(:disabled) {
  border-color: #93c5fd;
  color: #2563eb;
  background: #eff6ff;
}

.hub-tree-action--danger:hover:not(:disabled) {
  border-color: #fecaca;
  color: #b91c1c;
  background: #fef2f2;
}

.hub-tree-action:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.hub-note-only-hint {
  margin: 0 0 14px;
  padding: 10px 12px;
  border-radius: 8px;
  background: #f0fdf4;
  border: 1px solid #bbf7d0;
  color: #166534;
  font-size: 13px;
}

.hub-tree-label--group {
  font-weight: 600;
  color: #111827;
}

.hub-tree-children {
  margin-top: 4px;
}

.hub-main {
  border: 1px solid #e5e7eb;
  border-radius: 10px;
  padding: 18px clamp(12px, 1.8vw, 20px) 24px;
  background: #fff;
  min-width: 0;
  overflow-x: clip;
}

.hub-main-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 12px;
  margin-bottom: 18px;
}

.hub-row-tags {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  margin-top: 8px;
}

.hub-row-tags-more {
  font-size: 11px;
  color: #6b7280;
}

.hub-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  margin-bottom: 14px;
}
.hub-search {
  flex: 1 1 220px;
  width: auto;
  max-width: 420px;
  box-sizing: border-box;
  padding: 9px 12px;
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  font-size: 14px;
}
.hub-filter-select {
  flex: 0 0 auto;
  font-size: 13px;
  padding: 8px 10px;
  border: 1px solid #e5e7eb;
  border-radius: 8px;
  background: #fff;
  color: #374151;
}
.hub-search:focus {
  outline: none;
  border-color: #3b82f6;
}
.hub-row-del {
  padding: 6px 10px;
  font-size: 12px;
  font-weight: 600;
  color: #b91c1c;
  background: #fef2f2;
  border: 1px solid #fecaca;
  border-radius: 6px;
  cursor: pointer;
}
.hub-row-del:hover:not(:disabled) {
  background: #fee2e2;
}
.hub-row-del:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.hub-row-copy {
  padding: 6px 10px;
  font-size: 12px;
  font-weight: 600;
  color: #2563eb;
  background: #eff6ff;
  border: 1px solid #bfdbfe;
  border-radius: 6px;
  cursor: pointer;
}

.hub-row-copy:hover {
  background: #dbeafe;
}

.hub-main-head h2 {
  margin: 0 0 4px;
  font-size: 15px;
  font-weight: 700;
}

.hub-node-path {
  margin: 0;
  font-size: 13px;
  color: #6b7280;
}

.btn {
  padding: 9px 18px;
  border-radius: 8px;
  font-size: 14px;
  font-weight: 600;
  cursor: pointer;
  border: none;
}

.btn-primary {
  background: #3b82f6;
  color: #fff;
}

.btn-primary:hover {
  background: #2563eb;
}

.hub-muted {
  color: #9ca3af;
  font-size: 14px;
}

.hub-error {
  color: #dc2626;
  font-size: 14px;
}

.hub-list {
  list-style: none;
  margin: 0;
  padding: 0;
}

.hub-empty {
  padding: 28px 12px;
  text-align: center;
  color: #9ca3af;
  font-size: 14px;
  border: 1px dashed #e5e7eb;
  border-radius: 8px;
}

.hub-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 14px 12px;
  border: 1px solid #f3f4f6;
  border-radius: 8px;
  margin-bottom: 10px;
  cursor: pointer;
  transition: border-color 0.15s, background 0.15s;
}

.hub-row:hover {
  border-color: #bfdbfe;
  background: #f8fafc;
}

.hub-row-main {
  flex: 1;
  min-width: 0;
}

.hub-row-title {
  display: block;
  font-size: 14px;
  color: #111827;
  line-height: 1.5;
}

.hub-row-meta {
  display: block;
  margin-top: 4px;
  font-size: 12px;
  color: #9ca3af;
}

.hub-row-go {
  flex-shrink: 0;
  font-size: 13px;
  color: #2563eb;
  font-weight: 600;
}

/* 编辑题目弹窗 */
.edit-backdrop {
  position: fixed;
  inset: 0;
  z-index: 1000;
  background: rgba(17, 24, 39, 0.45);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 20px;
}
.edit-modal {
  width: min(760px, 100%);
  max-height: 90vh;
  overflow: auto;
  background: #fff;
  border-radius: 14px;
  box-shadow: 0 20px 60px rgba(0, 0, 0, 0.2);
  display: flex;
  flex-direction: column;
}
.edit-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 16px 20px;
  border-bottom: 1px solid #eef0f3;
}
.edit-head h3 {
  margin: 0;
  font-size: 17px;
  color: #111827;
}
.edit-close {
  border: none;
  background: transparent;
  font-size: 22px;
  line-height: 1;
  color: #9ca3af;
  cursor: pointer;
}
.edit-body {
  padding: 16px 20px;
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.edit-field {
  display: flex;
  flex-direction: column;
  gap: 6px;
  flex: 1;
  min-width: 0;
}
.edit-field > span {
  font-size: 13px;
  font-weight: 600;
  color: #374151;
}
.edit-textarea,
.edit-input {
  width: 100%;
  box-sizing: border-box;
  border: 1px solid #d1d5db;
  border-radius: 8px;
  padding: 9px 11px;
  font: inherit;
  font-size: 13px;
  color: #111827;
  outline: none;
  transition: border-color 0.15s ease;
}
.edit-textarea:focus,
.edit-input:focus {
  border-color: #2563eb;
}
.edit-textarea--q {
  min-height: 70px;
  resize: vertical;
}
.edit-textarea--m {
  min-height: 180px;
  resize: vertical;
  line-height: 1.6;
}
.edit-meta-row {
  display: flex;
  gap: 12px;
}
.edit-hint {
  margin: 0;
  font-size: 12px;
  color: #9ca3af;
  line-height: 1.5;
}
.edit-error {
  margin: 0;
  font-size: 13px;
  color: #dc2626;
}
.edit-foot {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
  padding: 14px 20px;
  border-top: 1px solid #eef0f3;
}
</style>
