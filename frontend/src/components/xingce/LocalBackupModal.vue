<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { xingceApi, type LocalBackupItem } from '@/api/xingce'
import { useXingceStore } from '@/stores/xingceStore'

const emit = defineEmits<{ close: [] }>()
const store = useXingceStore()

const loading = ref(false)
const creating = ref(false)
const deleting = ref(false)
const items = ref<LocalBackupItem[]>([])
const selectedIds = ref<string[]>([])
const err = ref('')

const allSelected = computed(() => items.value.length > 0 && selectedIds.value.length === items.value.length)
const someSelected = computed(() => selectedIds.value.length > 0 && selectedIds.value.length < items.value.length)

async function loadItems() {
  loading.value = true
  err.value = ''
  try {
    const res = await xingceApi.listLocalBackups()
    items.value = res.items ?? []
    const valid = new Set(items.value.map((it) => it.id))
    selectedIds.value = selectedIds.value.filter((id) => valid.has(id))
  } catch (e) {
    err.value = String(e)
  } finally {
    loading.value = false
  }
}

async function createBackup() {
  creating.value = true
  try {
    await xingceApi.createLocalBackup({ kind: 'manual', label: '手动备份' })
    await loadItems()
  } finally {
    creating.value = false
  }
}

async function restoreBackup(item: LocalBackupItem) {
  if (!confirm(`恢复备份 ${item.label || item.id}？`)) return
  await xingceApi.restoreLocalBackup(item.id, true)
  await store.load({ force: true })
  emit('close')
}

async function removeBackup(item: LocalBackupItem) {
  if (!confirm(`删除备份 ${item.label || item.id}？`)) return
  await xingceApi.deleteLocalBackup(item.id)
  selectedIds.value = selectedIds.value.filter((id) => id !== item.id)
  await loadItems()
}

async function removeSelected() {
  const ids = selectedIds.value.slice()
  if (!ids.length) return
  if (!confirm(`确认删除选中的 ${ids.length} 份备份？`)) return
  deleting.value = true
  try {
    for (const id of ids) {
      await xingceApi.deleteLocalBackup(id)
    }
    selectedIds.value = []
    await loadItems()
  } finally {
    deleting.value = false
  }
}

function toggleOne(id: string, checked: boolean) {
  if (checked) {
    if (!selectedIds.value.includes(id)) selectedIds.value = [...selectedIds.value, id]
  } else {
    selectedIds.value = selectedIds.value.filter((x) => x !== id)
  }
}

function toggleAll(checked: boolean) {
  selectedIds.value = checked ? items.value.map((it) => it.id) : []
}

function downloadBackup(item: LocalBackupItem) {
  const a = document.createElement('a')
  a.href = `/api/local-backups/${encodeURIComponent(item.id)}/download`
  a.target = '_blank'
  a.rel = 'noopener'
  a.click()
}

function fmtTime(t?: string): string {
  if (!t) return '-'
  return t.replace('T', ' ').slice(0, 16)
}

onMounted(loadItems)
</script>

<template>
  <Teleport to="body">
    <div class="lb-backdrop" @click.self="emit('close')">
      <div class="lb-modal">
        <div class="lb-header">
          <span>备份数据列表</span>
          <div class="lb-header-actions">
            <button class="lb-create" :disabled="creating || deleting" @click="createBackup">
              {{ creating ? '创建中…' : '创建备份' }}
            </button>
            <button
              class="lb-create danger"
              :disabled="!selectedIds.length || deleting"
              @click="removeSelected"
            >
              {{ deleting ? '删除中…' : selectedIds.length ? `批量删除(${selectedIds.length})` : '批量删除' }}
            </button>
            <button class="lb-close" @click="emit('close')">×</button>
          </div>
        </div>
        <div class="lb-body">
          <div v-if="loading" class="lb-empty">加载中…</div>
          <div v-else-if="err" class="lb-empty lb-err">{{ err }}</div>
          <div v-else-if="!items.length" class="lb-empty">暂无备份</div>
          <div v-else class="lb-list">
            <label class="lb-select-all">
              <input
                type="checkbox"
                :checked="allSelected"
                :indeterminate.prop="someSelected"
                :disabled="deleting"
                @change="toggleAll(($event.target as HTMLInputElement).checked)"
              />
              全选
            </label>
            <div v-for="it in items" :key="it.id" class="lb-item">
              <label class="lb-check">
                <input
                  type="checkbox"
                  :checked="selectedIds.includes(it.id)"
                  :disabled="deleting"
                  @change="toggleOne(it.id, ($event.target as HTMLInputElement).checked)"
                />
              </label>
              <div class="lb-main">
                <div class="lb-title">{{ it.label || it.kind || '备份' }}</div>
                <div class="lb-meta">
                  <span>ID: {{ it.id }}</span>
                  <span>时间: {{ fmtTime(it.updatedAt || it.createdAt) }}</span>
                  <span>错题: {{ it.summary?.errorCount ?? '-' }}</span>
                </div>
              </div>
              <div class="lb-actions">
                <button class="lb-btn" :disabled="deleting" @click="downloadBackup(it)">下载</button>
                <button class="lb-btn" :disabled="deleting" @click="restoreBackup(it)">恢复</button>
                <button class="lb-btn danger" :disabled="deleting" @click="removeBackup(it)">删除</button>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.lb-backdrop { position: fixed; inset: 0; background: rgba(0,0,0,.35); display: flex; align-items: center; justify-content: center; z-index: 1100; }
.lb-modal { width: min(760px, 96vw); max-height: 86vh; background: #fff; border-radius: 10px; box-shadow: 0 18px 44px rgba(0,0,0,.2); display: flex; flex-direction: column; overflow: hidden; }
.lb-header { display: flex; align-items: center; justify-content: space-between; padding: 12px 14px; border-bottom: 1px solid #edf2f7; font-size: 14px; font-weight: 700; color: #1e293b; }
.lb-header-actions { display: flex; gap: 8px; align-items: center; }
.lb-create { border: 1px solid #d1d5db; background: #fff; border-radius: 6px; padding: 4px 10px; cursor: pointer; font-size: 12px; }
.lb-create:disabled { opacity: .65; cursor: not-allowed; }
.lb-create.danger { color: #b91c1c; border-color: #fca5a5; background: #fff1f2; }
.lb-close { border: none; width: 24px; height: 24px; border-radius: 999px; background: #f1f5f9; cursor: pointer; }
.lb-body { padding: 12px; overflow: auto; display: flex; flex-direction: column; gap: 8px; }
.lb-empty { text-align: center; padding: 24px 0; color: #64748b; font-size: 13px; }
.lb-err { color: #dc2626; }
.lb-list { display: flex; flex-direction: column; gap: 8px; }
.lb-select-all { display: inline-flex; align-items: center; gap: 6px; font-size: 12px; color: #475569; cursor: pointer; user-select: none; }
.lb-item { border: 1px solid #e5e7eb; border-radius: 8px; padding: 10px; display: flex; justify-content: space-between; gap: 10px; align-items: center; }
.lb-check { display: inline-flex; align-items: center; cursor: pointer; }
.lb-main { flex: 1; min-width: 0; }
.lb-title { font-size: 13px; font-weight: 700; color: #111827; margin-bottom: 4px; }
.lb-meta { display: flex; gap: 10px; flex-wrap: wrap; font-size: 11px; color: #6b7280; }
.lb-actions { display: flex; gap: 6px; }
.lb-btn { border: 1px solid #d1d5db; background: #fff; border-radius: 6px; font-size: 12px; padding: 4px 8px; cursor: pointer; }
.lb-btn:disabled { opacity: .65; cursor: not-allowed; }
.lb-btn.danger { color: #b91c1c; border-color: #fca5a5; background: #fff1f2; }
</style>
