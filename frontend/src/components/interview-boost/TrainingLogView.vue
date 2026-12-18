<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import {
  interviewBoostApi as api,
  type AmmoBullet,
  type CoachingRecord,
  type CoachingStep,
  type TheoryModule,
} from '@/api/interviewBoost'
import { track } from '@/api/activityTracker'

const props = defineProps<{ theory: TheoryModule[] }>()
const emit = defineEmits<{
  goPractice: []
  resume: [recordId: string]
  replay: [questionId: string]
  nextSameType: [theoryId: string, excludeId: string]
}>()

function resumeTraining(r: CoachingRecord) {
  track('training_resume', { record_id: r.id, question_id: r.question_id })
  active.value = null
  emit('resume', r.id)
}
function replayTraining(r: CoachingRecord) {
  track('replay_question', { question_id: r.question_id, from: 'training_log' })
  active.value = null
  emit('replay', r.question_id)
}
function nextSameTypeTraining(r: CoachingRecord) {
  track('next_same_type', { theory_id: r.theory_id, exclude_id: r.question_id, from: 'training_log' })
  active.value = null
  emit('nextSameType', r.theory_id, r.question_id)
}

const records = ref<CoachingRecord[]>([])
const loading = ref(true)
const msg = ref('')
const active = ref<CoachingRecord | null>(null)
const detailLoading = ref(false)
const deleting = ref(false)
const showRecordAnswers = ref(false) // 复盘详情：两份网搜真题解析，显式点击展开

// 批量删除：勾选若干记录一次性清理，避免逐条点删除
const batchMode = ref(false)
const selectedIds = ref<Set<string>>(new Set())
function toggleBatchMode() {
  batchMode.value = !batchMode.value
  selectedIds.value = new Set()
  msg.value = ''
}
function isSelected(id: string) { return selectedIds.value.has(id) }
function toggleSelect(id: string) {
  const next = new Set(selectedIds.value)
  if (next.has(id)) next.delete(id)
  else next.add(id)
  selectedIds.value = next
}
function groupAllSelected(g: LogGroup) {
  return g.records.length > 0 && g.records.every((r) => selectedIds.value.has(r.id))
}
function toggleGroupSelect(g: LogGroup) {
  const next = new Set(selectedIds.value)
  const all = groupAllSelected(g)
  for (const r of g.records) {
    if (all) next.delete(r.id)
    else next.add(r.id)
  }
  selectedIds.value = next
}
function allSelected() {
  return records.value.length > 0 && records.value.every((r) => selectedIds.value.has(r.id))
}
function toggleSelectAll() {
  if (allSelected()) selectedIds.value = new Set()
  else selectedIds.value = new Set(records.value.map((r) => r.id))
}

const sourceLabel = (s: string) => ({ gd_real: '广东真题', other_real: '外省真题', mock: '模拟题' }[s] || '真题')
const typeLabel = (id: string) => props.theory.find((t) => t.id === id)?.question_type || id
function fmt(sec: number) {
  const m = Math.floor(sec / 60)
  return m >= 60 ? `${Math.floor(m / 60)}时${m % 60}分` : `${m}分${sec % 60}秒`
}
function shortTime(ts: string) { return ts.replace('T', ' ').slice(5, 16) }

// v6 向导把「选中弹药 + 具体动作」拼进了 my_answer，这里拆回来展示。
interface ParsedPick { title: string; action: string }
function parseStepAnswer(text: string): { draft: string; picks: ParsedPick[] } {
  const draft: string[] = []
  const picks: ParsedPick[] = []
  for (const line of (text || '').split('\n')) {
    const t = line.trim()
    if (!t) continue
    if (t.startsWith('·')) {
      const body = t.replace(/^·\s*/, '')
      const cut = body.indexOf('：')
      picks.push({
        title: cut >= 0 ? body.slice(0, cut).trim() : body.trim(),
        action: cut >= 0 ? body.slice(cut + 1).trim() : '',
      })
    } else {
      draft.push(line)
    }
  }
  return { draft: draft.join('\n').trim(), picks }
}

const bulletByTitle = ref<Record<string, AmmoBullet>>({})
async function loadAmmo() {
  try {
    const data = await api.ammo()
    const m: Record<string, AmmoBullet> = {}
    for (const b of data.bullets || []) m[b.title] = b
    bulletByTitle.value = m
  } catch {
    // 弹药库加载失败不影响训练记录本身展示
  }
}

const detailHasPicks = computed(() =>
  (active.value?.steps || []).some((s) => parseStepAnswer(s.my_answer || '').picks.length > 0),
)
const detailOutline = computed(() => {
  if (!active.value) return ''
  // 优先用后端拼好的三步同源示范稿（full_answer）；没有再回退到原来的词组提纲
  const full = (active.value as any).full_answer
  if (full && String(full).trim()) return String(full)
  const lines = [`【题目】${active.value.question_title}`]
  ;(active.value.steps || []).forEach((s, i) => {
    const { draft, picks } = parseStepAnswer(s.my_answer || '')
    lines.push(`【第${i + 1}步 · ${s.step_title.replace(/^第.步 · /, '')}】`)
    if (picks.length) picks.forEach((p) => lines.push(`  - ${p.title}${p.action ? '：' + p.action : ''}`))
    else lines.push(`  - ${draft || '（未填）'}`)
  })
  return lines.join('\n')
})
const outlineCopied = ref(false)
async function copyDetailOutline() {
  try {
    await navigator.clipboard.writeText(detailOutline.value)
    outlineCopied.value = true
    setTimeout(() => (outlineCopied.value = false), 1800)
  } catch {
    outlineCopied.value = false
  }
}

// 按浏览器本地日期分组，避免 toISOString() 的 UTC 日期在 0:00-8:00 错位
function pad(n: number) { return String(n).padStart(2, '0') }
function dateKey(d: Date) { return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}` }
const now = new Date()
const todayKey = dateKey(now)
const yesterdayKey = dateKey(new Date(now.getFullYear(), now.getMonth(), now.getDate() - 1))

function groupKey(ts: string) {
  if (!ts) return 'unknown'
  const d = new Date(ts)
  return isNaN(d.getTime()) ? ts.slice(0, 10) : dateKey(d)
}
function groupLabel(key: string) {
  if (key === todayKey) return '今天'
  if (key === yesterdayKey) return '昨天'
  const d = new Date(`${key}T00:00:00`)
  if (isNaN(d.getTime())) return key
  return `${d.getMonth() + 1}月${d.getDate()}日 周${'日一二三四五六'[d.getDay()]}`
}

interface LogGroup { key: string; label: string; records: CoachingRecord[] }
const groups = computed<LogGroup[]>(() => {
  const map = new Map<string, CoachingRecord[]>()
  for (const r of records.value) {
    const key = groupKey(r.created_at)
    if (!map.has(key)) map.set(key, [])
    map.get(key)!.push(r)
  }
  return Array.from(map.entries())
    .sort((a, b) => b[0].localeCompare(a[0]))
    .map(([key, rs]) => ({ key, label: groupLabel(key), records: rs }))
})

const openGroups = ref<Record<string, boolean>>({})
function isGroupOpen(key: string) { return openGroups.value[key] ?? key === todayKey }
function toggleGroup(key: string) { openGroups.value[key] = !isGroupOpen(key) }

async function load() {
  loading.value = true
  msg.value = ''
  try {
    const res = await api.coachingRecords()
    records.value = res.records
    for (const g of groups.value) {
      if (openGroups.value[g.key] === undefined) {
        openGroups.value[g.key] = g.key === todayKey
      }
    }
  } catch (e) {
    msg.value = e instanceof Error ? e.message : String(e)
  } finally {
    loading.value = false
  }
}

async function openDetail(r: CoachingRecord) {
  detailLoading.value = true
  msg.value = ''
  try {
    const res = await api.coachingRecord(r.id)
    track('training_detail_open', { record_id: r.id, status: r.status, question_id: r.question_id })
    active.value = res.record
    showRecordAnswers.value = false
  } catch (e) {
    msg.value = e instanceof Error ? e.message : String(e)
  } finally {
    detailLoading.value = false
  }
}

async function removeRecord(r: CoachingRecord) {
  if (!window.confirm(`确定删除这条训练记录？各步作答会一起清掉，无法恢复。\n\n${r.question_title}`)) return
  deleting.value = true
  msg.value = ''
  try {
    await api.deleteCoachingRecord(r.id)
    track('record_delete', { record_id: r.id, question_id: r.question_id })
    if (active.value?.id === r.id) active.value = null
    await load()
    msg.value = '训练记录已删除。'
  } catch (e) {
    msg.value = e instanceof Error ? e.message : String(e)
  } finally {
    deleting.value = false
  }
}

async function batchRemove() {
  const ids = Array.from(selectedIds.value)
  if (!ids.length) {
    msg.value = '请先勾选要删除的训练记录。'
    return
  }
  if (!window.confirm(`确定删除选中的 ${ids.length} 条训练记录？各步作答会一起清掉，无法恢复。`)) return
  deleting.value = true
  msg.value = ''
  try {
    const res = await api.deleteCoachingRecords(ids)
    track('record_batch_delete', { count: ids.length, deleted: res.deleted })
    if (active.value && ids.includes(active.value.id)) active.value = null
    batchMode.value = false
    selectedIds.value = new Set()
    await load()
    msg.value = `已删除 ${res.deleted} 条训练记录。`
  } catch (e) {
    msg.value = e instanceof Error ? e.message : String(e)
  } finally {
    deleting.value = false
  }
}

function weakHint(r: CoachingRecord): string {
  const steps = r.steps || []
  if (!steps.length) return ''
  const skipped = steps.filter((s) => !(s.my_answer || '').trim())
  if (skipped.length) return `第 ${skipped.map((s) => s.step_no).join('、')} 步空着，重点补这几步`
  const slowest = [...steps].sort((a, b) => b.time_spent_sec - a.time_spent_sec)[0]
  if (slowest && slowest.time_spent_sec >= 120) return `第 ${slowest.step_no} 步用时最长，可能卡住了`
  return '各步都写了，保持住'
}

onMounted(() => { void loadAmmo(); void load() })
</script>

<template>
  <div class="tl">
    <div class="tl-head">
      <div>
        <h2>今日训练</h2>
        <p>引导训练一步步的记录都在这里。点整条卡片或「查看复盘」，回看每一问、你当时的回答和参考要点，对照着就知道自己缺在哪。</p>
      </div>
      <button class="tl-batch-toggle" :class="{ on: batchMode }" @click="toggleBatchMode">
        {{ batchMode ? '退出批量' : '批量删除' }}
      </button>
      <button class="tl-go" @click="emit('goPractice')">＋ 去练一道</button>
    </div>

    <div v-if="msg" class="tl-msg">{{ msg }}</div>
    <div v-if="loading" class="tl-empty">加载中…</div>

    <template v-else>
      <div v-if="!records.length" class="tl-empty">
        <div class="tl-empty-icon">✎</div>
        <p>还没有训练记录</p>
        <p class="tl-empty-sub">去实战页选一道题，走一遍引导训练，这里就会有记录。</p>
        <button class="tl-go" @click="emit('goPractice')">去练第一道</button>
      </div>

      <template v-else>
        <div v-if="batchMode" class="tl-batch-bar">
          <label class="tl-batch-check">
            <input type="checkbox" :checked="allSelected()" @change="toggleSelectAll" />
            全选全部
          </label>
          <span class="tl-batch-count">已选 {{ selectedIds.size }} 条</span>
          <button class="tl-batch-del" :disabled="deleting || selectedIds.size === 0" @click="batchRemove">
            删除选中{{ selectedIds.size ? `（${selectedIds.size}）` : '' }}
          </button>
        </div>

        <section v-for="g in groups" :key="g.key" class="tl-group">
          <button class="tl-group-head" @click="toggleGroup(g.key)">
            <span class="tl-caret" :class="{ open: isGroupOpen(g.key) }">▸</span>
            <label v-if="batchMode" class="tl-batch-check" @click.stop>
              <input type="checkbox" :checked="groupAllSelected(g)" @change="toggleGroupSelect(g)" />
              全选本组
            </label>
            <span class="tl-group-label">{{ g.label }}</span>
            <span class="tl-count">{{ g.records.length }} 条</span>
          </button>
          <div v-show="isGroupOpen(g.key)" class="tl-group-body">
            <div
              v-for="r in g.records"
              :key="r.id"
              class="tl-card"
              :class="{ 'tl-card-selected': batchMode && isSelected(r.id) }"
              @click="batchMode ? toggleSelect(r.id) : openDetail(r)"
            >
              <div class="tl-card-top">
                <label v-if="batchMode" class="tl-card-check" @click.stop>
                  <input type="checkbox" :checked="isSelected(r.id)" @change="toggleSelect(r.id)" />
                </label>
                <span class="tl-src" :class="'src-' + r.source">{{ sourceLabel(r.source) }}</span>
                <span class="tl-type">{{ typeLabel(r.theory_id) }}</span>
                <span class="tl-time">{{ shortTime(r.created_at) }}</span>
                <span class="tl-status" :class="{ done: r.status === 'finished' }">{{ r.status === 'finished' ? '已完成' : '进行中' }}</span>
                <span v-if="r.has_diagnosis" class="tl-diagnosed">已诊断</span>
                <template v-if="!batchMode">
                  <button class="tl-review-btn" @click.stop="openDetail(r)">{{ r.status === 'finished' ? '查看复盘' : '看详情' }}</button>
                  <button v-if="r.status !== 'finished'" class="tl-resume-btn" @click.stop="resumeTraining(r)">▶ 继续练习</button>
                  <button class="tl-del-btn" :disabled="deleting" @click.stop="removeRecord(r)">删除</button>
                </template>
              </div>
              <div class="tl-card-title">{{ r.question_title }}</div>
              <div class="tl-card-meta">
                <span>完成 {{ r.done_steps }}/{{ r.total_steps }} 步</span>
                <span>·</span>
                <span>用时 {{ fmt(r.time_spent_sec) }}</span>
                <span v-if="weakHint(r)" class="tl-weak">⚑ {{ weakHint(r) }}</span>
              </div>
            </div>
          </div>
        </section>
      </template>
    </template>

    <!-- 详情抽屉 -->
    <div v-if="detailLoading" class="tl-mask">加载详情中…</div>
    <div v-if="active" class="tl-mask" @click.self="active = null">
      <div class="tl-drawer">
        <div class="tl-drawer-head">
          <div>
            <h3>{{ active.status === 'finished' ? '训练复盘' : '训练详情' }}</h3>
            <p>{{ active.question_title }}</p>
          </div>
          <button class="tl-close" @click="active = null">×</button>
        </div>
        <div class="tl-drawer-meta">
          <span class="tl-src" :class="'src-' + active.source">{{ sourceLabel(active.source) }}</span>
          <span class="tl-type">{{ typeLabel(active.theory_id) }}</span>
          <span>共 {{ active.total_steps }} 步 · 用时 {{ fmt(active.time_spent_sec) }}</span>
          <button class="tl-analysis-btn" @click="showRecordAnswers = !showRecordAnswers">
            {{ showRecordAnswers ? '收起真题解析' : `查看真题解析（${active.reference_answers?.length || 0}份）` }}
          </button>
        </div>

        <div v-if="showRecordAnswers" class="tl-analysis">
          <article v-for="(ans, ai) in active.reference_answers || []" :key="ai" class="tl-analysis-card">
            <div class="tl-analysis-head"><b>{{ ans.label || `解析${ai + 1}` }}</b><span>{{ ans.source }}</span></div>
            <p>{{ ans.text }}</p>
          </article>
          <div v-if="!active.reference_answers?.length" class="tl-analysis-empty">这道题暂无网搜解析。</div>
        </div>

        <div v-if="active.status === 'finished'" class="tl-review-notice">
          最后一步「怎么做」就是答<strong>对策</strong>——政府、企业、个人各该怎么办。先看自己的回答，再主动点开对照示范，别倒着看。
        </div>

        <div v-if="active.status === 'finished' && (active.reference_answers?.[0]?.text || active.diagnosis_text)" class="tl-diagnosis">
          <div class="tl-diagnosis-title">📖 标准示范答案 <span>题库专家解析 · 成篇作答范本</span></div>
          <p>{{ active.reference_answers?.[0]?.text || active.diagnosis_text }}</p>
        </div>
        <div v-else-if="active.status === 'finished'" class="tl-diagnosis pending">
          本次作答已留痕。内容诊断由 WorkBuddy 离线生成，生成后刷新页面即可在这里看到。
        </div>

        <div v-if="detailHasPicks" class="tl-outline-block">
          <div class="tl-outline-head">
            <strong>示范答案</strong>
            <button class="tl-outline-copy" @click="copyDetailOutline">{{ outlineCopied ? '✓ 已复制' : '复制示范' }}</button>
          </div>
          <pre>{{ detailOutline }}</pre>
        </div>

        <div class="tl-step" v-for="s in (active.steps || [])" :key="s.step_no">
          <div class="tl-step-head">
            <span class="tl-step-title">{{ s.step_title }}</span>
            <span class="tl-step-time">{{ fmt(s.time_spent_sec) }}</span>
          </div>
          <div class="tl-step-q">{{ s.guide_question }}</div>
          <div class="tl-step-block">
            <span class="tl-step-label mine">我的想法</span>
            <p v-if="parseStepAnswer(s.my_answer || '').draft" class="tl-step-answer">{{ parseStepAnswer(s.my_answer || '').draft }}</p>
            <p v-else class="tl-step-empty">（这一步先想时空着）</p>
          </div>
          <div v-if="parseStepAnswer(s.my_answer || '').picks.length" class="tl-step-block">
            <span class="tl-step-label pick">选中弹药</span>
            <div v-for="(p, pi) in parseStepAnswer(s.my_answer || '').picks" :key="pi" class="tl-pick">
              <div class="tl-pick-head">
                <b>{{ p.title }}</b>
                <span class="tl-pick-tier">{{ bulletByTitle[p.title]?.tier_label || '子弹' }}</span>
              </div>
              <p v-if="p.action" class="tl-pick-action">具体动作：{{ p.action }}</p>
            </div>
          </div>
          <div class="tl-step-block">
            <span class="tl-step-label ref">逐句对照 · 你的原句 / 问题 / 应该这么说</span>
            <p class="tl-step-ref">{{ s.reference || '（暂无对照）' }}</p>
          </div>
        </div>

        <div v-if="active.status === 'finished' && (active as any).summary_text" class="tl-summary">
          <pre>{{ (active as any).summary_text }}</pre>
        </div>

        <div class="tl-drawer-foot">
          <template v-if="active.status === 'finished'">
            <button class="tl-resume-btn big" @click="replayTraining(active)">↻ 重做这道题<div>新建记录，对照后再答一遍</div></button>
            <button class="tl-next-btn big" @click="nextSameTypeTraining(active)">→ 同类型下一题<div>换一道同题型继续练</div></button>
            <button class="tl-back-btn big" @click="active = null">回今日训练<div>关闭复盘，看其他记录</div></button>
            <button class="tl-del-btn big" :disabled="deleting" @click="removeRecord(active)">删除这条记录</button>
          </template>
          <template v-else>
            <button class="tl-resume-btn big" @click="resumeTraining(active)">▶ 继续练习（从第 {{ (active.steps || []).filter((s) => (s.my_answer || '').trim()).length + 1 }} 步接着做）</button>
            <button class="tl-back-btn big" @click="active = null">回今日训练</button>
            <button class="tl-del-btn big" :disabled="deleting" @click="removeRecord(active)">删除这条记录</button>
          </template>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.tl { font-size: 14px; }
.tl-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 16px; margin-bottom: 20px; }
.tl-head h2 { margin: 0 0 6px; font-size: 18px; color: #1e3a8a; }
.tl-head p { margin: 0; font-size: 13px; color: #6b7280; line-height: 1.6; max-width: 720px; }
.tl-go { flex: 0 0 auto; padding: 9px 16px; border: none; border-radius: 8px; background: #1e3a8a; color: #fff; font-weight: 700; font-size: 13px; cursor: pointer; }
.tl-batch-toggle { flex: 0 0 auto; padding: 9px 16px; border: 1px solid #d1d5db; border-radius: 8px; background: #fff; color: #4b5563; font-weight: 700; font-size: 13px; cursor: pointer; }
.tl-batch-toggle:hover { border-color: #b91c1c; color: #b91c1c; }
.tl-batch-toggle.on { border-color: #b91c1c; background: #b91c1c; color: #fff; }
.tl-batch-bar { display: flex; align-items: center; gap: 14px; flex-wrap: wrap; background: #fef2f2; border: 1px solid #fecaca; border-radius: 10px; padding: 10px 14px; margin-bottom: 14px; }
.tl-batch-count { font-size: 13px; color: #7f1d1d; font-weight: 600; }
.tl-batch-del { margin-left: auto; padding: 7px 16px; border: 1px solid #b91c1c; background: #b91c1c; color: #fff; border-radius: 7px; font-size: 13px; font-weight: 700; cursor: pointer; }
.tl-batch-del:hover { background: #991b1b; }
.tl-batch-del:disabled { opacity: .45; cursor: default; }
.tl-batch-check { display: inline-flex; align-items: center; gap: 5px; font-size: 12px; color: #4b5563; cursor: pointer; font-weight: 600; }
.tl-batch-check input { width: 15px; height: 15px; cursor: pointer; accent-color: #b91c1c; }
.tl-msg { background: #fffbeb; color: #92400e; padding: 8px 14px; border-radius: 8px; margin-bottom: 14px; font-size: 13px; border: 1px solid #fde68a; }
.tl-empty { text-align: center; padding: 70px 20px; background: #fff; border-radius: 12px; border: 1px dashed #d8dde6; }
.tl-empty-icon { font-size: 40px; color: #c7cfdd; }
.tl-empty p { margin: 10px 0 4px; font-size: 15px; color: #374151; font-weight: 600; }
.tl-empty-sub { font-size: 13px !important; color: #9ca3af !important; font-weight: 400 !important; margin-bottom: 18px !important; }
.tl-group { margin-bottom: 18px; }
.tl-group-head { display: flex; align-items: center; gap: 8px; width: 100%; padding: 8px 2px; border: none; background: transparent; cursor: pointer; text-align: left; }
.tl-caret { display: inline-block; font-size: 12px; color: #9ca3af; transition: transform .15s; }
.tl-caret.open { transform: rotate(90deg); }
.tl-group-label { font-size: 14px; font-weight: 700; color: #374151; }
.tl-count { font-size: 12px; color: #9ca3af; font-weight: 400; }
.tl-group-body { padding: 2px 0 4px; }
.tl-card { background: #fff; border: 1px solid #eceff4; border-radius: 10px; padding: 14px 16px; margin-bottom: 10px; cursor: pointer; transition: border-color .15s; }
.tl-card:hover { border-color: #1e3a8a; }
.tl-card-selected { border-color: #b91c1c; background: #fffafa; box-shadow: inset 3px 0 0 #b91c1c; }
.tl-card-check { display: inline-flex; align-items: center; cursor: pointer; }
.tl-card-check input { width: 17px; height: 17px; cursor: pointer; accent-color: #b91c1c; }
.tl-card-top { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; margin-bottom: 8px; }
.tl-src { font-size: 11px; padding: 2px 8px; border-radius: 999px; font-weight: 600; background: #eef2ff; color: #1e3a8a; }
.tl-src.src-mock { background: #ecfdf5; color: #047857; }
.tl-src.src-other_real { background: #fffbeb; color: #b45309; }
.tl-type { font-size: 11px; color: #6b7280; background: #f1f3f7; padding: 2px 8px; border-radius: 999px; }
.tl-time { font-size: 11px; color: #9ca3af; }
.tl-status { margin-left: auto; font-size: 11px; color: #b45309; }
.tl-status.done { color: #15803d; }
.tl-diagnosed { font-size: 11px; color: #9a3412; background: #ffedd5; padding: 2px 8px; border-radius: 999px; font-weight: 600; }
.tl-review-btn { margin-left: 6px; padding: 4px 10px; border: 1px solid #99f6e4; background: #f0fdfa; color: #0f766e; border-radius: 6px; font-size: 11px; font-weight: 700; cursor: pointer; }
.tl-review-btn:hover { background: #ccfbf1; }
.tl-resume-btn { margin-left: 6px; padding: 4px 10px; border: 1px solid #1e3a8a; background: #1e3a8a; color: #fff; border-radius: 6px; font-size: 11px; font-weight: 700; cursor: pointer; }
.tl-resume-btn:hover { background: #1e40af; }
.tl-resume-btn.big, .tl-next-btn.big, .tl-back-btn.big { display: block; width: 100%; margin: 0 0 12px; padding: 11px; font-size: 13px; }
.tl-resume-btn.big div, .tl-next-btn.big div, .tl-back-btn.big div { font-size: 11px; font-weight: 400; opacity: .75; margin-top: 3px; }
.tl-next-btn { margin-left: 6px; padding: 4px 10px; border: 1px solid #c7d2fe; background: #eef2ff; color: #1e3a8a; border-radius: 6px; font-size: 11px; font-weight: 700; cursor: pointer; }
.tl-next-btn:hover { background: #e0e7ff; }
.tl-back-btn { margin-left: 6px; padding: 4px 10px; border: 1px solid #d1d5db; background: #fff; color: #4b5563; border-radius: 6px; font-size: 11px; font-weight: 700; cursor: pointer; }
.tl-back-btn:hover { background: #f9fafb; }
.tl-del-btn { margin-left: 6px; padding: 4px 10px; border: 1px solid #fecaca; background: #fff; color: #b91c1c; border-radius: 6px; font-size: 11px; font-weight: 700; cursor: pointer; }
.tl-del-btn:hover { background: #fef2f2; }
.tl-del-btn:disabled { opacity: .5; cursor: default; }
.tl-del-btn.big { display: block; width: 100%; margin: 0 0 12px; padding: 11px; font-size: 13px; }
.tl-card-title { font-size: 14px; color: #1f2937; line-height: 1.6; margin-bottom: 8px; }
.tl-card:hover .tl-card-title { color: #1e3a8a; text-decoration: underline; text-underline-offset: 3px; }
.tl-card-meta { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; font-size: 12px; color: #9ca3af; }
.tl-weak { color: #b45309; background: #fffbeb; padding: 2px 8px; border-radius: 6px; }
.tl-mask { position: fixed; inset: 0; z-index: 100; background: rgba(15,23,42,.45); display: flex; justify-content: flex-end; color: #fff; font-size: 14px; }
.tl-drawer { width: min(680px, 94vw); height: 100%; background: #fff; color: #1f2937; overflow-y: auto; padding: 24px 26px; box-sizing: border-box; }
.tl-drawer-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; margin-bottom: 14px; }
.tl-drawer-head h3 { margin: 0 0 8px; font-size: 16px; color: #1e3a8a; }
.tl-drawer-head p { margin: 0; font-size: 13px; color: #4b5563; line-height: 1.6; }
.tl-close { border: none; background: transparent; font-size: 26px; color: #9ca3af; cursor: pointer; line-height: 1; }
.tl-drawer-meta { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; font-size: 12px; color: #9ca3af; padding-bottom: 16px; border-bottom: 1px solid #eceff4; margin-bottom: 8px; }
.tl-review-notice { background: #eff6ff; color: #1e40af; border-radius: 8px; padding: 10px 14px; font-size: 13px; line-height: 1.6; margin: 12px 0 4px; }
.tl-analysis-btn { margin-left: auto; background: #fff; color: #1e3a8a; border: 1px solid #93c5fd; border-radius: 6px; padding: 5px 12px; font-size: 12px; cursor: pointer; }
.tl-analysis-btn:hover { background: #eff6ff; }
.tl-analysis { background: #fffbeb; border: 1px solid #fde68a; border-radius: 10px; padding: 12px; margin: 12px 0; }
.tl-analysis-card { background: #fff; border: 1px solid #fde68a; border-radius: 8px; padding: 10px 12px; margin-bottom: 8px; }
.tl-analysis-head { display: flex; justify-content: space-between; gap: 10px; font-size: 12px; margin-bottom: 5px; }
.tl-analysis-head b { color: #b45309; }
.tl-analysis-head span { color: #9ca3af; }
.tl-analysis-card p { margin: 0; font-size: 13px; line-height: 1.75; color: #78350f; white-space: pre-wrap; }
.tl-analysis-empty { font-size: 12px; color: #9ca3af; }
.tl-step { padding: 16px 0; border-bottom: 1px dashed #e5e9f0; }
.tl-step-head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px; }
.tl-step-title { font-size: 14px; font-weight: 700; color: #1e3a8a; }
.tl-step-time { font-size: 12px; color: #9ca3af; }
.tl-step-q { font-size: 13px; color: #6b7280; margin-bottom: 12px; }
.tl-step-block { margin-bottom: 10px; }
.tl-step-label { display: inline-block; font-size: 11px; font-weight: 700; padding: 2px 8px; border-radius: 6px; margin-bottom: 5px; }
.tl-step-label.mine { background: #eef2ff; color: #1e3a8a; }
.tl-step-label.ref { background: #fffbeb; color: #b45309; }
.tl-step-label.pick { background: #ecfdf5; color: #047857; }
.tl-outline-block { background: #f8fafc; border: 1px solid #e5e7eb; border-radius: 10px; padding: 12px 14px; margin-bottom: 18px; }
.tl-outline-head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px; }
.tl-outline-head strong { font-size: 14px; color: #1e3a8a; }
.tl-outline-copy { background: #1e3a8a; color: #fff; border: none; border-radius: 6px; padding: 5px 12px; font-size: 12px; cursor: pointer; }
.tl-outline-block pre { margin: 0; font-family: inherit; font-size: 12px; line-height: 1.7; white-space: pre-wrap; color: #374151; }
.tl-pick { border-left: 3px solid #14b8a6; background: #f0fdfa; border-radius: 0 8px 8px 0; padding: 8px 10px; margin-bottom: 6px; }
.tl-pick-head { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
.tl-pick-head b { font-size: 13px; color: #134e4a; }
.tl-pick-tier { font-size: 10px; padding: 2px 7px; border-radius: 999px; background: #ccfbf1; color: #0f766e; }
.tl-pick-action { margin: 5px 0 0; font-size: 12px; line-height: 1.6; color: #4b5563; }
.tl-step-answer, .tl-step-ref, .tl-step-empty { margin: 0; font-size: 13px; line-height: 1.7; padding: 10px 12px; border-radius: 8px; white-space: pre-wrap; }
.tl-step-answer { background: #f7f9fc; color: #374151; }
.tl-step-ref { background: #fffdf5; color: #78350f; }
.tl-answer-toggle { font-size: 12px; font-weight: 600; padding: 5px 10px; border: 1px solid #99f6e4; background: #f0fdfa; color: #0f766e; border-radius: 6px; cursor: pointer; }
.tl-step-model { margin-top: 6px; font-size: 13px; line-height: 1.75; padding: 10px 12px; border-left: 3px solid #14b8a6; background: #f0fdfa; color: #134e4a; border-radius: 0 8px 8px 0; white-space: pre-wrap; }
.tl-step-empty { color: #9ca3af; background: #fafbfc; }
.tl-diagnosis { background: #fff7ed; border: 1px solid #fed7aa; border-radius: 10px; padding: 14px 16px; margin: 12px 0 4px; }
.tl-diagnosis.pending { background: #f9fafb; border: 1px dashed #d1d5db; color: #9ca3af; font-size: 12px; padding: 10px 14px; }
.tl-diagnosis-title { font-size: 13px; font-weight: 700; color: #9a3412; margin-bottom: 8px; }
.tl-diagnosis-title span { font-size: 11px; font-weight: 400; color: #b45309; margin-left: 6px; }
.tl-diagnosis p { margin: 0; font-size: 13px; line-height: 1.85; color: #7c2d12; white-space: pre-wrap; }
.tl-full-answer { border: 1px solid #e5e9f0; border-radius: 10px; padding: 12px 14px; margin: 14px 0; }
.tl-full-toggle { padding: 6px 12px; border: 1px solid #c7d2fe; background: #eef2ff; color: #1e3a8a; border-radius: 6px; font-size: 12px; font-weight: 700; cursor: pointer; }
.tl-full-text { margin: 10px 0 0; font-size: 13px; line-height: 1.9; color: #374151; background: #f7f9fc; border-radius: 8px; padding: 12px 14px; white-space: pre-wrap; }
.tl-drawer-foot { font-size: 12px; color: #9ca3af; padding-top: 16px; }

/* ==== 复盘：遮罩居中弹窗 + 顺序调整（2026-12-18）==== */
.tl-mask { position: fixed; inset: 0; z-index: 100; background: rgba(15,23,42,.5); display: flex; align-items: flex-start; justify-content: center; padding: 4vh 12px; color: #fff; font-size: 14px; overflow-y: auto; }
.tl-drawer { width: min(960px, 96vw); height: auto; max-height: 92vh; margin: 0 auto; overflow-y: auto; padding: 22px 28px 30px; display: flex; flex-direction: column; box-sizing: border-box; background: #fff; border-radius: 14px; box-shadow: 0 24px 70px rgba(0,0,0,.35); }
.tl-drawer > * { flex-shrink: 0; }
.tl-drawer-head { order: 0; }
.tl-drawer-meta { order: 1; }
.tl-step { order: 2; }
.tl-summary { order: 3; background: #ecfdf5; border: 1px solid #6ee7b7; border-radius: 10px; padding: 14px 16px; margin: 16px 0; }
.tl-summary pre { margin: 0; font-family: inherit; font-size: 13px; line-height: 1.85; color: #115e59; white-space: pre-wrap; word-break: break-word; }
.tl-analysis { order: 4; }
.tl-review-notice { order: 5; }
.tl-diagnosis, .tl-diagnosis.pending { order: 6; }
.tl-outline-block { order: 7; }
.tl-drawer-foot { order: 8; }
</style>
