<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted, watch } from 'vue'
import {
  interviewBoostApi as api,
  type TheoryModule,
  type Tag,
  type BoostQuestion,
  type CorpusItem,
  type BankPaper,
  type BankQuestion,
  type QuestionSource,
} from '@/api/interviewBoost'
import { track } from '@/api/activityTracker'
import AmmoWizardView from './AmmoWizardView.vue'

const props = defineProps<{
  theory: TheoryModule[]
  tags: Tag[]
  resumeRecordId?: string
  replayQuestionId?: string
  sameTypeTarget?: { theoryId: string; excludeId: string } | null
  ammoDrillQuestionId?: string
}>()
const emit = defineEmits<{
  changed: []
  goTrainingLog: []
  resumeConsumed: []
  replayConsumed: []
  sameTypeConsumed: []
  ammoDrillConsumed: []
}>()

// 续练：从「今日训练」带 recordId 过来，直接进入引导训练恢复进度
const resumeId = ref('')
watch(
  () => props.resumeRecordId,
  (id) => {
    if (id) {
      resumeId.value = id
      coachingQ.value = null
      showBank.value = false
    }
  },
  { immediate: true },
)
// 重做：从「今日训练」带题目 id 过来，直接按 by_id 重开一题（新建记录）
watch(
  () => props.replayQuestionId,
  (id) => {
    if (id) {
      resumeId.value = ''
      void replayQuestion(id)
    }
  },
)
// 从复盘页点「同类型下一题」：按题型换一道新题，强制新建训练记录
watch(
  () => props.sameTypeTarget,
  (target) => {
    if (target) void nextSameType(target.theoryId, target.excludeId)
  },
)
// 从弹药库点「用这颗去练」：按该子弹命中的真题 id 直接进向导
watch(
  () => props.ammoDrillQuestionId,
  (id) => {
    if (id) void ammoDrill(id)
  },
)

type DrawMode = 'single' | 'exam3' | 'wrong_pool' | 'by_id' | 'by_paper'
// 训练模式：v6弹药向导（原引导训练）/ 10分钟3题。单题训练已去掉。
type TrainMode = 'coaching' | 'exam3'
const trainMode = ref<TrainMode>('coaching')
const drawMode = ref<DrawMode>('single') // 抽题模式切换（保留兼容）
const requestMode = ref<DrawMode>('single') // 最近一次实际抽取方式，用于提交判定
const questions = ref<BoostQuestion[]>([])
const batchId = ref('')
const currentIdx = ref(0)

// 题库（默认展示，可筛选）
const showBank = ref(true)
const bankPapers = ref<BankPaper[]>([])
const bankLoading = ref(false)
const bankTotal = ref(0)
const bankYear = ref('')
const bankType = ref('')
const bankKeyword = ref('')
const bankSource = ref<QuestionSource | ''>('')
// 筛选条件变化留痕（用户偏好：抽题时选了什么来源/年份）
// 注意：watch 必须放在 ref 声明之后，否则 TDZ 报错会让整个组件白屏
watch(bankSource, (v, old) => { if (v !== old) track('filter_change', { field: 'source', value: v }) })
watch(bankYear, (v, old) => { if (v !== old) track('filter_change', { field: 'year', value: v }) })
const yearOptions = ref<string[]>([]) // 全量年份，来自服务端，筛选后不塌缩
const sourceOptions = ref<{ value: QuestionSource; label: string }[]>([])
const openFilter = ref<'year' | 'type' | 'source' | ''>('') // 自定义下拉展开状态
const bankSort = ref<'asc' | 'desc'>('asc') // 按考试时间排序：默认从早到晚

// 引导训练
const coachingQ = ref<BoostQuestion | null>(null)
const coachingKey = ref(0) // 换题时 +1，强制 CoachingView 重新挂载并新建记录
function toggleFilter(which: 'year' | 'type' | 'source') {
  openFilter.value = openFilter.value === which ? '' : which
}
function closeFiltersOnOutside(e: MouseEvent) {
  const el = e.target as HTMLElement
  if (!el.closest('.pv-filter')) openFilter.value = ''
}
onMounted(() => {
  document.addEventListener('click', closeFiltersOnOutside)
  void loadBank() // 默认铺出全部题目
})
onUnmounted(() => document.removeEventListener('click', closeFiltersOnOutside))
function selectYear(y: string) {
  bankYear.value = y
  openFilter.value = ''
  void loadBank()
}
function selectType(id: string) {
  bankType.value = id
  openFilter.value = ''
  void loadBank()
}
function selectSource(s: QuestionSource | '') {
  bankSource.value = s
  openFilter.value = ''
  void loadBank()
}
function sourceLabel(s: QuestionSource | string) {
  const found = sourceOptions.value.find((o) => o.value === s)
  if (found) return found.label
  return ({ gd_real: '广东真题', other_real: '外省真题', mock: '模拟题' } as Record<string, string>)[s] || '真题'
}
function isMockPaper(ry: string) { return ry.startsWith('模拟题') }
function paperMeta(ry: string) {
  const parts = ry.split('·')
  return { exam: parts[0] || '', session: parts[1] || '', theme: parts.slice(2).join('·') }
}
function paperTimeKey(ry: string): string | null {
  const m = ry.match(/(20\d{2})-(\d{2})-(\d{2})([上下]午)/)
  if (!m) return null
  return `${m[1]}-${m[2]}-${m[3]} ${m[4] === '上午' ? '0' : '1'}`
}
const sortedBankPapers = computed(() => {
  const arr = [...bankPapers.value]
  arr.sort((a, b) => {
    const ka = paperTimeKey(a.region_year)
    const kb = paperTimeKey(b.region_year)
    if (ka === null && kb === null) return a.region_year.localeCompare(b.region_year)
    if (ka === null) return 1
    if (kb === null) return -1
    const cmp = ka.localeCompare(kb) || a.region_year.localeCompare(b.region_year)
    return bankSort.value === 'asc' ? cmp : -cmp
  })
  return arr
})
function toggleBankSort() {
  bankSort.value = bankSort.value === 'asc' ? 'desc' : 'asc'
}
function typeLabel(id: string) {
  return props.theory.find((t) => t.id === id)?.question_type || id
}
function masteryLabel(tag: string) {
  return tag === 'red_weak' ? '🔴' : tag === 'yellow_normal' ? '🟡' : tag === 'green_mastered' ? '🟢' : ''
}
const currentQ = computed(() => questions.value[currentIdx.value] ?? null)
const currentTheory = computed(() =>
  props.theory.find((t) => t.id === currentQ.value?.theory_id) ?? null,
)

// 草稿纸步骤
const outline = ref<string[]>([''])
const timeSpent = ref(0)
const running = ref(false)
let ticker: number | null = null

// 提交后解锁
const unlocked = ref(false)
const sampleAnswer = ref('')
const referenceAnswers = ref<{ label: string; source: string; text: string }[]>([])
const showReferenceAnswers = ref(false)
const referenceOutline = ref('')
const recordId = ref('')
const submitted = ref(false)

// 提词卡计时
const teleprompterOn = ref(false)
const speechSec = ref(0)
const blurAfter30 = ref(false)
const SPEECH_LIMIT = 180
const amberAt = 150 // 2分30秒
let speechTicker: number | null = null

// 素材推荐
const aces = ref<CorpusItem[]>([])
const expand = ref<CorpusItem[]>([])
const masked = ref(false)
const loading = ref(false)
const msg = ref('')

function startTimer() {
  running.value = true
  if (ticker) return
  ticker = window.setInterval(() => {
    timeSpent.value += 1
  }, 1000)
}
function stopTimer() {
  running.value = false
  if (ticker) {
    clearInterval(ticker)
    ticker = null
  }
}
function resetTimer() {
  stopTimer()
  timeSpent.value = 0
}

// 题库：加载 / 指定抽题
async function openBank() {
  showBank.value = !showBank.value
  if (showBank.value && !bankPapers.value.length) await loadBank()
}
async function loadBank() {
  bankLoading.value = true
  try {
    const res = await api.questionList({
      year: bankYear.value,
      question_type: bankType.value,
      keyword: bankKeyword.value,
      source: bankSource.value,
    })
    bankPapers.value = res.papers
    bankTotal.value = res.total_questions
    if (res.available_years) yearOptions.value = res.available_years
    if (res.available_sources) sourceOptions.value = res.available_sources
  } catch (e) {
    msg.value = e instanceof Error ? e.message : String(e)
  } finally {
    bankLoading.value = false
  }
}
// 题库列表：展开查看该题网搜解析（2 份），默认收起
const openAnswerId = ref('')
function toggleBankAnswers(q: BankQuestion) {
  openAnswerId.value = openAnswerId.value === q.id ? '' : q.id
  track('bank_answer_view', { question_id: q.id })
}

// 纯题干复制：题库列表每题单独复制题干原文，不带题型标签/练习状态/出处
const copiedQuestionId = ref('')
let copiedTimer: ReturnType<typeof setTimeout> | null = null
async function copyQuestion(q: BankQuestion, ev: Event) {
  ev.stopPropagation()
  ev.preventDefault()
  const text = String(q.title || '').trim()
  if (!text) return
  try {
    await navigator.clipboard.writeText(text)
  } catch {
    // 非安全上下文（如 http 局域网访问）下 clipboard API 不可用，降级手动复制
    window.prompt('可复制以下内容（Ctrl+C）：', text)
    return
  }
  track('bank_question_copy', { question_id: q.id })
  copiedQuestionId.value = q.id
  if (copiedTimer) clearTimeout(copiedTimer)
  copiedTimer = setTimeout(() => {
    if (copiedQuestionId.value === q.id) copiedQuestionId.value = ''
  }, 1600)
}
onUnmounted(() => {
  if (copiedTimer) clearTimeout(copiedTimer)
})

async function drawOne(q: BankQuestion) {
  if (trainMode.value === 'coaching') {
    coachingQ.value = q as unknown as BoostQuestion
    showBank.value = false
    return
  }
  await runDraw('by_id', { question_id: q.id })
}
async function drawWholePaper(paper: BankPaper) {
  // 引导训练按单题走，套卷只在单题/10分钟3题模式可用
  if (trainMode.value === 'coaching') {
    msg.value = '引导训练请点单道题，一步步来。'
    return
  }
  await runDraw('by_paper', { paper: paper.region_year })
}

async function draw() {
  if (trainMode.value === 'coaching') {
    // 引导训练随机抽一题（按当前来源/年份/题型筛选）
    await runDraw('single', {}, true)
    return
  }
  await runDraw(drawMode.value)
}

function backToBank() {
  coachingQ.value = null
  resumeId.value = ''
  emit('resumeConsumed')
  questions.value = []
  showBank.value = true
  resetReset()
}
function backFromCoaching() {
  backToBank()
}
function coachingFinished() {
  coachingQ.value = null
  resumeId.value = ''
  emit('resumeConsumed')
  showBank.value = true
  emit('goTrainingLog')
}

// 复盘后重做本题：按 question_id 重新抽题，强制重建组件以新建训练记录（不覆盖旧的）
async function replayQuestion(questionId: string) {
  if (!questionId) { backFromCoaching(); return }
  track('replay_question', { question_id: questionId })
  loading.value = true
  msg.value = ''
  try {
    const res = await api.draw('by_id', { question_id: questionId })
    emit('replayConsumed')
    if (!res.questions.length) { msg.value = '找不到这道题，已返回题库。'; backFromCoaching(); return }
    resumeId.value = ''
    emit('resumeConsumed')
    showBank.value = false
    coachingQ.value = res.questions[0] as unknown as BoostQuestion
    coachingKey.value += 1
  } catch (e) {
    msg.value = e instanceof Error ? e.message : String(e)
  } finally {
    loading.value = false
  }
}

// 从弹药库带题去练：按题目 id 抽题进向导（复用 by_id 抽题链路）
async function ammoDrill(questionId: string) {
  track('ammo_drill', { question_id: questionId })
  loading.value = true
  msg.value = ''
  try {
    const res = await api.draw('by_id', { question_id: questionId })
    emit('ammoDrillConsumed')
    if (!res.questions.length) { msg.value = '找不到这道题，已返回题库。'; return }
    resumeId.value = ''
    emit('resumeConsumed')
    showBank.value = false
    trainMode.value = 'coaching'
    coachingQ.value = res.questions[0] as unknown as BoostQuestion
    coachingKey.value += 1
  } catch (e) {
    msg.value = e instanceof Error ? e.message : String(e)
  } finally {
    loading.value = false
  }
}

// 复盘后练同类型下一题：按 theory_id 随机抽一道（排除刚做的题，抽到同一道也能接受）
async function nextSameType(theoryId: string, excludeId: string) {
  track('next_same_type', { theory_id: theoryId, exclude_id: excludeId })
  loading.value = true
  msg.value = ''
  emit('sameTypeConsumed')
  try {
    let picked: BoostQuestion | null = null
    if (theoryId) {
      const res = await api.draw('single', { theory_id: theoryId })
      picked = (res.questions || []).find((q) => q.id !== excludeId) as unknown as BoostQuestion
        || (res.questions[0] as unknown as BoostQuestion) || null
    }
    if (!picked) {
      msg.value = '这一类暂时没有别的题了，已返回题库。'
      backFromCoaching()
      return
    }
    resumeId.value = ''
    emit('resumeConsumed')
    showBank.value = false
    coachingQ.value = picked
    coachingKey.value += 1
  } catch (e) {
    msg.value = e instanceof Error ? e.message : String(e)
  } finally {
    loading.value = false
  }
}
async function runDraw(
  mode: DrawMode,
  opts: { question_id?: string; paper?: string } = {},
  forCoaching = false,
) {
  loading.value = true
  msg.value = ''
  resetReset()
  try {
    const res = await api.draw(mode, {
      ...opts,
      year: bankYear.value,
      source: bankSource.value,
    })
    track('question_draw', {
      mode,
      source: bankSource.value,
      year: bankYear.value,
      count: res.questions.length,
      train_mode: trainMode.value,
    })
    requestMode.value = mode
    questions.value = res.questions
    batchId.value = res.batch_id || ''
    currentIdx.value = 0
    if (!questions.value.length) {
      msg.value = '没有抽到题目，试试放宽筛选。'
      return
    }
    showBank.value = false
    if (forCoaching) {
      coachingQ.value = questions.value[0]
      return
    }
    await loadRecommend()
    startTimer()
  } catch (e) {
    msg.value = e instanceof Error ? e.message : String(e)
  } finally {
    loading.value = false
  }
}

function resetReset() {
  unlocked.value = false
  sampleAnswer.value = ''
  referenceAnswers.value = []
  showReferenceAnswers.value = false
  referenceOutline.value = ''
  submitted.value = false
  recordId.value = ''
  outline.value = ['']
  stopTeleprompter()
}

async function loadRecommend() {
  const tags = currentQ.value?.tags_list ?? []
  try {
    const res = await api.recommend(tags)
    aces.value = res.aces
    expand.value = res.expand
  } catch {
    aces.value = []
    expand.value = []
  }
}

function addStep() {
  if (outline.value.length < 8) outline.value.push('')
}
function removeStep(i: number) {
  if (outline.value.length > 1) outline.value.splice(i, 1)
}
function attachCode(code: string) {
  const text = outline.value.join(' ')
  if (text.includes(code)) return
  const last = outline.value[outline.value.length - 1]
  outline.value[outline.value.length - 1] = last ? `${last}｜${code}` : code
}

async function submitOutline() {
  const steps = outline.value.map((s) => s.trim()).filter(Boolean)
  if (!steps.length || !currentQ.value) {
    msg.value = '先写下至少一条提纲步骤。'
    return
  }
  loading.value = true
  msg.value = ''
  stopTimer()
  try {
    const res = await api.saveOutline({
      question_id: currentQ.value.id,
      outline: steps,
      time_spent_sec: timeSpent.value,
      batch_id: batchId.value,
      mode: requestMode.value === 'exam3' || requestMode.value === 'by_paper' ? 'exam_10min' : 'single',
    })
    recordId.value = res.record_id
    sampleAnswer.value = res.sample_answer || ''
    referenceOutline.value = res.reference_outline || ''
    referenceAnswers.value = (res as any).reference_answers || []
    showReferenceAnswers.value = false
    unlocked.value = true
    submitted.value = true
  } catch (e) {
    msg.value = e instanceof Error ? e.message : String(e)
  } finally {
    loading.value = false
  }
}

async function markMastery(tag: string) {
  if (!recordId.value) return
  loading.value = true
  try {
    const res = await api.setMastery(recordId.value, {
      proficiency_tag: tag,
      clean_transcript: '',
      decision_score: 0,
    })
    if (res.promotion_suggestion) {
      msg.value = '该题型近 3 次表现优异，建议在「知识与素材」页手动晋级脱拐等级。'
    } else {
      msg.value = '已记录体感评级，可在「会议复盘」页查看。'
    }
    emit('changed')
    nextQuestion()
  } catch (e) {
    msg.value = e instanceof Error ? e.message : String(e)
  } finally {
    loading.value = false
  }
}

function nextQuestion() {
  if (currentIdx.value + 1 < questions.value.length) {
    currentIdx.value += 1
    resetReset()
    outline.value = ['']
    void loadRecommend()
    startTimer()
  } else {
    questions.value = []
  }
}

function startTeleprompter() {
  speechSec.value = 0
  teleprompterOn.value = true
  if (speechTicker) return
  speechTicker = window.setInterval(() => {
    speechSec.value += 1
    if (blurAfter30.value && speechSec.value >= SPEECH_LIMIT + 30) {
      stopTeleprompter()
    }
  }, 1000)
}
function stopTeleprompter() {
  teleprompterOn.value = false
  if (speechTicker) {
    clearInterval(speechTicker)
    speechTicker = null
  }
}
const speechProgress = computed(() => Math.min(speechSec.value / SPEECH_LIMIT, 1) * 100)
const speechPhase = computed(() => {
  if (speechSec.value >= SPEECH_LIMIT) return 'over'
  if (speechSec.value >= amberAt) return 'amber'
  return 'normal'
})
function fmt(sec: number) {
  const m = Math.floor(sec / 60)
  const s = sec % 60
  return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`
}

onUnmounted(() => {
  stopTimer()
  stopTeleprompter()
})
</script>

<template>
  <div class="pv">
    <!-- v6 弹药向导：全屏三步流程（新练 or 续练） -->
    <AmmoWizardView
      v-if="coachingQ || resumeId"
      :key="coachingKey"
      :question="coachingQ || undefined"
      :resume-record-id="resumeId || undefined"
      :type-label="coachingQ ? typeLabel(coachingQ.theory_id) : undefined"
      :tags="coachingQ?.tags_list"
      :scene-tags="coachingQ?.scene_tags_list"
      @back="backFromCoaching"
      @finished="coachingFinished"
    />

    <template v-else>
      <!-- 动线引导：让第一次用的人知道这条线怎么走 -->
      <div v-if="trainMode === 'coaching'" class="pv-guide">
        <span class="pv-guide-title">怎么用好弹药向导</span>
        <span class="pv-guide-step"><b>1</b> 抽一题，先自己想、写下关键词</span>
        <span class="pv-guide-arrow">→</span>
        <span class="pv-guide-step"><b>2</b> 掀开候选弹药，挑几颗补进提纲</span>
        <span class="pv-guide-arrow">→</span>
        <span class="pv-guide-step"><b>3</b> 照提纲开口说，再对照真题解析</span>
      </div>
      <!-- 训练模式切换：弹药向导 / 10分钟3题（单题训练已去掉） -->
      <div class="pv-controls">
        <div class="pv-mode-switch">
          <button :class="{ active: trainMode === 'coaching' }" @click="trainMode = 'coaching'">弹药向导</button>
          <button :class="{ active: trainMode === 'exam3' }" @click="trainMode = 'exam3'">10分钟3题</button>
        </div>
        <button class="pv-draw-btn" :disabled="loading" @click="draw">
          {{ loading ? '抽取中…' : trainMode === 'coaching' ? '向导抽一题' : '抽取套卷' }}
        </button>
        <span class="pv-mode-tip">
          {{ trainMode === 'coaching' ? '先想后看，掀开真题拆出的弹药，三步搭出答题提纲' : '抽取套卷，限时实战' }}
        </span>
        <span v-if="trainMode === 'exam3' && questions.length" class="pv-batch">套卷批次：{{ batchId }}</span>
      </div>

      <div v-if="msg" class="pv-msg">{{ msg }}</div>

    <!-- 真题题库：按套卷分组，可筛年份/题型/关键词，指定单题或整套开练 -->
    <div v-if="showBank" class="pv-bank">
      <div class="pv-bank-filters">
        <div class="pv-filter">
          <button class="pv-filter-btn" :class="{ opened: openFilter === 'year' }" @click="toggleFilter('year')">
            {{ bankYear || '全部年份' }} <span class="pv-filter-caret">▾</span>
          </button>
          <div v-if="openFilter === 'year'" class="pv-filter-menu">
            <div class="pv-filter-opt" :class="{ active: !bankYear }" @click="selectYear('')">全部年份</div>
            <div
              v-for="y in yearOptions"
              :key="y"
              class="pv-filter-opt"
              :class="{ active: bankYear === y }"
              @click="selectYear(y)"
            >{{ y }}</div>
          </div>
        </div>
        <div class="pv-filter">
          <button class="pv-filter-btn" :class="{ opened: openFilter === 'type' }" @click="toggleFilter('type')">
            {{ bankType ? typeLabel(bankType) : '全部题型' }} <span class="pv-filter-caret">▾</span>
          </button>
          <div v-if="openFilter === 'type'" class="pv-filter-menu">
            <div class="pv-filter-opt" :class="{ active: !bankType }" @click="selectType('')">全部题型</div>
            <div
              v-for="t in theory"
              :key="t.id"
              class="pv-filter-opt"
              :class="{ active: bankType === t.id }"
              @click="selectType(t.id)"
            >{{ t.question_type }}</div>
          </div>
        </div>
        <div class="pv-filter">
          <button class="pv-filter-btn" :class="{ opened: openFilter === 'source' }" @click="toggleFilter('source')">
            {{ bankSource ? sourceLabel(bankSource) : '全部来源' }} <span class="pv-filter-caret">▾</span>
          </button>
          <div v-if="openFilter === 'source'" class="pv-filter-menu">
            <div class="pv-filter-opt" :class="{ active: !bankSource }" @click="selectSource('')">全部来源</div>
            <div
              v-for="o in sourceOptions"
              :key="o.value"
              class="pv-filter-opt"
              :class="{ active: bankSource === o.value }"
              @click="selectSource(o.value)"
            >{{ o.label }}</div>
          </div>
        </div>
        <input
          v-model="bankKeyword"
          class="pv-bank-search"
          placeholder="搜题干 / 主题关键词，回车搜索"
          @keyup.enter="loadBank"
        />
        <button class="pv-bank-go" :disabled="bankLoading" @click="loadBank">
          {{ bankLoading ? '筛选中…' : '筛选' }}
        </button>
        <button
          class="pv-bank-sort"
          type="button"
          :title="bankSort === 'asc' ? '当前按考试时间从早到晚，点击切换为从晚到早' : '当前按考试时间从晚到早，点击切换为从早到晚'"
          @click="toggleBankSort"
        >{{ bankSort === 'asc' ? '时间 ↑ 从早到晚' : '时间 ↓ 从晚到早' }}</button>
        <span class="pv-bank-count">共 {{ bankTotal }} 题 / {{ bankPapers.length }} 套</span>
      </div>

      <div v-if="bankLoading && !bankPapers.length" class="pv-bank-empty">加载题库中…</div>
      <div v-else-if="!bankPapers.length" class="pv-bank-empty">没有符合条件的题目，换个筛选试试。</div>

      <div v-for="paper in sortedBankPapers" :key="paper.region_year" class="pv-paper-card">
        <div class="pv-paper-card-head">
          <div class="pv-paper-card-meta">
            <span
              class="pv-paper-src"
              :class="'src-' + (paper.questions[0]?.source || 'gd_real')"
            >{{ sourceLabel(paper.questions[0]?.source || 'gd_real') }}</span>
            <span class="pv-paper-exam">{{ paperMeta(paper.region_year).exam }}</span>
            <span class="pv-paper-session">{{ paperMeta(paper.region_year).session }}</span>
            <span class="pv-paper-theme">{{ paperMeta(paper.region_year).theme }}</span>
          </div>
          <button
            v-if="trainMode !== 'coaching'"
            class="pv-paper-all"
            :disabled="loading"
            @click="drawWholePaper(paper)"
          >
            {{ loading ? '…' : isMockPaper(paper.region_year) ? '练这组 →' : '练整套 →' }}
          </button>
        </div>
        <details v-if="paper.questions[0]?.material" class="pv-bank-material">
          <summary>📄 背景材料（{{ paper.questions[0].material.length }} 字）· 点开查看</summary>
          <div class="pv-bank-material-body">{{ paper.questions[0].material }}</div>
        </details>
        <div class="pv-paper-qs">
          <div v-for="q in paper.questions" :key="q.id" class="pv-bank-q-wrap">
            <div class="pv-bank-q">
              <button class="pv-bank-q-main" :disabled="loading" @click="drawOne(q)">
                <span class="pv-bank-q-idx">{{ typeLabel(q.theory_id) }}</span>
                <span class="pv-bank-q-title">{{ q.title }}</span>
              </button>
              <button
                class="pv-bank-q-answer"
                type="button"
                @click="toggleBankAnswers(q)"
              >{{ openAnswerId === q.id ? '收起解析' : `查看解析（${q.reference_answers?.length || 0}份）` }}</button>
              <button
                class="pv-bank-q-copy"
                type="button"
                :title="'复制纯题干：' + q.title"
                @click="copyQuestion(q, $event)"
              >{{ copiedQuestionId === q.id ? '已复制' : '复制' }}</button>
              <span class="pv-bank-q-state">
                <span v-if="q.practice_count" class="pv-bank-done">练 {{ q.practice_count }} 次</span>
                <span v-if="masteryLabel(q.last_proficiency)" class="pv-bank-mastery">{{ masteryLabel(q.last_proficiency) }}</span>
                <span v-if="!q.practice_count" class="pv-bank-new">未练</span>
              </span>
            </div>
            <div v-if="openAnswerId === q.id" class="pv-bank-answers">
              <div class="pv-bank-answers-tip">以下为网搜真题解析，供对照参考，非唯一标准答案。</div>
              <div v-for="(ans, ai) in (q.reference_answers || [])" :key="ai" class="pv-bank-answer">
                <h5>{{ ans.label || ('参考答案' + (ai + 1)) }}<span v-if="ans.source" class="pv-ref-src"> · {{ ans.source }}</span></h5>
                <p>{{ ans.text }}</p>
              </div>
              <div v-if="!q.reference_answers?.length" class="pv-bank-answers-tip">暂无解析。</div>
            </div>
          </div>
        </div>
      </div>
    </div>

    <div v-if="!currentQ && !showBank" class="pv-empty">
      <div class="pv-empty-icon">✎</div>
      <p>点上面「抽一题」或回题库选题。</p>
      <button class="pv-back-bank" @click="showBank = true">← 返回题库</button>
    </div>

    <div v-else-if="currentQ" class="pv-stage">
      <!-- 左：题干 + 草稿纸 -->
      <section class="pv-paper">
        <div class="pv-paper-head">
          <span class="pv-paper-label">{{ currentQ.region_year }}</span>
          <span class="pv-paper-type">{{ currentQ.theory_id }}</span>
          <span v-if="questions.length > 1" class="pv-paper-progress">第 {{ currentIdx + 1 }}/{{ questions.length }} 题</span>
        </div>
        <p class="pv-question">{{ currentQ.title }}</p>

        <details v-if="(currentQ as any).material" class="pv-material">
          <summary>📄 背景材料（材料结构化题）· 点开阅读</summary>
          <div class="pv-material-body">{{ (currentQ as any).material }}</div>
        </details>

        <div v-if="currentTheory" class="pv-mantra">
          <span class="pv-mantra-tag">破题口诀</span>
          {{ currentTheory.mantra || '（该题型口诀待补充）' }}
        </div>

        <div class="pv-outline-head">
          <span>草稿纸提纲（每条 ≤ 25 字）</span>
          <span class="pv-timer" :class="{ warn: timeSpent >= 480 }">⏱ {{ fmt(timeSpent) }}</span>
        </div>
        <div class="pv-outline-steps">
          <div v-for="(step, i) in outline" :key="i" class="pv-step">
            <span class="pv-step-no">{{ i + 1 }}</span>
            <input
              v-model="outline[i]"
              maxlength="25"
              class="pv-step-input"
              :placeholder="i === 0 ? '表态 / 破题（如：表态+多维切入）' : '步骤 ' + (i + 1) + '：挂代号 + 展开'"
              @focus="startTimer"
            />
            <button class="pv-step-del" title="删除" @click="removeStep(i)">×</button>
          </div>
        </div>
        <button class="pv-add-step" :disabled="outline.length >= 8" @click="addStep">＋ 增加环节</button>

        <div class="pv-submit-row">
          <button class="pv-submit" :disabled="submitted" @click="submitOutline">
            {{ submitted ? '已提交提纲' : '提交提纲 · 解锁参考答案' }}
          </button>
          <span class="pv-hint">提交后才会显示高分答案，防止边看边抄。</span>
        </div>

        <!-- 解锁后的对照 -->
        <div v-if="unlocked" class="pv-unlocked">
          <div class="pv-benchmark">
            <h4>标杆参考提纲</h4>
            <p>{{ referenceOutline || '（尚未生成，标杆答案暂空）' }}</p>
          </div>
          <div class="pv-answer">
            <button class="pv-ref-toggle" @click="showReferenceAnswers = !showReferenceAnswers">
              {{ showReferenceAnswers ? '收起参考答案 ▴' : '参考答案（' + (referenceAnswers.length || 1) + '）展开 ▾' }}
            </button>
            <div v-if="showReferenceAnswers" class="pv-ref-list">
              <div v-for="(ans, ai) in referenceAnswers" :key="ai" class="pv-ref-item">
                <h5>{{ ans.label || ('参考答案' + (ai + 1)) }}<span v-if="ans.source" class="pv-ref-src"> · {{ ans.source }}</span></h5>
                <p>{{ ans.text }}</p>
              </div>
              <div v-if="!referenceAnswers.length" class="pv-ref-item">
                <h5>参考答案</h5>
                <p>{{ sampleAnswer || '（尚未生成，标杆答案暂空）' }}</p>
              </div>
            </div>
          </div>
          <div class="pv-mastery">
            <span>对照示范重述一遍，选体感评级：</span>
            <button class="pv-m-red" :disabled="loading" @click="markMastery('red_weak')">🔴 卡壳偏题</button>
            <button class="pv-m-yellow" :disabled="loading" @click="markMastery('yellow_normal')">🟡 待巩固</button>
            <button class="pv-m-green" :disabled="loading" @click="markMastery('green_mastered')">🟢 已掌握</button>
          </div>
        </div>
      </section>

      <!-- 右：弹药推荐 -->
      <aside class="pv-ammo">
        <div class="pv-ammo-head">
          <span>论证弹药</span>
          <label class="pv-mask-toggle">
            <input type="checkbox" v-model="masked" /> 记忆刮刮乐
          </label>
        </div>
        <div class="pv-ammo-group">
          <h4>🏆 你的王牌案例</h4>
          <div v-for="c in aces" :key="c.id" class="pv-ammo-card ace" @click="attachCode(c.short_code)">
            <div class="pv-ammo-code">{{ masked ? (c.memory_hint || 'hint') : c.short_code }}</div>
            <div class="pv-ammo-content">{{ masked ? '先看提示词，回忆后再挂代号' : c.content }}</div>
            <div class="pv-ammo-meta">用过 {{ c.usage_count }} 次 · 点卡片挂到提纲</div>
          </div>
          <p v-if="!aces.length" class="pv-ammo-empty">暂无王牌案例</p>
        </div>
        <div class="pv-ammo-group">
          <h4>✨ 推荐拓展案例</h4>
          <div v-for="c in expand" :key="c.id" class="pv-ammo-card" @click="attachCode(c.short_code)">
            <div class="pv-ammo-code">{{ masked ? (c.memory_hint || 'hint') : c.short_code }}</div>
            <div class="pv-ammo-content">{{ masked ? '先看提示词，回忆后再挂代号' : c.content }}</div>
            <div class="pv-ammo-meta">点卡片挂到提纲</div>
          </div>
          <p v-if="!expand.length" class="pv-ammo-empty">暂无匹配素材</p>
        </div>
      </aside>
    </div>

    <!-- 提词浮窗 -->
    <div v-if="teleprompterOn" class="pv-tele-card" :class="'phase-' + speechPhase">
      <div class="pv-tele-head">
        <span>提词卡 · {{ fmt(speechSec) }}</span>
        <label class="pv-blur-toggle">
          <input type="checkbox" v-model="blurAfter30" /> 30秒后自动脱稿
        </label>
        <button @click="stopTeleprompter">收起</button>
      </div>
      <div class="pv-tele-outline">
        <span v-for="(s, i) in outline.filter(Boolean)" :key="i">{{ s }}</span>
      </div>
      <div class="pv-tele-bar">
        <div class="pv-tele-fill" :style="{ width: speechProgress + '%' }"></div>
        <span class="pv-tele-mark">2:30</span>
      </div>
    </div>
    <button v-if="currentQ && !teleprompterOn" class="pv-tele-launch" @click="startTeleprompter">
      🎤 展开提词卡开始作答（3分钟计时）
    </button>
    </template>
  </div>
</template>

<style scoped>
.pv { font-size: 14px; }
.pv-guide { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; background: #eff6ff; border: 1px solid #dbeafe; border-left: 3px solid #1e3a8a; border-radius: 8px; padding: 9px 14px; margin-bottom: 14px; font-size: 12px; color: #374151; }
.pv-guide-title { font-weight: 700; color: #1e3a8a; margin-right: 4px; }
.pv-guide-step { display: inline-flex; align-items: center; gap: 5px; }
.pv-guide-step b { display: inline-flex; align-items: center; justify-content: center; width: 17px; height: 17px; border-radius: 50%; background: #1e3a8a; color: #fff; font-size: 10px; }
.pv-guide-arrow { color: #93c5fd; }
.pv-controls {
  display: flex; align-items: center; gap: 12px; flex-wrap: wrap; margin-bottom: 16px;
}
.pv-mode-switch { display: flex; background: #eef0f4; border-radius: 8px; padding: 3px; }
.pv-mode-switch button {
  border: none; background: transparent; padding: 7px 14px; border-radius: 6px;
  font-size: 13px; color: #6b7280; cursor: pointer; font-weight: 600;
}
.pv-mode-switch button.active { background: #fff; color: #1e3a8a; box-shadow: 0 1px 2px rgba(0,0,0,.08); }
.pv-draw-btn {
  padding: 8px 20px; border: none; border-radius: 8px; background: #1e3a8a; color: #fff;
  font-weight: 700; font-size: 13px; cursor: pointer;
}
.pv-draw-btn:disabled { opacity: .6; cursor: default; }
.pv-bank-btn {
  padding: 8px 16px; border: 1px solid #c7d2fe; border-radius: 8px; background: #fff;
  color: #1e3a8a; font-weight: 700; font-size: 13px; cursor: pointer;
}
.pv-bank-btn.active { background: #1e3a8a; color: #fff; }
.pv-batch { font-size: 12px; color: #6b7280; }
.pv-mode-tip { font-size: 12px; color: #9ca3af; }
.pv-back-bank { margin-top: 10px; padding: 8px 16px; border: 1px solid #c7d2fe; border-radius: 8px; background: #fff; color: #1e3a8a; cursor: pointer; font-size: 13px; font-weight: 600; }
.pv-paper-src { font-size: 11px; padding: 2px 8px; border-radius: 999px; font-weight: 700; background: #eef2ff; color: #1e3a8a; }
.pv-paper-src.src-mock { background: #ecfdf5; color: #047857; }
.pv-paper-src.src-other_real { background: #fffbeb; color: #b45309; }

/* 真题题库 */
.pv-bank {
  background: #fff; border: 1px solid #eceff4; border-radius: 12px;
  padding: 18px 20px; margin-bottom: 18px; box-shadow: 0 1px 4px rgba(30,58,138,.06);
}
.pv-bank-filters { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; margin-bottom: 16px; }
.pv-bank-search {
  padding: 7px 10px; border: 1px solid #d8dde6; border-radius: 8px;
  font-size: 13px; font-family: inherit; color: #1f2937; background: #fff;
}
.pv-bank-search:focus { outline: none; border-color: #1e3a8a; }
.pv-bank-search { flex: 1; min-width: 200px; }
/* 自定义下拉（原生 select 在内嵌面板里弹不出选项） */
.pv-filter { position: relative; }
.pv-filter-btn {
  min-width: 120px; display: flex; align-items: center; justify-content: space-between; gap: 8px;
  padding: 7px 10px; border: 1px solid #d8dde6; border-radius: 8px; background: #fff;
  font-size: 13px; font-family: inherit; color: #1f2937; cursor: pointer;
}
.pv-filter-btn.opened { border-color: #1e3a8a; }
.pv-filter-caret { color: #9ca3af; font-size: 11px; }
.pv-filter-menu {
  position: absolute; top: calc(100% + 4px); left: 0; z-index: 50;
  min-width: 100%; max-height: 260px; overflow-y: auto;
  background: #fff; border: 1px solid #d8dde6; border-radius: 8px;
  box-shadow: 0 8px 24px rgba(0,0,0,.12); padding: 4px;
}
.pv-filter-opt {
  padding: 7px 10px; border-radius: 6px; font-size: 13px; color: #374151;
  cursor: pointer; white-space: nowrap;
}
.pv-filter-opt:hover { background: #f7f9fc; }
.pv-filter-opt.active { background: #eef2ff; color: #1e3a8a; font-weight: 700; }
.pv-bank-go {
  padding: 7px 16px; border: none; border-radius: 8px; background: #1e3a8a; color: #fff;
  font-size: 13px; font-weight: 700; cursor: pointer;
}
.pv-bank-go:disabled { opacity: .6; cursor: default; }
.pv-bank-sort {
  padding: 7px 12px; border: 1px solid #cbd5e1; border-radius: 8px; background: #fff;
  color: #1e3a8a; font-size: 12px; font-weight: 700; cursor: pointer; white-space: nowrap;
}
.pv-bank-sort:hover { background: #eef2ff; border-color: #93c5fd; }
.pv-bank-count { font-size: 12px; color: #9ca3af; margin-left: auto; }
.pv-bank-empty { text-align: center; color: #9ca3af; font-size: 13px; padding: 30px 10px; }
.pv-paper-card { border: 1px solid #e5e9f0; border-radius: 10px; margin-bottom: 12px; overflow: hidden; }
.pv-paper-card-head {
  display: flex; align-items: center; justify-content: space-between; gap: 12px;
  background: #f7f9fc; padding: 10px 14px; border-bottom: 1px solid #eceff4;
}
.pv-paper-card-meta { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; font-size: 12px; }
.pv-paper-exam { font-weight: 700; color: #1e3a8a; }
.pv-paper-session { color: #b45309; background: #fffbeb; padding: 1px 7px; border-radius: 999px; }
.pv-paper-theme { color: #6b7280; }
.pv-paper-all {
  flex: 0 0 auto; padding: 6px 12px; border: 1px solid #1e3a8a; background: #1e3a8a;
  color: #fff; border-radius: 6px; font-size: 12px; font-weight: 700; cursor: pointer;
}
.pv-paper-all:disabled { opacity: .6; cursor: default; }
.pv-bank-material { margin: 0 14px; border: 1px solid #fde68a; background: #fffbeb; border-radius: 8px; }
.pv-bank-material summary {
  cursor: pointer; padding: 7px 12px; font-size: 12px; color: #92400e;
  font-weight: 600; list-style: none;
}
.pv-bank-material summary::-webkit-details-marker { display: none; }
.pv-bank-material-body {
  padding: 2px 12px 10px; font-size: 12px; line-height: 1.8;
  color: #78350f; white-space: pre-wrap; max-height: 220px; overflow-y: auto;
}
.pv-paper-qs { padding: 6px 14px; }
.pv-bank-q {
  display: flex; align-items: center; gap: 10px; padding: 8px 0;
  border-bottom: 1px dashed #eef0f4;
}
.pv-bank-q:last-child { border-bottom: none; }
.pv-bank-q-main {
  flex: 1; min-width: 0; display: flex; gap: 10px; align-items: flex-start;
  border: none; background: transparent; text-align: left; cursor: pointer; padding: 0;
}
.pv-bank-q-main:disabled { cursor: default; }
.pv-bank-q-main:hover .pv-bank-q-title { color: #1e3a8a; }
.pv-bank-q-copy {
  flex: 0 0 auto; padding: 3px 9px; border: 1px solid #d8dee9; border-radius: 6px;
  background: #fff; color: #6b7280; font-size: 11px; cursor: pointer; white-space: nowrap;
}
.pv-bank-q-copy:hover { border-color: #1e3a8a; color: #1e3a8a; background: #f1f5fb; }
.pv-bank-q-answer {
  flex: 0 0 auto; padding: 3px 9px; border: 1px solid #c7d2fe; border-radius: 6px;
  background: #eef2ff; color: #1e40af; font-size: 11px; cursor: pointer; white-space: nowrap;
}
.pv-bank-q-answer:hover { border-color: #1e3a8a; background: #e0e7ff; }
.pv-bank-answers { background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; margin: 2px 0 10px; padding: 10px 14px; }
.pv-bank-answers-tip { font-size: 11px; color: #94a3b8; margin-bottom: 8px; }
.pv-bank-answer { padding: 8px 0; border-top: 1px dashed #e2e8f0; }
.pv-bank-answer:first-of-type { border-top: none; }
.pv-bank-answer h5 { margin: 0 0 5px; font-size: 12px; color: #1e40af; }
.pv-bank-answer p { margin: 0; font-size: 12px; line-height: 1.7; color: #475569; white-space: pre-wrap; }
.pv-bank-q-idx {
  flex: 0 0 auto; font-size: 11px; color: #1e3a8a; background: #eef2ff;
  padding: 2px 7px; border-radius: 999px; font-weight: 600;
}
.pv-bank-q-title { font-size: 13px; color: #374151; line-height: 1.6; }
.pv-bank-q-state { flex: 0 0 auto; display: flex; gap: 6px; align-items: center; font-size: 11px; }
.pv-bank-done { color: #6b7280; }
.pv-bank-mastery { font-size: 13px; }
.pv-bank-new { color: #b45309; }
.pv-msg {
  background: #fffbeb; color: #92400e; padding: 8px 14px; border-radius: 8px;
  margin-bottom: 14px; font-size: 13px; border: 1px solid #fde68a;
}
.pv-empty {
  text-align: center; padding: 70px 20px; background: #fff; border-radius: 12px;
  border: 1px dashed #d8dde6;
}
.pv-empty-icon { font-size: 40px; color: #c7cfdd; }
.pv-empty p { margin: 10px 0 4px; font-size: 15px; color: #374151; font-weight: 600; }
.pv-empty-sub { font-size: 13px !important; color: #9ca3af !important; font-weight: 400 !important; }
.pv-stage { display: grid; grid-template-columns: minmax(0, 1.6fr) minmax(0, 1fr); gap: 18px; align-items: start; }
.pv-paper {
  background: #fff; border-radius: 12px; padding: 24px 26px;
  box-shadow: 0 1px 4px rgba(30,58,138,.06); border: 1px solid #eceff4;
}
.pv-paper-head { display: flex; gap: 10px; align-items: center; margin-bottom: 14px; flex-wrap: wrap; }
.pv-paper-label { font-size: 12px; color: #6b7280; }
.pv-paper-type { font-size: 12px; color: #1e3a8a; background: #eef2ff; padding: 2px 8px; border-radius: 999px; font-weight: 600; }
.pv-paper-progress { margin-left: auto; font-size: 12px; color: #b45309; font-weight: 600; }
.pv-question { font-size: 16px; line-height: 1.7; color: #1f2937; margin: 0 0 16px; font-weight: 500; }
.pv-material { margin: 0 0 16px; border: 1px solid #fde68a; background: #fffbeb; border-radius: 8px; }
.pv-material summary { cursor: pointer; padding: 9px 12px; font-size: 13px; color: #92400e; font-weight: 600; list-style: none; }
.pv-material summary::-webkit-details-marker { display: none; }
.pv-material summary::before { content: "▸ "; color: #d97706; }
.pv-material[open] summary::before { content: "▾ "; }
.pv-material-body { padding: 2px 14px 12px; font-size: 13px; line-height: 1.9; color: #78350f; white-space: pre-wrap; }
.pv-mantra {
  background: #f0f5ff; border-left: 3px solid #1e3a8a; padding: 10px 14px;
  border-radius: 0 8px 8px 0; color: #1e3a8a; font-size: 13px; margin-bottom: 20px;
}
.pv-mantra-tag { font-weight: 700; margin-right: 8px; }
.pv-outline-head {
  display: flex; justify-content: space-between; align-items: center;
  font-size: 13px; font-weight: 600; color: #374151; margin-bottom: 10px;
}
.pv-timer { font-variant-numeric: tabular-nums; color: #1e3a8a; }
.pv-timer.warn { color: #dc2626; }
.pv-outline-steps { display: flex; flex-direction: column; gap: 8px; }
.pv-step { display: flex; align-items: center; gap: 8px; }
.pv-step-no {
  width: 24px; height: 24px; flex: 0 0 24px; border-radius: 50%; background: #1e3a8a;
  color: #fff; font-size: 12px; display: flex; align-items: center; justify-content: center; font-weight: 700;
}
.pv-step-input {
  flex: 1; min-width: 0; padding: 8px 12px; border: 1px solid #d8dde6; border-radius: 8px;
  font-size: 14px; font-family: inherit; color: #1f2937;
}
.pv-step-input:focus { outline: none; border-color: #1e3a8a; box-shadow: 0 0 0 2px rgba(30,58,138,.1); }
.pv-step-del { border: none; background: transparent; color: #9ca3af; font-size: 18px; cursor: pointer; }
.pv-add-step {
  margin-top: 10px; padding: 6px 12px; border: 1px dashed #93a4c4; background: #fff;
  color: #1e3a8a; border-radius: 8px; cursor: pointer; font-size: 13px;
}
.pv-add-step:disabled { opacity: .5; cursor: default; }
.pv-submit-row { display: flex; align-items: center; gap: 12px; margin-top: 18px; flex-wrap: wrap; }
.pv-submit {
  padding: 10px 20px; border: none; border-radius: 8px; background: #1e3a8a; color: #fff;
  font-weight: 700; cursor: pointer; font-size: 14px;
}
.pv-submit:disabled { background: #9ca3af; cursor: default; }
.pv-hint { font-size: 12px; color: #9ca3af; }
.pv-unlocked { margin-top: 20px; border-top: 1px solid #eceff4; padding-top: 18px; }
.pv-benchmark, .pv-answer { margin-bottom: 14px; }
.pv-benchmark h4, .pv-answer h4 { margin: 0 0 6px; font-size: 13px; color: #1e3a8a; }
.pv-benchmark p { margin: 0; font-size: 14px; color: #374151; background: #f0f5ff; padding: 10px 12px; border-radius: 8px; }
.pv-answer p { margin: 0; font-size: 13px; line-height: 1.7; color: #374151; background: #fafbfc; padding: 12px; border-radius: 8px; white-space: pre-wrap; }
.pv-ref-toggle { border: 1px solid #1e3a8a; background: #eef2ff; color: #1e3a8a; border-radius: 6px; padding: 7px 14px; cursor: pointer; font-size: 13px; font-weight: 600; margin-bottom: 6px; }
.pv-ref-toggle:hover { background: #1e3a8a; color: #fff; }
.pv-ref-list { display: flex; flex-direction: column; gap: 12px; margin-top: 8px; }
.pv-ref-item { border: 1px solid #e5eaf3; border-radius: 8px; overflow: hidden; }
.pv-ref-item h5 { margin: 0; padding: 8px 12px; font-size: 12px; color: #1e3a8a; background: #f5f7fc; border-bottom: 1px solid #eef0f6; }
.pv-ref-src { color: #9ca3af; font-weight: 400; }
.pv-ref-item p { border-radius: 0; background: #fff; }
.pv-mastery { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; font-size: 13px; color: #6b7280; }
.pv-mastery button { padding: 7px 12px; border: 1px solid #d1d5db; border-radius: 8px; background: #fff; cursor: pointer; font-size: 13px; font-weight: 600; }
.pv-m-red { color: #b91c1c; } .pv-m-yellow { color: #b45309; } .pv-m-green { color: #15803d; }
.pv-ammo { background: #fff; border-radius: 12px; padding: 20px; box-shadow: 0 1px 4px rgba(30,58,138,.06); border: 1px solid #eceff4; }
.pv-ammo-head { display: flex; justify-content: space-between; align-items: center; font-weight: 700; color: #1e3a8a; margin-bottom: 14px; }
.pv-mask-toggle { font-size: 12px; font-weight: 400; color: #6b7280; cursor: pointer; }
.pv-ammo-group { margin-bottom: 18px; }
.pv-ammo-group h4 { font-size: 13px; margin: 0 0 8px; color: #374151; }
.pv-ammo-card { border: 1px solid #e5e9f0; border-radius: 8px; padding: 10px 12px; margin-bottom: 8px; cursor: pointer; transition: border-color .15s; }
.pv-ammo-card:hover { border-color: #1e3a8a; }
.pv-ammo-card.ace { border-left: 3px solid #d97706; }
.pv-ammo-code { font-weight: 700; color: #1e3a8a; font-size: 13px; margin-bottom: 4px; }
.pv-ammo-content { font-size: 12px; color: #4b5563; line-height: 1.5; }
.pv-ammo-meta { font-size: 11px; color: #9ca3af; margin-top: 5px; }
.pv-ammo-empty { font-size: 12px; color: #9ca3af; margin: 0; }
.pv-tele-launch {
  position: fixed; right: 24px; bottom: 24px; z-index: 30; padding: 12px 20px;
  border: none; border-radius: 999px; background: #1e3a8a; color: #fff;
  font-weight: 700; box-shadow: 0 6px 20px rgba(30,58,138,.3); cursor: pointer; font-size: 13px;
}
.pv-tele-card {
  position: fixed; left: 50%; bottom: 30px; transform: translateX(-50%); z-index: 40;
  width: min(720px, 92vw); background: #fdf9ec; border: 2px solid #e7d9a8; border-radius: 14px;
  padding: 16px 20px; box-shadow: 0 10px 40px rgba(0,0,0,.18);
}
.pv-tele-card.phase-amber { border-color: #d97706; background: #fff8e7; }
.pv-tele-card.phase-over { border-color: #dc2626; background: #fef2f2; animation: pulse 1s infinite; }
@keyframes pulse { 50% { box-shadow: 0 10px 40px rgba(220,38,38,.5); } }
.pv-tele-head { display: flex; align-items: center; gap: 12px; font-weight: 700; color: #78350f; margin-bottom: 10px; }
.pv-blur-toggle { font-size: 12px; font-weight: 400; margin-left: auto; cursor: pointer; }
.pv-tele-head button { border: none; background: transparent; color: #9ca3af; cursor: pointer; }
.pv-tele-outline { display: flex; flex-wrap: wrap; gap: 8px 14px; font-size: 15px; color: #3f3f46; line-height: 1.6; }
.pv-tele-outline span { background: #fff; padding: 4px 10px; border-radius: 6px; }
.pv-tele-bar { position: relative; height: 8px; background: #e7d9a8; border-radius: 999px; margin-top: 14px; overflow: visible; }
.pv-tele-fill { height: 100%; background: #1e3a8a; border-radius: 999px; transition: width .5s; }
.phase-amber .pv-tele-fill { background: #d97706; }
.phase-over .pv-tele-fill { background: #dc2626; }
.pv-tele-mark { position: absolute; right: 16.7%; top: -4px; font-size: 10px; color: #92400e; }

@media (max-width: 960px) {
  .pv-stage { grid-template-columns: 1fr; }
}
</style>
