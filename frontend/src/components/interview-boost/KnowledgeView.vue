<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  interviewBoostApi as api,
  type TheoryModule,
  type Tag,
  type IbKnowledgeNode,
  type AnswerStep,
} from '@/api/interviewBoost'
import { track } from '@/api/activityTracker'
import {
  mergeIbTree,
  flattenIbTree,
  ibNodeTitleFromTree,
  routeQueryToIbNode,
  ibNodeToRouteQuery,
  IB_BUILTIN_ROOT_IDS,
  type IbTreeNode,
} from '@/data/ibKnowledgeTree'
import {
  hydrateIbNotes,
  readIbNoteLocal,
  writeIbNoteLocal,
  markIbNoteDirty,
  clearIbNoteDirty,
  isIbNoteDirty,
  listIbDirtyNoteIds,
  countIbDirtyNotes,
} from '@/lib/ibKnowledgeNoteIdb'
import InterviewKnowledgeEditor from './InterviewKnowledgeEditor.vue'

const props = defineProps<{ theory: TheoryModule[]; tags: Tag[]; pendingCount: number }>()
const emit = defineEmits<{ (e: 'changed'): void; (e: 'practice', theoryId: string): void }>()

const route = useRoute()
const router = useRouter()

const customNodes = ref<IbKnowledgeNode[]>([])
const tree = computed<IbTreeNode[]>(() => mergeIbTree(customNodes.value))
const flatIds = computed(() => flattenIbTree(tree.value).map((n) => n.id))
const selectedNodeId = ref(routeQueryToIbNode(route.query.node))
const selectedTitle = computed(() => ibNodeTitleFromTree(selectedNodeId.value, tree.value))
const currentMd = ref('')
const msg = ref('')
const dirtyCount = ref(0)
const saving = ref(false)
const showMastery = ref(false)
const localTheory = ref<TheoryModule[]>(props.theory)

const masterySummary = computed(() =>
  localTheory.value.map((t) => `${t.question_type} ${t.mastery_level}`).join(' · '),
)

// 答题拆解卡：离线生成、只读。按题型展开查看每一步填什么/套用句式/常见坑
const breakdown = ref<Record<string, AnswerStep[]>>({})
const openBreakdown = ref<string>('')
function toggleBreakdown(id: string) {
  const next = openBreakdown.value === id ? '' : id
  openBreakdown.value = next
  if (next) track('breakdown_open', { theory_id: id })
}
function practiceTheory(id: string) {
  track('breakdown_practice', { theory_id: id })
  emit('practice', id)
}
async function loadBreakdown() {
  try {
    const res = await api.answerBreakdown()
    breakdown.value = res.breakdown || {}
  } catch {
    breakdown.value = {}
  }
}

function syncDirty() {
  dirtyCount.value = countIbDirtyNotes()
}

// 竞态序号：快速切换节点时只应用最后一次加载的结果
let loadSeq = 0
async function loadNote(nodeId: string) {
  const seq = ++loadSeq
  if (!nodeId) {
    currentMd.value = ''
    return
  }
  await hydrateIbNotes()
  // 关键：本地缓存只在「该节点有未上传的编辑」时才优先用；
  // 否则一律以服务端为准，避免切换节点时把上一个节点的内容串进缓存。
  const local = readIbNoteLocal(nodeId)
  if (local && isIbNoteDirty(nodeId)) {
    if (seq === loadSeq) currentMd.value = local
    return
  }
  try {
    const res = await api.ibGetNote(nodeId)
    if (seq !== loadSeq) return // 已被更新的切换取代，丢弃过期结果
    currentMd.value = res.body_md ?? ''
    // 用服务端权威内容覆盖可能串掉的本地缓存
    writeIbNoteLocal(nodeId, currentMd.value)
  } catch {
    if (seq === loadSeq) currentMd.value = local || ''
  }
}

let flushTimer: ReturnType<typeof setTimeout> | null = null
function flushDirty() {
  if (flushTimer) clearTimeout(flushTimer)
  flushTimer = setTimeout(async () => {
    if (saving.value) return
    const ids = listIbDirtyNoteIds().filter((id) => id)
    if (!ids.length) return
    saving.value = true
    try {
      for (const nid of ids) {
        await api.ibPutNote(nid, readIbNoteLocal(nid))
        clearIbNoteDirty(nid)
      }
      syncDirty()
      msg.value = ''
    } catch (e) {
      msg.value = `自动保存失败：${e instanceof Error ? e.message : String(e)}`
    } finally {
      saving.value = false
    }
  }, 1200)
}

async function flushNow() {
  if (flushTimer) clearTimeout(flushTimer)
  saving.value = true
  try {
    const dirty = listIbDirtyNoteIds().filter((id) => id)
    for (const nid of dirty) {
      await api.ibPutNote(nid, readIbNoteLocal(nid))
      clearIbNoteDirty(nid)
    }
    if (dirty.length) track('knowledge_edit', { nodes: dirty.length, node_ids: dirty.slice(0, 10) })
    syncDirty()
    msg.value = '已保存'
  } catch (e) {
    msg.value = e instanceof Error ? e.message : String(e)
  } finally {
    saving.value = false
  }
}

function onEditorInput(md: string) {
  currentMd.value = md
  writeIbNoteLocal(selectedNodeId.value, md)
  markIbNoteDirty(selectedNodeId.value)
  syncDirty()
  void flushDirty()
}

function selectNode(id: string) {
  if (id !== selectedNodeId.value) track('knowledge_node_open', { node_id: id })
  selectedNodeId.value = id
  if (id) void router.replace({ query: { ...route.query, node: ibNodeToRouteQuery(id) } })
  void loadNote(id)
}

async function addChild(parentId: string) {
  const title = window.prompt('新节点标题（如：2.4 情景模拟）')
  if (!title?.trim()) return
  try {
    const res = await api.ibCreateNode(parentId, title.trim())
    track('knowledge_node_add', { parent_id: parentId, title: title.trim() })
    customNodes.value.push(res.node)
    selectedNodeId.value = res.node.id
    void router.replace({ query: { ...route.query, node: ibNodeToRouteQuery(res.node.id) } })
    void loadNote(res.node.id)
    msg.value = ''
  } catch (e) {
    msg.value = e instanceof Error ? e.message : String(e)
  }
}

async function renameNode(node: IbTreeNode) {
  if (IB_BUILTIN_ROOT_IDS.has(node.id)) return
  const title = window.prompt('重命名节点', node.title)
  if (!title?.trim()) return
  try {
    await api.ibPatchNode(node.id, title.trim())
    track('knowledge_node_rename', { node_id: node.id })
    const c = customNodes.value.find((x) => x.id === node.id)
    if (c) c.title = title.trim()
  } catch (e) {
    msg.value = e instanceof Error ? e.message : String(e)
  }
}

async function removeNode(node: IbTreeNode) {
  if (IB_BUILTIN_ROOT_IDS.has(node.id)) return
  if (!window.confirm(`删除「${node.title}」及其所有子节点和笔记？`)) return
  try {
    await api.ibDeleteNode(node.id)
    track('knowledge_node_delete', { node_id: node.id })
    const doomed = new Set<string>()
    const collect = (id: string) => {
      doomed.add(id)
      for (const c of customNodes.value) if (c.parent_id === id) collect(c.id)
    }
    collect(node.id)
    customNodes.value = customNodes.value.filter((x) => !doomed.has(x.id))
    if (doomed.has(selectedNodeId.value)) selectNode('ib-kn-exam')
  } catch (e) {
    msg.value = e instanceof Error ? e.message : String(e)
  }
}

async function changeMastery(t: TheoryModule, level: number) {
  try {
    await api.setTheoryMastery(t.id, level)
    track('knowledge_mastery_change', { theory_id: t.id, from: t.mastery_level, to: level })
    t.mastery_level = level
  } catch (e) {
    msg.value = e instanceof Error ? e.message : String(e)
  }
}

function exportMd() {
  const blob = new Blob([currentMd.value], { type: 'text/markdown;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = `${selectedTitle.value || 'knowledge'}.md`
  a.click()
  URL.revokeObjectURL(url)
}

watch(
  () => route.query.node,
  (q) => {
    const next = routeQueryToIbNode(q)
    if (next !== selectedNodeId.value) {
      selectedNodeId.value = next
      void loadNote(next)
    }
  },
)

onMounted(async () => {
  void loadBreakdown()
  try {
    const res = await api.ibListNodes()
    customNodes.value = res.custom_nodes ?? []
    syncDirty()
    const fromRoute = routeQueryToIbNode(route.query.node)
    const valid = flatIds.value.includes(fromRoute) ? fromRoute : 'ib-kn-exam'
    selectedNodeId.value = valid
    void loadNote(valid)
  } catch (e) {
    msg.value = e instanceof Error ? e.message : String(e)
  }
})
</script>

<template>
  <div class="ikb">
    <div v-if="msg" class="ikb-msg" @click="msg = ''">{{ msg }}</div>

    <div class="ikb-mastery">
      <button class="ikb-mastery-toggle" @click="showMastery = !showMastery">
        <span class="ikb-mastery-title">脱拐等级</span>
        <span class="ikb-mastery-summary">{{ masterySummary }}</span>
        <span class="ikb-mastery-arrow">{{ showMastery ? '收起 ▴' : '设置 ▾' }}</span>
      </button>
      <div v-if="showMastery" class="ikb-mastery-body">
        <span v-for="t in localTheory" :key="t.id" class="ikb-mini-tag">
          <span>{{ t.question_type }}</span>
          <button
            v-for="lv in [0, 1, 2]"
            :key="lv"
            :class="{ active: t.mastery_level === lv }"
            @click="changeMastery(t, lv)"
          >{{ lv }}</button>
        </span>
      </div>
    </div>

    <div class="ikb-breakdown">
      <div class="ikb-bd-head">
        <span class="ikb-bd-title">答题拆解卡</span>
        <span class="ikb-bd-hint">每步告诉你说什么 · 点题型展开</span>
      </div>
      <div v-for="t in localTheory" :key="t.id" class="ikb-bd-item">
        <button class="ikb-bd-toggle" @click="toggleBreakdown(t.id)">
          <span class="ikb-bd-name">{{ t.question_type }}</span>
          <span class="ikb-bd-mantra">{{ t.mantra }}</span>
          <span class="ikb-bd-level">脱拐 {{ t.mastery_level }}/2</span>
          <span class="ikb-bd-arrow">{{ openBreakdown === t.id ? '收起 ▴' : '展开 ▾' }}</span>
        </button>
        <div v-if="openBreakdown === t.id" class="ikb-bd-body">
          <div v-for="s in (breakdown[t.id] || [])" :key="s.step_no" class="ikb-bd-step">
            <div class="ikb-bd-step-title">{{ s.step_title }}</div>
            <div class="ikb-bd-row"><span class="ikb-bd-label">填什么</span><span>{{ s.fill_in }}</span></div>
            <div class="ikb-bd-row"><span class="ikb-bd-label">套用句式</span><span class="ikb-bd-tpl">{{ s.template }}</span></div>
            <div class="ikb-bd-row"><span class="ikb-bd-label">常见坑</span><span class="ikb-bd-pit">{{ s.pitfalls }}</span></div>
          </div>
          <div v-if="!(breakdown[t.id] || []).length" class="ikb-bd-empty">该题型拆解内容待生成</div>
          <button class="ikb-bd-practice" @click="practiceTheory(t.id)">拿真题练一遍 →</button>
        </div>
      </div>
    </div>

    <div class="ikb-layout">
      <aside class="ikb-tree">
        <div class="ikb-tree-head">
          <h3>理论知识库</h3>
          <span v-if="dirtyCount" class="ikb-dirty">{{ dirtyCount }} 篇待上传</span>
          <span v-else-if="saving" class="ikb-saving">保存中…</span>
        </div>
        <div v-for="(root, ri) in tree" :key="root.id" class="ikb-tree-group">
          <div class="ikb-tree-root" :class="{ active: selectedNodeId === root.id }" @click="selectNode(root.id)">
            <span class="ikb-num">{{ ri + 1 }}</span>
            <span class="ikb-root-title">{{ root.title }}</span>
            <button v-if="!IB_BUILTIN_ROOT_IDS.has(root.id)" class="ikb-node-act" title="重命名" @click.stop="renameNode(root)">✎</button>
            <button v-if="!IB_BUILTIN_ROOT_IDS.has(root.id)" class="ikb-node-act" title="删除" @click.stop="removeNode(root)">×</button>
          </div>
          <div v-for="(child, ci) in root.children ?? []" :key="child.id" class="ikb-tree-child">
            <span class="ikb-tree-line"></span>
            <span class="ikb-child-num">{{ ri + 1 }}.{{ ci + 1 }}</span>
            <span class="ikb-child-title" :class="{ active: selectedNodeId === child.id }" :title="child.title" @click="selectNode(child.id)">{{ child.title }}</span>
            <button class="ikb-node-act" title="重命名" @click.stop="renameNode(child)">✎</button>
            <button class="ikb-node-act" title="删除" @click.stop="removeNode(child)">×</button>
          </div>
          <button class="ikb-add" @click="addChild(root.id)">＋ 新增子节点</button>
        </div>
        <button class="ikb-add ikb-add-root" @click="addChild('')">＋ 新增一级节点</button>
      </aside>

      <section class="ikb-editor">
        <div class="ikb-editor-head">
          <div>
            <h2>{{ selectedTitle || '选择一个节点' }}</h2>
            <span class="ikb-editor-sub">Markdown 笔记 · 编辑后自动保存到本地并同步</span>
          </div>
          <div class="ikb-editor-actions">
            <button @click="flushNow">立即保存</button>
            <button @click="exportMd">导出 md</button>
          </div>
        </div>
        <InterviewKnowledgeEditor
          v-if="selectedNodeId"
          :key="selectedNodeId"
          :model-value="currentMd"
          :node-title="selectedTitle"
          @update:model-value="onEditorInput"
        />
        <p v-else class="ikb-empty">从左侧选择一个节点开始编辑。</p>
      </section>
    </div>
  </div>
</template>

<style scoped>
.ikb { font-size: 14px; }
.ikb-msg { background: #fef2f2; color: #b91c1c; padding: 8px 12px; border-radius: 8px; margin-bottom: 10px; font-size: 13px; cursor: pointer; }
.ikb-mastery { background: #fff; border: 1px solid #eceff4; border-radius: 10px; margin-bottom: 12px; overflow: hidden; }
.ikb-mastery-toggle { display: flex; align-items: center; gap: 12px; width: 100%; padding: 8px 14px; border: none; background: none; cursor: pointer; text-align: left; }
.ikb-mastery-title { font-size: 12px; color: #374151; font-weight: 700; white-space: nowrap; }
.ikb-mastery-summary { flex: 1; font-size: 12px; color: #9ca3af; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.ikb-mastery-arrow { font-size: 12px; color: #1e3a8a; white-space: nowrap; }
.ikb-mastery-body { display: flex; flex-wrap: wrap; gap: 8px; padding: 10px 14px 12px; border-top: 1px solid #f3f4f6; }
.ikb-mini-tag { display: inline-flex; align-items: center; gap: 3px; font-size: 12px; color: #4b5563; background: #f8f9fc; border-radius: 999px; padding: 3px 6px 3px 9px; }
.ikb-mini-tag button { border: 1px solid #d1d5db; background: #fff; border-radius: 999px; font-size: 11px; padding: 1px 6px; cursor: pointer; color: #6b7280; }
.ikb-mini-tag button.active { background: #1e3a8a; color: #fff; border-color: #1e3a8a; }

.ikb-layout { display: flex; gap: 24px; align-items: flex-start; }
.ikb-tree { flex: 0 0 284px; background: #fff; border: 1px solid #eceff4; border-radius: 10px; padding: 14px; position: sticky; top: 70px; max-height: calc(100vh - 90px); overflow-y: auto; }
.ikb-tree-head { display: flex; align-items: baseline; justify-content: space-between; gap: 6px; flex-wrap: wrap; padding: 0 4px 10px; border-bottom: 1px solid #f0f1f4; margin-bottom: 8px; }
.ikb-tree-head h3 { margin: 0; font-size: 14px; color: #1e3a8a; }
.ikb-dirty { font-size: 11px; color: #b45309; background: #fffbeb; padding: 2px 6px; border-radius: 999px; }
.ikb-saving { font-size: 11px; color: #6b7280; }
.ikb-tree-group { margin-bottom: 10px; }
.ikb-tree-root { display: flex; align-items: center; gap: 6px; padding: 8px; border-radius: 7px; cursor: pointer; font-weight: 700; color: #374151; }
.ikb-tree-root:hover { background: #f8f9fc; }
.ikb-tree-root.active { background: #eef2ff; color: #1e3a8a; }
.ikb-num { display: inline-flex; align-items: center; justify-content: center; width: 20px; height: 20px; border-radius: 6px; background: #1e3a8a; color: #fff; font-size: 11px; flex-shrink: 0; }
.ikb-root-title { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.ikb-tree-child { display: flex; align-items: center; gap: 5px; padding: 6px 6px 6px 14px; font-size: 13px; color: #4b5563; }
.ikb-tree-line { width: 12px; height: 1px; background: #d8dde6; flex-shrink: 0; }
.ikb-child-num { font-size: 11px; color: #9ca3af; flex-shrink: 0; }
.ikb-child-title { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; cursor: pointer; padding: 2px 4px; border-radius: 5px; }
.ikb-child-title:hover { background: #f8f9fc; }
.ikb-child-title.active { background: #eef2ff; color: #1e3a8a; font-weight: 700; }
.ikb-node-act { border: none; background: none; color: #9ca3af; cursor: pointer; font-size: 13px; padding: 1px 4px; border-radius: 4px; flex-shrink: 0; }
.ikb-node-act:hover { color: #b91c1c; background: #fef2f2; }
.ikb-add { border: 1px dashed #c7d2e8; background: #fff; color: #1e3a8a; border-radius: 6px; padding: 5px 8px; cursor: pointer; font-size: 11px; margin: 4px 8px 0 16px; }
.ikb-add-root { margin: 10px 4px 0; }

.ikb-editor { flex: 1; min-width: 0; }
.ikb-editor-head { display: flex; justify-content: space-between; align-items: center; gap: 12px; margin-bottom: 10px; }
.ikb-editor-head h2 { margin: 0 0 2px; font-size: 18px; color: #1e3a8a; }
.ikb-editor-sub { font-size: 12px; color: #9ca3af; }
.ikb-editor-actions { display: flex; gap: 6px; }
.ikb-editor-actions button { padding: 6px 12px; border: 1px solid #d8dde6; background: #fff; border-radius: 6px; cursor: pointer; font-size: 12px; color: #4b5563; }
.ikb-editor-actions button:hover { border-color: #1e3a8a; color: #1e3a8a; }
.ikb-empty { padding: 60px; text-align: center; color: #9ca3af; background: #fff; border-radius: 10px; }

.ikb-breakdown { background: #fff; border: 1px solid #eceff4; border-radius: 10px; margin-bottom: 12px; overflow: hidden; }
.ikb-bd-head { display: flex; align-items: baseline; gap: 10px; padding: 10px 14px; border-bottom: 1px solid #f3f4f6; }
.ikb-bd-title { font-size: 13px; color: #374151; font-weight: 700; }
.ikb-bd-hint { font-size: 11px; color: #9ca3af; }
.ikb-bd-item { border-bottom: 1px solid #f3f4f6; }
.ikb-bd-item:last-child { border-bottom: none; }
.ikb-bd-toggle { display: flex; align-items: center; gap: 10px; width: 100%; padding: 9px 14px; border: none; background: none; cursor: pointer; text-align: left; }
.ikb-bd-toggle:hover { background: #f8f9fc; }
.ikb-bd-name { font-size: 13px; color: #1f2937; font-weight: 600; white-space: nowrap; }
.ikb-bd-mantra { flex: 1; font-size: 11px; color: #9ca3af; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.ikb-bd-level { font-size: 11px; color: #1e3a8a; background: #eef2ff; border-radius: 10px; padding: 2px 8px; white-space: nowrap; }
.ikb-bd-arrow { font-size: 11px; color: #1e3a8a; white-space: nowrap; }
.ikb-bd-body { padding: 4px 14px 14px; background: #fbfcfe; }
.ikb-bd-step { position: relative; padding: 10px 0 10px 14px; border-left: 2px solid #c7d2e8; margin: 8px 0; }
.ikb-bd-step-title { font-size: 13px; color: #1e3a8a; font-weight: 600; margin-bottom: 6px; }
.ikb-bd-row { display: flex; gap: 8px; font-size: 12px; line-height: 1.6; color: #4b5563; margin: 3px 0; }
.ikb-bd-label { flex-shrink: 0; width: 52px; color: #9ca3af; }
.ikb-bd-tpl { color: #1f2937; background: #eef2ff; border-radius: 4px; padding: 0 5px; }
.ikb-bd-pit { color: #b91c1c; }
.ikb-bd-empty { font-size: 12px; color: #9ca3af; padding: 12px 0; }
.ikb-bd-practice { margin-top: 8px; padding: 7px 16px; border: 1px solid #1e3a8a; background: #1e3a8a; color: #fff; border-radius: 6px; cursor: pointer; font-size: 12px; }
.ikb-bd-practice:hover { background: #1e40af; }

@media (max-width: 900px) {
  .ikb-layout { flex-direction: column; }
  .ikb-tree { flex: auto; width: 100%; position: static; max-height: none; }
}
</style>
