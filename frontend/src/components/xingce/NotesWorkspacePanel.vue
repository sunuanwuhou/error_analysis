<script setup lang="ts">
import { ref } from 'vue'
import { useXingceStore } from '@/stores/xingceStore'
import KnowledgeWorkspacePanel from './KnowledgeWorkspacePanel.vue'

const store = useXingceStore()
const workspaceRef = ref<InstanceType<typeof KnowledgeWorkspacePanel> | null>(null)
const notesLayoutMode = ref<'list' | 'note'>('note')

const emit = defineEmits<{
  startQuiz: [mode: 'daily' | 'full' | 'review' | 'retrain']
  startRandomNote: []
  openImport: []
  openGlobalSearch: []
  openAddForNode: [nodeId: string]
}>()

function onClearNotes() {
  store.clearActiveKnowledgeNote()
}

function onDeleteKnowledgeNode() {
  const id = store.activeNodeId
  if (!id) return
  store.deleteKnowledgeNode(id)
}

function enterNoteEdit() {
  workspaceRef.value?.startEdit()
}

defineExpose({ enterNoteEdit })
</script>

<template>
  <div class="notes-area">
    <div class="notes-header">
      <h2>学习笔记</h2>
      <div class="notes-header-actions">
        <button
          type="button"
          class="btn btn-primary"
          data-testid="practice-random-note"
          @click="emit('startRandomNote')"
        >
          随机笔记复习
        </button>
        <button type="button" class="btn btn-secondary" @click="enterNoteEdit">写笔记</button>
        <button type="button" class="btn btn-secondary" @click="emit('openGlobalSearch')">全局搜索</button>
        <details class="notes-more-actions">
          <summary>更多</summary>
          <div class="notes-more-panel">
            <button type="button" class="btn btn-secondary" @click="emit('startQuiz', 'full')">全量练习</button>
            <button type="button" class="btn btn-secondary" @click="emit('openImport')">导入错题</button>
            <button
              type="button"
              class="btn btn-secondary del-node"
              title="删除当前选中的叶子知识点（有子节点或直属错题时不可删）"
              :disabled="!store.activeNodeId"
              @click="onDeleteKnowledgeNode"
            >
              删除知识点
            </button>
            <button type="button" class="btn btn-secondary" @click="onClearNotes">清空</button>
          </div>
        </details>
      </div>
    </div>
    <div
      id="notesContent"
      class="notes-content knowledge-notes-active"
      :class="{
        'knowledge-workspace-list-mode': notesLayoutMode === 'list',
        'knowledge-workspace-note-mode': notesLayoutMode === 'note',
      }"
    >
      <KnowledgeWorkspacePanel
        ref="workspaceRef"
        @layout-mode="notesLayoutMode = $event"
        @open-import="emit('openImport')"
        @open-global-search="emit('openGlobalSearch')"
        @open-add-for-node="emit('openAddForNode', $event)"
      />
    </div>
  </div>
</template>

<style scoped>
.notes-header-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  justify-content: flex-end;
}
.notes-more-actions {
  position: relative;
}
.notes-more-actions > summary {
  appearance: none;
  list-style: none;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border: 1px solid #d9dee5;
  background: #fff;
  color: #475569;
  border-radius: 6px;
  padding: 6px 12px;
  font-size: 13px;
  cursor: pointer;
  user-select: none;
}
.notes-more-actions > summary::-webkit-details-marker {
  display: none;
}
.notes-more-actions > summary:hover {
  background: #f8fafc;
}
.notes-more-panel {
  position: absolute;
  top: calc(100% + 6px);
  right: 0;
  z-index: 60;
  min-width: 150px;
  padding: 6px;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  background: #fff;
  box-shadow: 0 12px 28px rgba(15, 23, 42, 0.14);
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.del-node:not(:disabled) {
  border-color: #fecaca;
  color: #b91c1c;
}
.del-node:not(:disabled):hover {
  background: #fef2f2;
}
.notes-content {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}
</style>
