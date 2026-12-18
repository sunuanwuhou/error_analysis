<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import {
  interviewBoostApi as api,
  type MeetingDoc,
} from '@/api/interviewBoost'
import { track } from '@/api/activityTracker'

const emit = defineEmits<{ changed: [] }>()

const msg = ref('')
const msgKind = ref<'info' | 'err'>('info')

const docs = ref<MeetingDoc[]>([])
const selectedDoc = ref<MeetingDoc | null>(null)
const uploading = ref(false)
const uploadTitle = ref('')
const uploadDate = ref('')
const uploadSource = ref('')
const uploadNote = ref('')
const fileInput = ref<HTMLInputElement | null>(null)
const pickedFile = ref<File | null>(null)
const dragging = ref(false)

const savingChat = ref(false)
const chatTitle = ref('')
const chatDate = ref('')
const chatContent = ref('')
const chatNote = ref('')

function notify(text: string, kind: 'info' | 'err' = 'info') {
  msg.value = text
  msgKind.value = kind
}

type ReviewTab = 'meeting' | 'chat'
const activeTab = ref<ReviewTab>('meeting')

const isChat = (d: MeetingDoc | null) => !!d && d.doc_type === 'chat'
const meetingDocs = computed(() => docs.value.filter((d) => !isChat(d)))
const chatDocs = computed(() => docs.value.filter((d) => isChat(d)))
const shownDocs = computed(() => (activeTab.value === 'chat' ? chatDocs.value : meetingDocs.value))

function switchTab(tab: ReviewTab) {
  if (activeTab.value === tab) return
  activeTab.value = tab
  msg.value = ''
  // 详情若不属于新 tab，清掉，避免详情和列表对不上
  if (selectedDoc.value && isChat(selectedDoc.value) !== (tab === 'chat')) {
    selectedDoc.value = null
  }
}

async function loadDocs() {
  try {
    const res = await api.meetingDocs()
    docs.value = res.docs
    if (selectedDoc.value) {
      const fresh = docs.value.find((d) => d.id === selectedDoc.value!.id)
      selectedDoc.value = fresh ?? null
    }
  } catch (e) {
    notify(e instanceof Error ? e.message : String(e), 'err')
  }
}

function onFilePicked(e: Event) {
  const input = e.target as HTMLInputElement
  pickedFile.value = input.files?.[0] ?? null
  if (pickedFile.value && !uploadTitle.value) {
    uploadTitle.value = pickedFile.value.name.replace(/\.[^.]+$/, '')
  }
}

function onDrop(e: DragEvent) {
  dragging.value = false
  const f = e.dataTransfer?.files?.[0]
  if (!f) return
  pickedFile.value = f
  if (!uploadTitle.value) uploadTitle.value = f.name.replace(/\.[^.]+$/, '')
}

async function doUpload() {
  if (!pickedFile.value) {
    notify('先选一个文档（.docx / .txt / .md）。', 'err')
    return
  }
  uploading.value = true
  msg.value = ''
  try {
    const res = await api.uploadMeetingDoc(pickedFile.value, {
      title: uploadTitle.value,
      meeting_date: uploadDate.value,
      source_name: uploadSource.value,
      note: uploadNote.value,
    })
    track('meeting_upload', { doc_id: res.id, char_count: res.char_count })
    notify(`已留存《${res.title}》，提取正文 ${res.char_count} 字。点击左侧条目可查看原文。`)
    pickedFile.value = null
    uploadTitle.value = ''
    uploadDate.value = ''
    uploadSource.value = ''
    uploadNote.value = ''
    if (fileInput.value) fileInput.value.value = ''
    activeTab.value = 'meeting'
    await loadDocs()
    emit('changed')
  } catch (e) {
    notify(e instanceof Error ? e.message : String(e), 'err')
  } finally {
    uploading.value = false
  }
}

async function saveChat() {
  if (!chatContent.value.trim()) {
    notify('先粘贴聊天内容。', 'err')
    return
  }
  savingChat.value = true
  msg.value = ''
  try {
    const res = await api.createChatDoc({
      title: chatTitle.value,
      content: chatContent.value,
      chat_date: chatDate.value,
      note: chatNote.value,
    })
    track('chat_doc_save', { doc_id: res.id, char_count: res.char_count })
    notify(`已保存聊天记录《${res.title}》，共 ${res.char_count} 字。点击左侧条目可查看原文。`)
    chatTitle.value = ''
    chatDate.value = ''
    chatContent.value = ''
    chatNote.value = ''
    activeTab.value = 'chat'
    await loadDocs()
    emit('changed')
  } catch (e) {
    notify(e instanceof Error ? e.message : String(e), 'err')
  } finally {
    savingChat.value = false
  }
}

async function openDoc(d: MeetingDoc) {
  try {
    const res = await api.meetingDoc(d.id)
    track('meeting_view', { doc_id: d.id })
    selectedDoc.value = res.doc
  } catch (e) {
    notify(e instanceof Error ? e.message : String(e), 'err')
  }
}

async function removeDoc(d: MeetingDoc) {
  if (!window.confirm(`确定删除《${d.title}》？原文和记录会一起删掉。`)) return
  try {
    await api.deleteMeetingDoc(d.id)
    track('meeting_delete', { doc_id: d.id })
    if (selectedDoc.value?.id === d.id) selectedDoc.value = null
    notify('已删除。')
    await loadDocs()
  } catch (e) {
    notify(e instanceof Error ? e.message : String(e), 'err')
  }
}

function fmtDate(s: string) {
  if (!s) return ''
  const d = new Date(s)
  if (isNaN(d.getTime())) return s
  return `${d.getMonth() + 1}/${d.getDate()} ${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
}

function fmtSize(n: number) {
  if (!n) return ''
  return n >= 1024 * 1024 ? `${(n / 1024 / 1024).toFixed(1)} MB` : `${Math.round(n / 1024)} KB`
}

onMounted(async () => {
  await loadDocs()
  // 默认落在有数据的一侧，避免打开就是空页
  if (!meetingDocs.value.length && chatDocs.value.length) activeTab.value = 'chat'
})
</script>

<template>
  <div class="rv">
    <div class="rv-heading">
      <h2 class="rv-h2">复盘留存</h2>
      <div class="rv-tabs">
        <button
          class="rv-tab"
          :class="{ active: activeTab === 'meeting' }"
          @click="switchTab('meeting')"
        >
          会议纪要 <span class="rv-tab-count">{{ meetingDocs.length }}</span>
        </button>
        <button
          class="rv-tab"
          :class="{ active: activeTab === 'chat' }"
          @click="switchTab('chat')"
        >
          聊天记录 <span class="rv-tab-count">{{ chatDocs.length }}</span>
        </button>
      </div>
    </div>

    <div v-if="msg" class="rv-msg" :class="{ 'rv-msg-err': msgKind === 'err' }">{{ msg }}</div>

    <div class="rv-meeting">
      <section v-if="activeTab === 'meeting'" class="rv-upload">
        <h3 class="rv-sec-title">留存一场会议</h3>
        <p class="rv-sec-sub">支持 .docx / .txt / .md，最大 20MB。</p>
        <div
          class="rv-drop"
          :class="{ dragging }"
          @dragover.prevent="dragging = true"
          @dragleave.prevent="dragging = false"
          @drop.prevent="onDrop"
          @click="fileInput?.click()"
        >
          <input
            ref="fileInput"
            type="file"
            accept=".docx,.txt,.md,.markdown"
            class="rv-file-input"
            @change="onFilePicked"
          />
          <div class="rv-drop-icon">⇪</div>
          <p v-if="!pickedFile" class="rv-drop-main">点击选择文件，或把纪要文档拖到这里</p>
          <p v-else class="rv-drop-main rv-picked">已选：{{ pickedFile.name }}（{{ fmtSize(pickedFile.size) }}）</p>
          <p class="rv-drop-sub">.docx / .txt / .md</p>
        </div>
        <div class="rv-upload-fields">
          <label>标题<input v-model="uploadTitle" placeholder="如：5月面试模拟训练复盘" /></label>
          <label>会议日期<input v-model="uploadDate" type="date" /></label>
          <label>来源<input v-model="uploadSource" placeholder="如：腾讯会议 / 线下模拟" /></label>
        </div>
        <label class="rv-upload-note">备注<textarea v-model="uploadNote" rows="2" placeholder="这场练了什么、想重点分析什么（可留空）"></textarea></label>
        <button class="rv-upload-btn" :disabled="uploading || !pickedFile" @click="doUpload">
          {{ uploading ? '提取并留存中…' : '上传并留存' }}
        </button>
      </section>

      <section v-if="activeTab === 'chat'" class="rv-upload rv-chat">
        <h3 class="rv-sec-title">保存一段聊天记录</h3>
        <p class="rv-sec-sub">把微信/会议里的问答对话粘进来，原样留存。可先整理成「谁说：内容」逐行更清楚。</p>
        <div class="rv-upload-fields">
          <label>标题<input v-model="chatTitle" placeholder="如：12-18 综合分析题陪练" /></label>
          <label>聊天日期<input v-model="chatDate" type="date" /></label>
        </div>
        <label class="rv-upload-note">聊天内容<textarea v-model="chatContent" rows="9" placeholder="逐行粘贴，例如：&#10;教练：破题→定性→意义→问题→对策→发展&#10;学员：都是这个流程吗？&#10;教练：是的，一定要讲问题"></textarea></label>
        <label class="rv-upload-note">备注（可留空）<textarea v-model="chatNote" rows="2" placeholder="这段聊天练了什么、想重点提炼什么"></textarea></label>
        <button class="rv-upload-btn" :disabled="savingChat || !chatContent.trim()" @click="saveChat">
          {{ savingChat ? '保存中…' : '保存聊天记录' }}
        </button>
      </section>

      <div class="rv-layout">
        <section class="rv-list">
          <div
            v-for="d in shownDocs"
            :key="d.id"
            :class="['rv-item', { active: selectedDoc?.id === d.id }]"
            @click="openDoc(d)"
          >
            <div class="rv-item-top">
              <span v-if="isChat(d)" class="rv-tag rv-tag-chat">聊天</span>
              <span v-else class="rv-tag rv-tag-doc">{{ d.file_ext.toUpperCase() || '纪要' }}</span>
              <span class="rv-date">{{ fmtDate(d.created_at) }}</span>
            </div>
            <p class="rv-title">{{ d.title }}</p>
            <div class="rv-item-meta">
              <span v-if="d.meeting_date">{{ d.meeting_date }}</span>
              <span>{{ d.char_count }} 字</span>
              <span v-if="d.source_name && !isChat(d)">{{ d.source_name }}</span>
            </div>
          </div>
          <p v-if="!shownDocs.length" class="rv-empty">
            {{ activeTab === 'chat' ? '还没有聊天记录，在上方粘贴一段保存。' : '还没有会议纪要，在上方上传一份留存。' }}
          </p>
        </section>

        <section class="rv-detail">
          <template v-if="selectedDoc">
            <div class="rv-detail-head">
              <h3 class="rv-detail-title">{{ selectedDoc.title }}</h3>
              <button class="rv-del" @click="removeDoc(selectedDoc)">删除</button>
            </div>
            <div class="rv-doc-meta">
              <span v-if="selectedDoc.meeting_date">{{ isChat(selectedDoc) ? '聊天日期' : '会议日期' }} {{ selectedDoc.meeting_date }}</span>
              <span v-if="selectedDoc.source_name">来源 {{ selectedDoc.source_name }}</span>
              <span v-if="!isChat(selectedDoc) && selectedDoc.file_name">原文文件 {{ selectedDoc.file_name }}</span>
              <span>{{ selectedDoc.char_count }} 字</span>
            </div>
            <p v-if="selectedDoc.note" class="rv-doc-note">备注：{{ selectedDoc.note }}</p>
            <h4 class="rv-subh">{{ isChat(selectedDoc) ? '聊天记录原文' : '会议纪要正文' }}</h4>
            <p class="rv-doc-text">{{ selectedDoc.content_text || '（暂无正文）' }}</p>
          </template>
          <div v-else class="rv-detail-empty">
            <div class="rv-detail-icon">◎</div>
            <p>从左侧选一份纪要或聊天记录，查看留存的原文。</p>
          </div>
        </section>
      </div>
    </div>
  </div>
</template>

<style scoped>
.rv { font-size: 14px; }
.rv-heading { margin-bottom: 14px; }
.rv-h2 { margin: 0 0 12px; font-size: 17px; color: #1f2937; }
.rv-tabs { display: flex; gap: 6px; border-bottom: 1px solid #e5e9f0; }
.rv-tab { display: inline-flex; align-items: center; gap: 6px; border: none; background: transparent; padding: 9px 16px; font-size: 14px; font-weight: 600; color: #6b7280; cursor: pointer; border-bottom: 2px solid transparent; margin-bottom: -1px; }
.rv-tab:hover { color: #1e3a8a; }
.rv-tab.active { color: #1e3a8a; border-bottom-color: #1e3a8a; }
.rv-tab-count { display: inline-block; min-width: 18px; padding: 0 6px; border-radius: 999px; background: #f1f3f7; color: #9ca3af; font-size: 11px; text-align: center; }
.rv-tab.active .rv-tab-count { background: #eef2ff; color: #1e3a8a; }
.rv-msg { background: #eff6ff; color: #1e3a8a; padding: 8px 12px; border-radius: 8px; margin-bottom: 12px; font-size: 13px; }
.rv-msg-err { background: #fef2f2; color: #b91c1c; }
.rv-meeting { display: flex; flex-direction: column; gap: 18px; }
.rv-upload { background: #fff; border: 1px solid #eceff4; border-radius: 12px; padding: 20px 22px; box-shadow: 0 1px 4px rgba(30,58,138,.05); }
.rv-chat { border-color: #a7f3d0; }
.rv-chat .rv-sec-title { color: #047857; }
.rv-sec-title { margin: 0 0 4px; font-size: 15px; color: #1e3a8a; }
.rv-sec-sub { margin: 0 0 14px; font-size: 12px; color: #9ca3af; line-height: 1.6; }
.rv-drop { border: 2px dashed #c7d2fe; border-radius: 10px; padding: 22px; text-align: center; cursor: pointer; background: #fafcff; transition: all .15s; }
.rv-drop:hover, .rv-drop.dragging { border-color: #1e3a8a; background: #f0f5ff; }
.rv-file-input { display: none; }
.rv-drop-icon { font-size: 30px; color: #93a4c4; line-height: 1; }
.rv-drop-main { margin: 8px 0 2px; font-size: 13px; color: #374151; font-weight: 600; }
.rv-picked { color: #1e3a8a; }
.rv-drop-sub { margin: 0; font-size: 11px; color: #9ca3af; }
.rv-upload-fields { display: flex; gap: 12px; margin-top: 16px; flex-wrap: wrap; }
.rv-upload-fields label { display: flex; flex-direction: column; gap: 5px; font-size: 12px; color: #6b7280; font-weight: 600; flex: 1; min-width: 160px; }
.rv-upload-fields input, .rv-upload-note textarea {
  padding: 8px 10px; border: 1px solid #d8dde6; border-radius: 8px; font-size: 13px;
  font-family: inherit; color: #1f2937; background: #fff; font-weight: 400;
}
.rv-upload-fields input:focus, .rv-upload-note textarea:focus { outline: none; border-color: #1e3a8a; }
.rv-upload-note { display: block; margin-top: 12px; font-size: 12px; color: #6b7280; font-weight: 600; }
.rv-upload-note textarea { display: block; width: 100%; margin-top: 5px; box-sizing: border-box; resize: vertical; }
.rv-upload-btn { margin-top: 14px; padding: 10px 22px; border: none; border-radius: 8px; background: #1e3a8a; color: #fff; font-weight: 700; font-size: 13px; cursor: pointer; }
.rv-upload-btn:disabled { opacity: .5; cursor: default; }
.rv-layout { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1.4fr); gap: 18px; align-items: start; }
.rv-list { background: #fff; border: 1px solid #eceff4; border-radius: 12px; padding: 10px; max-height: 640px; overflow-y: auto; }
.rv-item { padding: 12px; border-radius: 8px; cursor: pointer; border: 1px solid transparent; margin-bottom: 4px; }
.rv-item:hover { background: #f7f9fc; }
.rv-item.active { background: #eef2ff; border-color: #c7d2fe; }
.rv-item-top { display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px; }
.rv-tag { font-size: 11px; padding: 2px 8px; border-radius: 999px; font-weight: 600; }
.rv-tag-doc { background: #eef2ff; color: #1e3a8a; }
.rv-tag-chat { background: #ecfdf5; color: #047857; }
.rv-date { font-size: 11px; color: #9ca3af; }
.rv-title { margin: 0 0 6px; font-size: 13px; color: #374151; line-height: 1.5; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
.rv-item-meta { display: flex; gap: 10px; font-size: 11px; color: #9ca3af; flex-wrap: wrap; }
.rv-empty { color: #9ca3af; font-size: 13px; text-align: center; padding: 40px 10px; }
.rv-detail { background: #fff; border: 1px solid #eceff4; border-radius: 12px; padding: 22px; min-height: 400px; }
.rv-detail-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; }
.rv-detail-title { margin: 0 0 14px; font-size: 15px; color: #1f2937; line-height: 1.6; }
.rv-del { flex: 0 0 auto; border: 1px solid #fecaca; background: #fff; color: #b91c1c; border-radius: 7px; padding: 5px 12px; font-size: 12px; cursor: pointer; }
.rv-doc-meta { display: flex; gap: 14px; flex-wrap: wrap; font-size: 11px; color: #9ca3af; margin-bottom: 6px; }
.rv-doc-note { font-size: 12px; color: #b45309; background: #fffbeb; padding: 8px 12px; border-radius: 8px; margin: 0 0 4px; line-height: 1.6; }
.rv-subh { margin: 18px 0 8px; font-size: 13px; color: #1e3a8a; }
.rv-doc-text { font-size: 13px; color: #374151; line-height: 1.8; background: #fafbfc; border: 1px solid #eceff4; border-radius: 8px; padding: 16px; margin: 0; white-space: pre-wrap; max-height: 460px; overflow-y: auto; }
.rv-detail-empty { display: flex; flex-direction: column; align-items: center; justify-content: center; height: 360px; }
.rv-detail-icon { font-size: 44px; color: #dbe2ee; }
.rv-detail-empty p { color: #9ca3af; font-size: 13px; text-align: center; padding: 40px 10px 0; }

@media (max-width: 960px) {
  .rv-layout { grid-template-columns: 1fr; }
}
</style>
