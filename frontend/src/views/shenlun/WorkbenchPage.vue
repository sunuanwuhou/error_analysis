<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { useShenlunStore } from '@/stores/shenlunStore'
import { shenlunApi, type ShenlunCustomNode } from '@/api/shenlun'
import {
  sourceSelectNodes,
  shenlunNodeTitle,
  nodeIdToRouteQuery,
} from '@/data/shenlunTree'
import { readKnowledgeTreeCache } from '@/lib/shenlunLocalCache'

const store = useShenlunStore()
const router = useRouter()
const route = useRoute()

const customNodes = ref<ShenlunCustomNode[]>([])
const flatNodes = ref(sourceSelectNodes([]))

watch(
  () => route.query,
  (q) => {
    store.bootstrapFromRoute(q as Record<string, unknown>)
  },
  { immediate: true },
)

onMounted(async () => {
  const cached = readKnowledgeTreeCache()
  if (cached?.custom_nodes) {
    customNodes.value = cached.custom_nodes
  } else {
    try {
      const treeRes = await shenlunApi.getKnowledgeTree()
      customNodes.value = treeRes.custom_nodes ?? []
    } catch {
      /* offline or unauthenticated */
    }
  }
  flatNodes.value = sourceSelectNodes(customNodes.value)
})

function onNodeChange(ev: Event) {
  store.selectedNodeId = (ev.target as HTMLSelectElement).value
}

function goHub() {
  void router.push({
    name: 'ShenlunHub',
    query: { node: nodeIdToRouteQuery(store.selectedNodeId) },
  })
}

async function handleSave() {
  const rec = await store.saveSource()
  if (!rec) return
  const nodeId = rec.node_id || store.selectedNodeId
  store.resetInput()
  void router.replace({
    name: 'ShenlunHub',
    query: {
      node: nodeIdToRouteQuery(nodeId),
      saved: '1',
    },
  })
}
</script>

<template>
  <div class="wb-page">
    <header class="wb-header">
      <div class="wb-header-nav">
        <button type="button" class="btn-link wb-back" @click="goHub">← 返回列表</button>
        <span class="wb-node-chip">{{ shenlunNodeTitle(store.selectedNodeId, customNodes) }}</span>
      </div>
      <div class="wb-header-main">
        <h1 class="wb-title">录入题目</h1>
        <span v-if="store.sourceLoading" class="wb-status saving">保存中…</span>
      </div>
    </header>

    <section class="wb-section wb-paper-card">
      <label class="wb-label">套卷信息（可选）</label>
      <div class="wb-paper-grid">
        <label class="wb-field">
          <span class="wb-field-lab">年份</span>
          <input
            v-model="store.paperYear"
            type="text"
            class="wb-input"
            placeholder="如 2024"
          />
        </label>
        <label class="wb-field">
          <span class="wb-field-lab">省份</span>
          <input
            v-model="store.paperProvince"
            type="text"
            class="wb-input"
            placeholder="如 江苏"
          />
        </label>
        <label class="wb-field">
          <span class="wb-field-lab">试卷类型</span>
          <input
            v-model="store.paperSuiteType"
            type="text"
            class="wb-input"
            placeholder="如 行政执法卷、申论一"
          />
        </label>
        <label class="wb-field">
          <span class="wb-field-lab">知识点</span>
          <select
            class="wb-select"
            :value="store.selectedNodeId"
            :disabled="store.sourceLoading"
            @change="onNodeChange"
          >
            <option value="">未分类</option>
            <option v-for="opt in flatNodes" :key="opt.id" :value="opt.id">{{ opt.title }}</option>
          </select>
        </label>
      </div>
    </section>

    <section class="wb-section">
      <label class="wb-label">题目</label>
      <textarea
        v-model="store.questionText"
        class="wb-textarea wb-textarea--question"
        placeholder="粘贴题目要求，例如：根据材料，概括…存在的主要问题。"
      />
    </section>

    <section class="wb-section">
      <label class="wb-label">材料</label>
      <textarea
        v-model="store.materialText"
        class="wb-textarea wb-textarea--material"
        placeholder="粘贴完整材料文本"
      />
    </section>

    <div class="wb-actions">
      <button type="button" class="btn btn-ghost" @click="goHub">取消</button>
      <button
        type="button"
        class="btn btn-primary"
        :disabled="!store.questionText.trim() || !store.materialText.trim() || store.sourceLoading"
        @click="handleSave"
      >
        {{ store.sourceLoading ? '保存中…' : '保存题目' }}
      </button>
    </div>
    <p v-if="store.sourceError" class="wb-error">{{ store.sourceError }}</p>
  </div>
</template>

<style scoped>
.wb-page {
  max-width: 860px;
  height: 100%;
  margin: 0 auto;
  padding: 32px 20px 80px;
  box-sizing: border-box;
  overflow-y: auto;
  font-family: 'PingFang SC', 'Hiragino Sans GB', 'Microsoft YaHei', 'Segoe UI', sans-serif;
  color: #1a1a2e;
}

.wb-header {
  display: flex;
  flex-direction: column;
  gap: 10px;
  margin-bottom: 28px;
}

.wb-header-nav {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}

.wb-node-chip {
  font-size: 12px;
  color: #374151;
  background: #f3f4f6;
  padding: 4px 10px;
  border-radius: 999px;
}

.wb-header-main {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
}

.wb-back {
  border: none;
  background: none;
  color: #2563eb;
  font-size: 14px;
  cursor: pointer;
  padding: 0;
}

.wb-title {
  font-size: 22px;
  font-weight: 700;
  margin: 0;
  flex: 1;
}

.wb-status {
  font-size: 12px;
  padding: 3px 8px;
  border-radius: 4px;
}

.wb-status.saving {
  background: #fff8e1;
  color: #f57f17;
}

.wb-section {
  margin-bottom: 20px;
}

.wb-paper-card {
  border: 1px solid #e5e7eb;
  border-radius: 10px;
  padding: 14px 16px;
  background: #fafafa;
}

.wb-label {
  display: block;
  font-size: 14px;
  font-weight: 600;
  margin-bottom: 8px;
  color: #374151;
}

.wb-paper-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(160px, 1fr));
  gap: 12px;
}

.wb-field {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.wb-field-lab {
  font-size: 12px;
  color: #6b7280;
}

.wb-input,
.wb-select {
  font-size: 14px;
  padding: 8px 10px;
  border: 1px solid #d1d5db;
  border-radius: 6px;
  background: #fff;
  color: #1f2937;
}

.wb-textarea {
  width: 100%;
  box-sizing: border-box;
  font-size: 14px;
  line-height: 1.55;
  padding: 12px;
  border: 1px solid #d1d5db;
  border-radius: 8px;
  resize: vertical;
  font-family: inherit;
}

.wb-textarea--question {
  min-height: 88px;
}

.wb-textarea--material {
  min-height: 280px;
}

.wb-actions {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
  margin-top: 8px;
}

.wb-error {
  margin-top: 12px;
  font-size: 13px;
  color: #dc2626;
}
</style>
