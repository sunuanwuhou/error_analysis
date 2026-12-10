<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { shenlunApi, SHENLUN_PAIN_TAGS, type ShenlunCustomNode, type SourceRecord, type SourceReview } from '@/api/shenlun'
import { nodeIdToRouteQuery, shenlunNodeTitle } from '@/data/shenlunTree'
import { readKnowledgeTreeCache } from '@/lib/shenlunLocalCache'

import ShenlunReviewReader from '@/components/shenlun/ShenlunReviewReader.vue'

const route = useRoute()
const router = useRouter()

const sourceId = computed(() => String(route.params.sourceId || ''))
const loading = ref(true)
const error = ref<string | null>(null)
const source = ref<SourceRecord | null>(null)
const review = ref<SourceReview | null>(null)

const editOpen = ref(false)
const editMd = ref('')
const editTags = ref<string[]>([])
const editSaving = ref(false)
const editError = ref<string | null>(null)

const customNodes = ref<ShenlunCustomNode[]>([])

const nodeTitle = computed(() => shenlunNodeTitle(source.value?.node_id ?? '', customNodes.value))

const paperMeta = computed(() => {
  const s = source.value
  if (!s) return ''
  return [s.paper_year, s.paper_province, s.paper_suite_type]
    .map((x) => (x ?? '').trim())
    .filter(Boolean)
    .join(' · ')
})

const reviewRenderReady = ref(false)
let reviewRenderIdle: number | null = null

function scheduleReviewRender() {
  reviewRenderReady.value = false
  if (reviewRenderIdle != null && typeof cancelIdleCallback !== 'undefined') {
    cancelIdleCallback(reviewRenderIdle)
  }
  const start = () => {
    reviewRenderIdle = null
    reviewRenderReady.value = true
  }
  if (typeof requestIdleCallback !== 'undefined') {
    reviewRenderIdle = requestIdleCallback(start, { timeout: 600 })
  } else {
    setTimeout(start, 50)
  }
}

async function loadAll() {
  const id = sourceId.value
  if (!id) {
    error.value = '缺少题目 id'
    loading.value = false
    return
  }
  loading.value = true
  error.value = null
  try {
    const detail = await shenlunApi.getSource(id)
    source.value = detail.source
    try {
      review.value = await shenlunApi.getSourceReview(id)
    } catch {
      review.value = null
    }
  } catch (e) {
    error.value = (e as Error).message
    source.value = null
    review.value = null
  } finally {
    loading.value = false
    if (review.value?.review_md?.trim()) {
      scheduleReviewRender()
    } else {
      reviewRenderReady.value = true
    }
  }
}

function hydrateCustomNodes() {
  const cached = readKnowledgeTreeCache()
  if (cached?.custom_nodes) {
    customNodes.value = cached.custom_nodes
  }
}

onMounted(() => {
  hydrateCustomNodes()
  void loadAll()
})

watch(sourceId, () => {
  reviewRenderReady.value = false
  void loadAll()
})

function goHub() {
  const nodeId = source.value?.node_id ?? ''
  void router.push({
    name: 'ShenlunHub',
    query: nodeId ? { node: nodeIdToRouteQuery(nodeId) } : {},
  })
}

function openEditReview() {
  editMd.value = review.value?.review_md ?? ''
  editTags.value = [...(review.value?.pain_tags ?? [])]
  editError.value = null
  editOpen.value = true
}

function closeEditReview() {
  editOpen.value = false
}

function toggleEditTag(tag: string) {
  const set = new Set(editTags.value)
  if (set.has(tag)) set.delete(tag)
  else set.add(tag)
  editTags.value = [...set]
}

async function saveReview() {
  const id = sourceId.value
  const md = editMd.value.trim()
  if (!md) {
    editError.value = '请粘贴批改 Markdown 全文'
    return
  }
  editSaving.value = true
  editError.value = null
  try {
    review.value = await shenlunApi.upsertSourceReview(id, {
      review_md: md,
      pain_tags: editTags.value,
    })
    closeEditReview()
    scheduleReviewRender()
  } catch (e) {
    editError.value = (e as Error).message
  } finally {
    editSaving.value = false
  }
}
</script>

<template>
  <div class="sd-page">
    <header class="sd-header">
      <button type="button" class="btn-link sd-back" @click="goHub">← 返回知识点</button>
      <div class="sd-header-meta">
        <span v-if="nodeTitle" class="sd-node-chip">{{ nodeTitle }}</span>
        <span v-if="paperMeta" class="sd-paper-meta">{{ paperMeta }}</span>
      </div>
    </header>

    <p v-if="loading" class="sd-muted">正在加载…</p>
    <p v-else-if="error" class="sd-error">{{ error }}</p>

    <template v-else-if="source">
      <div class="sd-question-bar">
        <h2 class="sd-question-bar-title">题干</h2>
        <p class="sd-question-bar-text">{{ source.question_text_raw || '（无题干）' }}</p>
      </div>

      <div class="sd-split">
        <aside class="sd-pane sd-pane--left">
          <h2 class="sd-pane-title">原文</h2>
          <pre class="sd-text sd-text--pre">{{ source.material_text_raw || '（无材料）' }}</pre>
        </aside>

        <section class="sd-pane sd-pane--right">
          <div class="sd-pane-head">
            <h2 class="sd-pane-title">复盘</h2>
            <button type="button" class="btn btn-primary sd-edit-btn" @click="openEditReview">
              {{ review ? '编辑复盘' : '粘贴批改' }}
            </button>
          </div>

          <div v-if="review?.pain_tags?.length" class="sd-tags">
            <span v-for="tag in review.pain_tags" :key="tag" class="sd-pain-tag">{{ tag }}</span>
            <span v-if="review.wrong_count > 0" class="sd-wrong-count">易错 {{ review.wrong_count }} 次</span>
          </div>

          <ShenlunReviewReader
            v-if="reviewRenderReady && review?.review_md"
            class="sd-review-reader"
            :markdown="review.review_md"
          />
          <p v-else-if="review?.review_md" class="sd-muted">正在准备复盘渲染…</p>
          <p v-else class="sd-empty">还没有复盘内容。点击「粘贴批改」录入 Markdown 全文。</p>
        </section>
      </div>
    </template>

    <div v-if="editOpen" class="sd-modal-backdrop" @click.self="closeEditReview">
      <div class="sd-modal" role="dialog">
        <div class="sd-modal-head">
          <h3>粘贴批改 Markdown</h3>
          <button type="button" class="sd-modal-close" @click="closeEditReview">×</button>
        </div>
        <textarea
          v-model="editMd"
          class="sd-modal-textarea"
          rows="14"
          placeholder="粘贴整份批改 Markdown（含贴脸对比、痛点归纳等）…"
        />
        <div class="sd-modal-tags">
          <span class="sd-modal-tags-label">痛点类型：</span>
          <button
            v-for="tag in SHENLUN_PAIN_TAGS"
            :key="tag"
            type="button"
            class="sd-pain-tag sd-pain-tag--toggle"
            :class="{ active: editTags.includes(tag) }"
            @click="toggleEditTag(tag)"
          >
            {{ tag }}
          </button>
        </div>
        <p v-if="editError" class="sd-error">{{ editError }}</p>
        <div class="sd-modal-actions">
          <button type="button" class="btn btn-ghost" @click="closeEditReview">取消</button>
          <button type="button" class="btn btn-primary" :disabled="editSaving" @click="saveReview">
            {{ editSaving ? '保存中…' : '保存复盘' }}
          </button>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.sd-page {
  width: 100%;
  max-width: none;
  height: 100%;
  margin: 0;
  padding: 16px clamp(12px, 2vw, 20px) 12px;
  box-sizing: border-box;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  font-family: 'PingFang SC', 'Hiragino Sans GB', 'Microsoft YaHei', 'Segoe UI', sans-serif;
  color: #1a1a2e;
}

.sd-header {
  flex-shrink: 0;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px 16px;
  margin-bottom: 12px;
}

.sd-back {
  border: none;
  background: none;
  color: #2563eb;
  font-size: 14px;
  cursor: pointer;
  padding: 0;
}

.sd-header-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
}

.sd-node-chip {
  padding: 2px 10px;
  border-radius: 999px;
  background: #eef2ff;
  color: #3730a3;
  font-size: 12px;
  font-weight: 600;
}

.sd-paper-meta {
  font-size: 13px;
  color: #6b7280;
}

.sd-question-bar {
  flex-shrink: 0;
  margin-bottom: 12px;
  padding: 12px 16px;
  border: 1px solid #e5e7eb;
  border-radius: 10px;
  background: #fff;
}

.sd-question-bar-title {
  margin: 0 0 6px;
  font-size: 13px;
  font-weight: 600;
  color: #6b7280;
}

.sd-question-bar-text {
  margin: 0;
  font-size: 15px;
  line-height: 1.6;
  white-space: pre-wrap;
  word-break: break-word;
}

.sd-split {
  flex: 1;
  min-height: 0;
  display: grid;
  grid-template-columns: 1fr 1fr;
  border: 1px solid #e5e7eb;
  border-radius: 12px;
  overflow: hidden;
  background: #fff;
}

.sd-pane {
  min-height: 0;
  overflow-y: auto;
  overflow-x: hidden;
  overscroll-behavior: contain;
  -webkit-overflow-scrolling: touch;
  padding: 16px 18px;
}

.sd-pane--left {
  border-right: 1px solid #e5e7eb;
  background: #f8fafc;
}

.sd-pane--right {
  background: #fff;
}

.sd-pane-title {
  margin: 0 0 12px;
  font-size: 16px;
  font-weight: 700;
}

.sd-pane-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 10px;
}

.sd-pane-head .sd-pane-title {
  margin-bottom: 0;
}

.sd-review-reader :deep(.sl-review-reader) {
  padding: 0;
  border: none;
  border-radius: 0;
  background: transparent;
}

.sd-text {
  font-size: 15px;
  line-height: 1.65;
  white-space: pre-wrap;
  word-break: break-word;
}

.sd-text--pre {
  margin: 0;
  font-family: inherit;
}

.sd-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 12px;
}

.sd-pain-tag {
  display: inline-block;
  padding: 2px 8px;
  border-radius: 999px;
  background: #fef3c7;
  color: #92400e;
  font-size: 11px;
  font-weight: 600;
}

.sd-pain-tag--toggle {
  border: 1px solid #fcd34d;
  cursor: pointer;
  background: #fffbeb;
}

.sd-pain-tag--toggle.active {
  background: #fbbf24;
  color: #78350f;
}

.sd-wrong-count {
  font-size: 12px;
  color: #b91c1c;
}

.sd-empty {
  margin: 0;
  padding: 24px;
  text-align: center;
  color: #6b7280;
  background: #f9fafb;
  border-radius: 8px;
}

.sd-muted {
  color: #6b7280;
}

.sd-error {
  color: #b91c1c;
  font-size: 14px;
}

.sd-edit-btn {
  font-size: 13px;
}

.btn-ghost {
  padding: 6px 14px;
  border: 1px solid #d1d5db;
  border-radius: 8px;
  background: #fff;
  color: #374151;
  font-size: 13px;
  cursor: pointer;
}

.btn-primary {
  padding: 6px 14px;
  border: none;
  border-radius: 8px;
  background: #2563eb;
  color: #fff;
  font-size: 13px;
  cursor: pointer;
}

.sd-modal-backdrop {
  position: fixed;
  inset: 0;
  z-index: 1000;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 20px;
  background: rgb(15 23 42 / 0.45);
}

.sd-modal {
  width: min(720px, 100%);
  max-height: min(90vh, 860px);
  overflow: auto;
  padding: 20px 22px;
  border-radius: 14px;
  background: #fff;
  box-shadow: 0 20px 50px rgb(15 23 42 / 0.2);
}

.sd-modal-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 12px;
}

.sd-modal-head h3 {
  margin: 0;
  font-size: 18px;
}

.sd-modal-close {
  border: none;
  background: transparent;
  font-size: 24px;
  cursor: pointer;
  color: #6b7280;
}

.sd-modal-textarea {
  width: 100%;
  box-sizing: border-box;
  padding: 10px 12px;
  border: 1px solid #d1d5db;
  border-radius: 8px;
  font-family: ui-monospace, Consolas, monospace;
  font-size: 12px;
  line-height: 1.5;
  resize: vertical;
}

.sd-modal-tags {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin: 12px 0;
}

.sd-modal-tags-label {
  font-size: 13px;
  color: #374151;
}

.sd-modal-actions {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
  margin-top: 12px;
}

@media (max-width: 900px) {
  .sd-split {
    grid-template-columns: 1fr;
    grid-template-rows: minmax(200px, 42vh) minmax(200px, 1fr);
  }

  .sd-pane--left {
    border-right: none;
    border-bottom: 1px solid #e5e7eb;
  }
}
</style>
