<script setup lang="ts">
import { onMounted, ref } from 'vue'
import {
  interviewBoostApi as api,
  type ReferenceDoc,
} from '@/api/interviewBoost'
import { track } from '@/api/activityTracker'

const docs = ref<ReferenceDoc[]>([])
const loading = ref(true)
const msg = ref('')

function formatSize(n: number): string {
  if (!n || n < 0) return '—'
  if (n < 1024) return `${n} B`
  if (n < 1024 * 1024) return `${Math.round(n / 1024)} KB`
  return `${(n / (1024 * 1024)).toFixed(1)} MB`
}

function extLabel(ext: string): string {
  const e = (ext || '').toLowerCase()
  if (e === 'pdf') return 'PDF'
  if (e === 'docx' || e === 'doc') return 'DOC'
  return (e || 'FILE').slice(0, 4).toUpperCase()
}

function extClass(ext: string): string {
  const e = (ext || '').toLowerCase()
  return e === 'pdf' ? 'ref-tag ref-tag-pdf' : 'ref-tag ref-tag-doc'
}

function onDownload(d: ReferenceDoc) {
  track('reference_download', { id: d.id })
}

async function load() {
  loading.value = true
  msg.value = ''
  try {
    const res = await api.listReferences()
    docs.value = res.docs || []
  } catch (e) {
    msg.value = e instanceof Error ? e.message : String(e)
  } finally {
    loading.value = false
  }
}

onMounted(load)
</script>

<template>
  <section class="references-view">
    <div class="ref-head">
      <h2 class="ref-title">备考资料</h2>
      <span class="ref-sub">共 {{ docs.length }} 份 · 仅供下载</span>
    </div>

    <div v-if="loading" class="ref-state">正在加载资料…</div>
    <div v-else-if="msg" class="ref-state ref-state-err">
      加载失败：{{ msg }}
      <button type="button" class="ref-retry" @click="load">重试</button>
    </div>
    <div v-else-if="docs.length === 0" class="ref-state">暂无可下载资料</div>

    <div v-else class="ref-list">
      <div v-for="d in docs" :key="d.id" class="ref-item">
        <span :class="extClass(d.ext)" class="ref-badge">{{ extLabel(d.ext) }}</span>
        <div class="ref-info">
          <div class="ref-name" :title="d.title">{{ d.title }}</div>
          <div class="ref-meta">{{ formatSize(d.size_bytes) }}</div>
        </div>
        <a
          class="ref-download"
          :href="api.referenceDownloadUrl(d.id)"
          :download="d.title"
          @click="onDownload(d)"
        >
          <svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true">
            <path d="M8 2v8m0 0 3-3m-3 3L5 7M2.5 12.5v1h11v-1" />
          </svg>
          下载
        </a>
      </div>
    </div>
  </section>
</template>

<style scoped>
.references-view {
  padding: 20px 24px;
  max-width: 900px;
}
.ref-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  margin-bottom: 16px;
}
.ref-title {
  font-size: 16px;
  font-weight: 700;
  color: #1e3a8a;
  margin: 0;
}
.ref-sub {
  font-size: 12px;
  color: #6b7280;
}
.ref-state {
  padding: 40px 0;
  text-align: center;
  color: #6b7280;
  font-size: 14px;
}
.ref-state-err {
  color: #b91c1c;
}
.ref-retry {
  margin-left: 8px;
  padding: 3px 10px;
  font-size: 13px;
  cursor: pointer;
}
.ref-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.ref-item {
  display: flex;
  align-items: center;
  gap: 14px;
  padding: 14px 16px;
  background: #fff;
  border: 1px solid #e8eaef;
  border-radius: 10px;
  box-shadow: 0 1px 2px rgba(30, 58, 138, 0.03);
}
.ref-badge {
  flex: none;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 40px;
  height: 40px;
  border-radius: 8px;
  font-size: 12px;
  font-weight: 700;
}
.ref-tag-pdf {
  background: #fef2f2;
  color: #b91c1c;
}
.ref-tag-doc {
  background: #eff6ff;
  color: #1d4ed8;
}
.ref-info {
  min-width: 0;
  flex: 1;
}
.ref-name {
  font-size: 14px;
  font-weight: 600;
  color: #1f2937;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.ref-meta {
  font-size: 12px;
  color: #9ca3af;
  margin-top: 3px;
}
.ref-download {
  flex: none;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 6px 14px;
  border: 1px solid #d8dee9;
  border-radius: 8px;
  background: #fff;
  color: #1f2937;
  font-size: 13px;
  font-weight: 600;
  text-decoration: none;
  cursor: pointer;
}
.ref-download:hover {
  background: #f1f5fb;
  border-color: #1e3a8a;
  color: #1e3a8a;
}
</style>
