<script setup lang="ts">
import { onBeforeUnmount, ref, watch } from 'vue'
import { marked } from 'marked'
import { repairGfmTables } from '@/lib/repairGfmTables'

const props = defineProps<{
  markdown: string
}>()

marked.setOptions({ breaks: true, gfm: true })

const html = ref('')
const rendering = ref(false)
let renderToken = 0
let idleId: number | null = null

function cancelIdle() {
  if (idleId != null && typeof cancelIdleCallback !== 'undefined') {
    cancelIdleCallback(idleId)
    idleId = null
  }
}

async function scheduleRender() {
  cancelIdle()
  const token = ++renderToken
  const md = (props.markdown || '').trim()

  if (!md) {
    html.value = ''
    rendering.value = false
    return
  }

  rendering.value = true
  html.value = ''

  await new Promise<void>((resolve) => {
    const run = () => {
      idleId = null
      resolve()
    }
    if (typeof requestIdleCallback !== 'undefined') {
      idleId = requestIdleCallback(run, { timeout: 400 })
    } else {
      setTimeout(run, 16)
    }
  })

  if (token !== renderToken) return

  // 大文档再让出一帧，避免「页面无响应」
  if (md.length > 6000) {
    await new Promise((r) => setTimeout(r, 0))
  }
  if (token !== renderToken) return

  try {
    const normalized = repairGfmTables(md)
    html.value = marked.parse(normalized, { async: false }) as string
  } catch {
    html.value = '<p class="sl-review-empty">复盘内容渲染失败</p>'
  } finally {
    if (token === renderToken) rendering.value = false
  }
}

watch(
  () => props.markdown,
  () => {
    void scheduleRender()
  },
  { immediate: true },
)

onBeforeUnmount(() => {
  renderToken += 1
  cancelIdle()
})
</script>

<template>
  <div class="sl-review-reader">
    <p v-if="rendering" class="sl-review-loading">正在渲染复盘…</p>
    <div v-if="html && !rendering" class="sl-review-body" v-html="html" />
    <p v-else-if="!rendering && !html" class="sl-review-empty">暂无复盘内容</p>
  </div>
</template>

<style scoped>
.sl-review-reader {
  min-width: 0;
  font-size: 14px;
  line-height: 1.65;
  color: #1f2937;
}

.sl-review-loading {
  margin: 0;
  padding: 12px 0;
  color: #6b7280;
  font-size: 13px;
}

.sl-review-empty {
  margin: 0;
  color: #6b7280;
}

.sl-review-body :deep(h1),
.sl-review-body :deep(h2),
.sl-review-body :deep(h3),
.sl-review-body :deep(h4) {
  margin: 1.1em 0 0.5em;
  line-height: 1.35;
}

.sl-review-body :deep(p) {
  margin: 0.5em 0;
}

.sl-review-body :deep(ul),
.sl-review-body :deep(ol) {
  margin: 0.4em 0;
  padding-left: 1.4em;
}

.sl-review-body :deep(table) {
  width: 100%;
  border-collapse: collapse;
  font-size: 13px;
  display: block;
  overflow-x: auto;
  margin: 0.8em 0;
}

.sl-review-body :deep(th),
.sl-review-body :deep(td) {
  border: 1px solid #e5e7eb;
  padding: 8px 10px;
  vertical-align: top;
  min-width: 80px;
}

.sl-review-body :deep(th) {
  background: #f3f4f6;
  font-weight: 600;
}

.sl-review-body :deep(tr:nth-child(even) td) {
  background: #fafafa;
}

.sl-review-body :deep(code) {
  font-size: 0.92em;
  background: #f3f4f6;
  padding: 1px 4px;
  border-radius: 4px;
}

.sl-review-body :deep(blockquote) {
  margin: 0.6em 0;
  padding-left: 12px;
  border-left: 3px solid #dbeafe;
  color: #374151;
}
</style>
