<script setup lang="ts">
import { computed, ref, onMounted, onActivated, onUnmounted, nextTick, watch, provide } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useXingceStore } from '@/stores/xingceStore'
import PracticePanel from '@/components/xingce/PracticePanel.vue'
import FilterSidebar from '@/components/xingce/FilterSidebar.vue'
import NotesWorkspacePanel from '@/components/xingce/NotesWorkspacePanel.vue'
import ErrorsWorkspacePanel from '@/components/xingce/ErrorsWorkspacePanel.vue'
import GlobalSearchModal from '@/components/xingce/GlobalSearchModal.vue'
import QuizModal from '@/components/xingce/QuizModal.vue'
import AddErrorModal from '@/components/xingce/AddErrorModal.vue'
import ImportModal from '@/components/xingce/ImportModal.vue'
import HistoryModal from '@/components/xingce/HistoryModal.vue'
import TypeRulesModal from '@/components/xingce/TypeRulesModal.vue'
import DirModal from '@/components/xingce/DirModal.vue'
import ClaudeBankModal from '@/components/xingce/ClaudeBankModal.vue'
import ClaudeImportModal from '@/components/xingce/ClaudeImportModal.vue'
import RandomNoteReviewModal from '@/components/xingce/RandomNoteReviewModal.vue'
import { savePortalLastModule } from '@/lib/portalPrefs'
import { pickRandomQuestion } from '@/lib/randomQuestionPick'
import { collectRandomNoteCandidates } from '@/lib/randomNoteReview'
import type { ErrorEntry } from '@/api/xingce'
import '@/styles/xingce-vue-legacy.css'
import '@/styles/xingce-knowledge-workspace.css'

const store = useXingceStore()
const router = useRouter()
const route = useRoute()
const quizMode = ref<'daily' | 'full' | 'review' | 'retrain' | 'random' | null>(null)
const randomQuizQueue = ref<ErrorEntry[]>([])
const showAddModal = ref(false)
const addModalNoteNodeId = ref<string | undefined>(undefined)
const editErrorId = ref<string | undefined>(undefined)
const showImportModal = ref(false)
const showGlobalSearch = ref(false)
const showHistoryModal = ref(false)
const showTypeRulesModal = ref(false)
const showDirModal = ref(false)
const showClaudeBankModal = ref(false)
const showClaudeImportModal = ref(false)
const showRandomNoteModal = ref(false)
const notesWorkspaceRef = ref<InstanceType<typeof NotesWorkspacePanel> | null>(null)
const notePracticeTitle = ref('')

/** 与旧版 `switchTab` 默认一致：工作区先展示「学习笔记」 */
const mainTab = ref<'notes' | 'errors'>('notes')
const mobileSidebarOpen = ref(false)
const noteFocusShell = ref(false)

const runtimeMode = computed(() => {
  if (typeof window === 'undefined') return 'unknown'
  const { hostname, port } = window.location
  if (hostname === '127.0.0.1' || hostname === 'localhost') {
    return port === '8080' || port === '8088' ? 'docker' : 'local'
  }
  return 'docker'
})

const runtimeLabel = computed(() => {
  if (typeof window === 'undefined') return 'unknown'
  const { hostname, port } = window.location
  const host = port ? `${hostname}:${port}` : hostname
  return runtimeMode.value === 'docker' ? `Docker / ${host}` : host
})

function onGlobalKeydown(e: KeyboardEvent) {
  if ((e.ctrlKey || e.metaKey) && (e.key === 'k' || e.key === 'K')) {
    e.preventDefault()
    showGlobalSearch.value = true
  }
}

const isFirstActivation = ref(true)

onMounted(() => {
  void store.loadMe()
  window.addEventListener('keydown', onGlobalKeydown)
})

onActivated(() => {
  savePortalLastModule('xingce_vue')
  if (isFirstActivation.value) {
    isFirstActivation.value = false
    void store.load()
    return
  }
  void store.load({ silent: true })
})

onUnmounted(() => {
  window.removeEventListener('keydown', onGlobalKeydown)
  document.body.classList.remove('xc-mobile-sidebar-open')
})

watch(mobileSidebarOpen, (open) => {
  document.body.classList.toggle('xc-mobile-sidebar-open', open)
}, { immediate: true })

function toggleMobileSidebar() {
  mobileSidebarOpen.value = !mobileSidebarOpen.value
}

function closeMobileSidebar() {
  mobileSidebarOpen.value = false
}

function setMainTab(tab: 'notes' | 'errors') {
  mainTab.value = tab
  closeMobileSidebar()
}

function startMobileReview() {
  closeMobileSidebar()
  quizMode.value = 'daily'
}

function onPickQuestion(id: string) {
  showGlobalSearch.value = false
  mainTab.value = 'errors'
  store.clearFilters()
  nextTick(() => {
    const safe = typeof CSS !== 'undefined' && CSS.escape ? CSS.escape(id) : id.replace(/"/g, '\\"')
    const el = document.querySelector(`[data-error-id="${safe}"]`) as HTMLElement | null
    el?.scrollIntoView({ behavior: 'smooth', block: 'center' })
    el?.classList.add('ec--picked')
    window.setTimeout(() => el?.classList.remove('ec--picked'), 2200)
  })
}

function onStartRandomNote() {
  const candidates = collectRandomNoteCandidates({
    knowledgeTree: store.knowledgeTree,
    knowledgeNodes: store.knowledgeNodes,
    notesByType: store.notesByType,
    errors: store.errors,
    practiceSummaries: store.practiceSummaries,
    getNodePathText: store.getNodePathText,
    getKnowledgeNodeInTree: store.getKnowledgeNodeInTree,
    countErrorsForKnowledgeNode: store.countErrorsForKnowledgeNode,
  })
  if (!candidates.length) {
    window.alert('暂无可复习笔记（需要有内容）')
    return
  }
  showRandomNoteModal.value = true
}

function onOpenRandomNoteInWorkspace(nodeId: string) {
  store.setActiveNode(nodeId)
  mainTab.value = 'notes'
}

function onStartRandomNotePractice(payload: { queue: ErrorEntry[]; title: string }) {
  if (!payload.queue.length) return
  randomQuizQueue.value = payload.queue
  notePracticeTitle.value = payload.title
  quizMode.value = 'random'
}

function onStartRandomQuestion() {
  const missingSummaryIds = store.workspaceErrors
    .filter(e => e.id && !Object.prototype.hasOwnProperty.call(store.practiceSummaries, e.id))
    .map(e => e.id)
    .slice(0, 80)
  if (missingSummaryIds.length) {
    store.queuePracticeSummaries(missingSummaryIds)
  }
  const { entry, reason } = pickRandomQuestion(store.workspaceErrors, store.practiceSummaries)
  if (!entry) {
    window.alert(reason || '暂无可随机练习的错题')
    return
  }
  randomQuizQueue.value = [entry]
  quizMode.value = 'random'
}

function closeQuizModal() {
  quizMode.value = null
  randomQuizQueue.value = []
  notePracticeTitle.value = ''
}

function onOpenMarkdownEditor() {
  mainTab.value = 'notes'
  nextTick(() => notesWorkspaceRef.value?.enterNoteEdit())
}

function openAddModal(nodeId?: string) {
  editErrorId.value = undefined
  addModalNoteNodeId.value = nodeId
  showAddModal.value = true
}

function openEditError(id: string) {
  editErrorId.value = id
  addModalNoteNodeId.value = undefined
  showAddModal.value = true
}

provide('xingceOpenEditError', openEditError)

function closeAddModal() {
  showAddModal.value = false
  addModalNoteNodeId.value = undefined
  editErrorId.value = undefined
}

function onPickNote(nodeId: string) {
  store.setActiveNode(nodeId)
  mainTab.value = 'notes'
  showGlobalSearch.value = false
}

function qsOne(v: unknown): string {
  if (typeof v === 'string') return v
  if (Array.isArray(v) && v[0]) return String(v[0])
  return ''
}

function consumeSuiteGlobalSearchHandoff() {
  if (store.loading) return
  const errId = qsOne(route.query.gsPickError)
  const noteId = qsOne(route.query.gsPickNote)
  if (!errId && !noteId) return
  const q = { ...route.query }
  delete q.gsPickError
  delete q.gsPickNote
  void router.replace({ path: route.path, query: q })
  if (errId) onPickQuestion(errId)
  else onPickNote(noteId)
}

watch(
  () => [store.loading, route.query.gsPickError, route.query.gsPickNote] as const,
  consumeSuiteGlobalSearchHandoff,
  { flush: 'post' },
)

function onPickSuite(paperId: string, questionId: string) {
  showGlobalSearch.value = false
  const q: Record<string, string> = { paper: paperId, suiteMode: 'preview' }
  if (questionId) q.qid = questionId
  void router.push({
    name: 'XingceSuiteBank',
    query: q,
  })
}
</script>

<template>
  <div class="xc-vue-legacy xc-workspace" :class="{ 'note-focus-shell': noteFocusShell }">
    <div v-if="store.loading" class="xc-loading">
      <div class="xc-spinner" />
      <p>加载数据中…</p>
    </div>

    <div v-else-if="store.loadError" class="xc-error-state">
      <p class="xc-error-msg">{{ store.loadError }}</p>
      <button type="button" class="btn btn-primary" @click="store.load({ force: true })">重试</button>
    </div>

    <template v-else>
      <WorkspaceMobileChrome
        :main-tab="mainTab"
        :sidebar-open="mobileSidebarOpen"
        @toggle-sidebar="toggleMobileSidebar"
        @close-sidebar="closeMobileSidebar"
        @set-tab="setMainTab"
        @open-add="openAddModal()"
        @start-review="startMobileReview"
      />

      <aside
        class="sidebar"
        :class="{ 'is-tree-focus': store.knowledgeFocusMode }"
      >
        <div class="sidebar-logo">
          <div class="wsb-title">Ashore</div>
          <div class="runtime-badge" :data-mode="runtimeMode">{{ runtimeLabel }}</div>
        </div>
        <PracticePanel
          @start-random-note="onStartRandomNote"
          @open-add="openAddModal()"
          @open-import="showImportModal = true"
          @open-global-search="showGlobalSearch = true"
          @open-markdown-editor="onOpenMarkdownEditor"
          @open-history="showHistoryModal = true"
          @open-type-rules="showTypeRulesModal = true"
          @open-dir="showDirModal = true"
          @open-claude-bank="showClaudeBankModal = true"
          @open-claude-import="showClaudeImportModal = true"
        />
        <FilterSidebar />
      </aside>

      <div class="main-area">
        <div class="xc-ws-main-inner">
          <div class="workspace-switch-bar">
            <div class="xc-ws-tabs">
              <button
                type="button"
                class="tab-btn"
                data-testid="workspace-tab-notes"
                :class="{ active: mainTab === 'notes' }"
                @click="setMainTab('notes')"
              >
                学习笔记
              </button>
              <button
                type="button"
                class="tab-btn"
                data-testid="workspace-tab-errors"
                :class="{ active: mainTab === 'errors' }"
                @click="setMainTab('errors')"
              >
                错题列表
              </button>
            </div>
            <div class="xc-ws-top-meta">
              <button
                type="button"
                class="xc-note-focus-btn"
                :class="{ active: noteFocusShell }"
                :title="noteFocusShell ? '显示左侧知识树' : '隐藏左侧知识树，专注阅读笔记'"
                @click="noteFocusShell = !noteFocusShell"
              >
                {{ noteFocusShell ? '显示目录' : '专注笔记' }}
              </button>
              <span v-if="store.saving" class="xc-save-pill saving">保存中…</span>
              <span v-else-if="store.lastSavedAt" class="xc-save-pill saved">已保存</span>
            </div>
          </div>
          <div class="xc-ws-tab-panes">
            <div
              id="tabContentNotes"
              class="tab-content"
              :class="{ active: mainTab === 'notes' }"
              :data-filtered-count="store.filteredErrors.length"
              :data-total-count="store.workspaceErrors.length"
            >
              <NotesWorkspacePanel
                ref="notesWorkspaceRef"
                @start-quiz="quizMode = $event"
                @start-random-note="onStartRandomNote"
                @start-random-question="onStartRandomQuestion"
                @open-import="showImportModal = true"
                @open-global-search="showGlobalSearch = true"
                @open-add-for-node="openAddModal"
              />
            </div>
            <div
              id="tabContentErrors"
              class="tab-content"
              :class="{ active: mainTab === 'errors' }"
            >
              <ErrorsWorkspacePanel @open-global-search="showGlobalSearch = true" />
            </div>
          </div>
        </div>
      </div>
    </template>

    <GlobalSearchModal
      v-if="showGlobalSearch"
      @close="showGlobalSearch = false"
      @pick-question="onPickQuestion"
      @pick-note="onPickNote"
      @pick-suite="onPickSuite"
    />
    <QuizModal
      v-if="quizMode"
      :mode="quizMode"
      :initial-queue="quizMode === 'random' ? randomQuizQueue : undefined"
      :title-override="notePracticeTitle || undefined"
      @close="closeQuizModal"
    />
    <RandomNoteReviewModal
      v-if="showRandomNoteModal"
      @close="showRandomNoteModal = false"
      @open-in-workspace="onOpenRandomNoteInWorkspace"
      @start-practice="onStartRandomNotePractice"
    />
    <AddErrorModal
      v-if="showAddModal"
      :initial-note-node-id="addModalNoteNodeId"
      :edit-id="editErrorId"
      @close="closeAddModal"
      @added="closeAddModal"
      @saved="closeAddModal"
    />
    <ImportModal v-if="showImportModal" @close="showImportModal = false" @imported="() => {}" />

    <HistoryModal v-if="showHistoryModal" @close="showHistoryModal = false" />
    <TypeRulesModal v-if="showTypeRulesModal" @close="showTypeRulesModal = false" />
    <DirModal v-if="showDirModal" @close="showDirModal = false" />
    <ClaudeBankModal
      v-if="showClaudeBankModal"
      @close="showClaudeBankModal = false"
      @open-import="showClaudeBankModal = false; showClaudeImportModal = true"
    />
    <ClaudeImportModal
      v-if="showClaudeImportModal"
      @close="showClaudeImportModal = false"
      @imported="showClaudeImportModal = false; showClaudeBankModal = true"
    />
  </div>
</template>

<style scoped>
.xc-loading,
.xc-error-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  flex: 1;
  width: 100%;
  gap: 12px;
  color: #666;
  font-size: 14px;
}
.xc-spinner {
  width: 32px;
  height: 32px;
  border: 3px solid #e8e8e8;
  border-top-color: #e74c3c;
  border-radius: 50%;
  animation: spin 0.8s linear infinite;
}
@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}
.xc-error-msg {
  color: #cf1322;
}
.xc-user-pill {
  font-size: 12px;
  color: #64748b;
  padding: 2px 8px;
  background: #f1f5f9;
  border-radius: 6px;
}
.xc-mini-count {
  font-size: 12px;
  color: #888;
}
.xc-save-pill {
  font-size: 11px;
  padding: 2px 8px;
  border-radius: 10px;
}
.xc-save-pill.saving {
  background: #fff7e6;
  color: #d46b08;
}
.xc-save-pill.saved {
  background: #f6ffed;
  color: #389e0d;
}
.xc-note-focus-btn {
  border: 1px solid #e2d5c6;
  background: #fff;
  color: #8b5a2b;
  font-size: 12px;
  font-weight: 600;
  padding: 5px 12px;
  border-radius: 999px;
  cursor: pointer;
  transition: 0.18s ease;
}
.xc-note-focus-btn:hover {
  background: #fff7ed;
}
.xc-note-focus-btn.active {
  background: #fff2df;
  border-color: #f3c892;
  color: #c2410c;
}
</style>
