<script setup lang="ts">
import { ref, computed, onUnmounted } from 'vue'
import {
  interviewBoostApi as api,
  type BoostQuestion,
  type CoachingStep,
  type CorpusItem,
  type ArgumentItem,
} from '@/api/interviewBoost'
import { track } from '@/api/activityTracker'

const props = defineProps<{
  question?: BoostQuestion
  typeLabel?: string
  tags?: string[]
  resumeRecordId?: string
}>()
const emit = defineEmits<{
  finished: []
  back: []
  replay: [questionId: string]
  nextSameType: [theoryId: string, excludeId: string]
}>()

// 续练时题目信息从 resume 接口取回，不必由外部传 question
const q = ref<{
  id: string
  title: string
  theory_id: string
  source: string
  tags_list: string[]
} | null>(null)
const typeLbl = ref(props.typeLabel || '')

const loading = ref(true)
const msg = ref('')
const recordId = ref('')
const steps = ref<CoachingStep[]>([])
const cur = ref(0) // 当前步骤索引
const answers = ref<string[]>([])
const stepSec = ref(0) // 当前步用时
const showHint = ref<boolean[]>([])
const showExample = ref(false)
const showModelAnswer = ref(false) // 示范答案默认隐藏，用户主动点击才展开
const examples = ref<CorpusItem[]>([])
const argBank = ref<ArgumentItem[]>([])
const finished = ref(false)
const reviewOpen = ref<Set<number>>(new Set()) // 复盘页每步示范答案：进入即全展开，用户可手动收起
const diagnosisText = ref('') // WorkBuddy 离线生成的内容诊断，网页只读
const fullAnswer = ref('') // 三步示范答案合并稿
const showFullAnswer = ref(true) // 复盘页：完整参考答案默认展开
let ticker: number | null = null

function toggleReview(stepNo: number) {
  const next = new Set(reviewOpen.value)
  if (next.has(stepNo)) next.delete(stepNo)
  else next.add(stepNo)
  reviewOpen.value = next
}

const step = computed(() => steps.value[cur.value] ?? null)
const sourceLabel = computed(() => {
  const m: Record<string, string> = { gd_real: '广东真题', other_real: '外省真题', mock: '模拟题' }
  return m[q.value?.source || ''] || '真题'
})

function startTimer() {
  if (ticker) return
  ticker = window.setInterval(() => { stepSec.value += 1 }, 1000)
}
function stopTimer() {
  if (ticker) { clearInterval(ticker); ticker = null }
}

async function start() {
  loading.value = true
  msg.value = ''
  try {
    if (props.resumeRecordId) {
      // 续练：取回已有步骤和答案，从断点继续
      const res = await api.coachingResume(props.resumeRecordId)
      track('coaching_resume', { record_id: props.resumeRecordId })
      recordId.value = res.record_id
      q.value = res.question
      steps.value = res.steps
      answers.value = res.steps.map((s) => s.my_answer || '')
      showHint.value = res.steps.map(() => false)
      cur.value = Math.min(Math.max(res.resume_at, 0), Math.max(res.steps.length - 1, 0))
      stepSec.value = 0
    } else {
      // 新练：题目由外部传入
      const question = props.question
      if (!question) throw new Error('缺少题目信息')
      const res = await api.coachingStart(question.id)
      track('coaching_start', {
        question_id: question.id,
        theory_id: question.theory_id,
        source: question.source,
      })
      recordId.value = res.record_id
      q.value = {
        id: res.question.id,
        title: res.question.title,
        theory_id: res.question.theory_id,
        source: res.question.source,
        tags_list: question.tags_list || props.tags || [],
      }
      steps.value = res.steps
      answers.value = res.steps.map(() => '')
      showHint.value = res.steps.map(() => false)
      cur.value = 0
      stepSec.value = 0
    }
    await loadExamples()
    startTimer()
  } catch (e) {
    msg.value = e instanceof Error ? e.message : String(e)
  } finally {
    loading.value = false
  }
}

// 论证库按当前步骤语义挂接：是什么→金句；为什么→意义/原因/问题；怎么做→对策/论证方法。
// 做事/应急三步没有明确的分析环节，统一给论证方法+对策（把论点说厚、对策展开）。
const STEP_ARG_CATEGORIES: Record<string, string[]> = {
  what: ['金句'],
  why: ['意义', '原因', '问题'],
  how: ['对策', '论证方法'],
  before: ['对策', '论证方法'], during: ['对策', '论证方法'], after: ['对策', '论证方法'],
  steady: ['金句', '论证方法'], handle: ['对策', '论证方法'],
}
const stepArgs = computed(() => {
  const cats = STEP_ARG_CATEGORIES[step.value?.step_key || ''] || []
  return argBank.value.filter((a) => cats.includes(a.category)).slice(0, 6)
})

async function loadExamples() {
  try {
    const [res, args] = await Promise.all([
      api.recommend(q.value?.tags_list || props.tags || [], {
        question_id: q.value?.id || '',
        step_no: step.value?.step_no || 0,
      }),
      argBank.value.length ? Promise.resolve({ items: argBank.value }) : api.argumentBank(),
    ])
    examples.value = [...(res.aces || []), ...(res.expand || [])].slice(0, 8)
    argBank.value = args.items || []
  } catch {
    examples.value = []
  }
}

async function attachArgument(a: ArgumentItem) {
  const text = answers.value[cur.value] || ''
  const tag = `【论证·${a.title}】`
  if (!text.includes(tag)) {
    answers.value[cur.value] = text ? `${text}\n${tag} ${a.content}` : `${tag} ${a.content}`
  }
  showExample.value = false
  a.usage_count += 1
  track('argument_attached', { arg_id: a.id, category: a.category, question_id: q.value?.id, step_no: step.value?.step_no })
  try { await api.useArgument(a.id) } catch { /* 计数失败不影响引用 */ }
}

function toggleHint() {
  if (!step.value) return
  const next = !showHint.value[cur.value]
  showHint.value[cur.value] = next
  if (next) track('peek_hint', { step_no: step.value.step_no, question_id: q.value?.id })
}
function toggleExample() {
  const next = !showExample.value
  showExample.value = next
  if (next && step.value) track('peek_example', { step_no: step.value.step_no, question_id: q.value?.id })
}
function toggleModelAnswer() {
  const next = !showModelAnswer.value
  showModelAnswer.value = next
  if (next && step.value) {
    // 本步是否已提交（提交后进入下一步会重置 showModelAnswer=false，故这里 true 基本都是答前看）
    track('peek_model_answer', { step_no: step.value.step_no, question_id: q.value?.id, answer_len: (answers.value[cur.value] || '').trim().length })
  }
}

// 完成后拉取只读复盘数据。诊断由 WorkBuddy 离线生成后写入，网页不调 AI。
async function loadReview() {
  if (!recordId.value) return
  try {
    const res = await api.coachingRecord(recordId.value)
    diagnosisText.value = String(res.record.diagnosis_text || res.record.ai_report || '')
    fullAnswer.value = String(res.record.full_answer || '')
    // 复盘场景：进入即展开每步示范答案，仍可手动收起
    reviewOpen.value = new Set((res.record.steps || []).map((s) => s.step_no))
    showFullAnswer.value = true
  } catch {
    diagnosisText.value = ''
    fullAnswer.value = ''
  }
}

function attachExample(item: CorpusItem) {
  const text = answers.value[cur.value]
  const tag = `【${item.short_code}】`
  if (text.includes(tag)) return
  answers.value[cur.value] = text ? `${text}\n${tag} ${item.content}` : `${tag} ${item.content}`
  showExample.value = false
  track('example_attached', { short_code: item.short_code, question_id: q.value?.id, step_no: step.value?.step_no })
}

async function submitStep() {
  if (!step.value) return
  stopTimer()
  loading.value = true
  msg.value = ''
  try {
    const curStep = step.value
    const used = examples.value
      .filter((e) => (answers.value[cur.value] || '').includes(e.short_code))
      .map((e) => e.id)
    const answerText = answers.value[cur.value].trim()
    await api.coachingStep(recordId.value, {
      step_no: curStep.step_no,
      my_answer: answerText,
      time_spent_sec: stepSec.value,
      example_ids: used,
    })
    track('coaching_step_submit', {
      question_id: q.value?.id,
      step_no: curStep.step_no,
      answer_len: answerText.length,
      time_spent_sec: stepSec.value,
      examples_used: used.length,
    })
    if (cur.value + 1 < steps.value.length) {
      cur.value += 1
      stepSec.value = 0
      showExample.value = false
      showModelAnswer.value = false
      await loadExamples()
      startTimer()
    } else {
      await api.coachingFinish(recordId.value)
      track('coaching_finish', { question_id: q.value?.id, record_id: recordId.value, steps: steps.value.length })
      await loadReview()
      finished.value = true
      stopTimer()
    }
  } catch (e) {
    msg.value = e instanceof Error ? e.message : String(e)
    startTimer()
  } finally {
    loading.value = false
  }
}

function fmt(sec: number) {
  const m = Math.floor(sec / 60)
  const s = sec % 60
  return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`
}

onUnmounted(() => stopTimer())
start()
</script>

<template>
  <div class="cv">
    <div class="cv-head">
      <button class="cv-back" @click="emit('back')">← 返回题库</button>
      <span class="cv-badge">{{ sourceLabel }}</span>
      <span class="cv-badge cv-badge-type">{{ typeLbl || q?.theory_id }}</span>
      <span class="cv-head-title">引导训练 · 手把手带你答</span>
    </div>

    <div v-if="msg" class="cv-msg">{{ msg }}</div>

    <div v-if="loading && !steps.length" class="cv-loading">正在准备引导步骤…</div>

    <template v-else-if="!finished && step">
      <div class="cv-layout">
        <section class="cv-main">
          <div class="cv-progress">
            <span
              v-for="s in steps"
              :key="s.step_no"
              class="cv-progress-step"
              :class="{ active: s.step_no === step.step_no, done: s.step_no < step.step_no }"
            >{{ s.step_no }}. {{ s.step_title.replace('第', '').replace('步 · ', '') }}</span>
          </div>

          <div class="cv-question">{{ q?.title }}</div>

          <div class="cv-step-card">
            <div class="cv-step-head">
              <span class="cv-step-title">{{ step.step_title }}</span>
              <span class="cv-timer">⏱ {{ fmt(stepSec) }}</span>
            </div>
            <p class="cv-guide">{{ step.guide_question }}</p>

            <div class="cv-actions">
              <button class="cv-hint-btn" @click="toggleHint">
                {{ showHint[cur] ? '收起提示' : '💡 给点提示' }}
              </button>
              <button class="cv-example-btn" @click="toggleExample">
                {{ showExample ? '收起例子' : '📚 看例子（这题可用弹药）' }}
              </button>
              <button class="cv-model-btn" @click="toggleModelAnswer">
                {{ showModelAnswer ? '收起示范答案' : '📖 对照示范答案（先自己想）' }}
              </button>
            </div>

            <div v-if="showHint[cur]" class="cv-hint-box">
              <span class="cv-hint-label">提示</span>{{ step.hint }}
            </div>

            <div v-if="showModelAnswer && step.model_answer" class="cv-model-box">
              <div class="cv-model-label">示范答案 · 对照看看差在哪（这是参考，不是唯一答案）</div>
              <p>{{ step.model_answer }}</p>
            </div>

            <div v-if="showExample" class="cv-example-box">
              <div v-if="!examples.length && !stepArgs.length" class="cv-example-empty">这题暂时没匹配弹药，先按引导写，写完可自己补。</div>
              <div
                v-for="e in examples"
                :key="e.id"
                class="cv-example-item"
                @click="attachExample(e)"
              >
                <span class="cv-example-code">{{ e.short_code }}</span>
                <span class="cv-example-text">{{ e.content }}</span>
                <span class="cv-example-add">点此引用 +</span>
              </div>
              <template v-if="stepArgs.length">
                <div class="cv-arg-label">🧠 论证弹药 · 本步可用（引用会把句式写进你的回答）</div>
                <div
                  v-for="a in stepArgs"
                  :key="a.id"
                  class="cv-example-item cv-arg-item"
                  @click="attachArgument(a)"
                >
                  <span class="cv-arg-cat">{{ a.category }}</span>
                  <span class="cv-example-text"><b>{{ a.title }}</b> — {{ a.content }}</span>
                  <span class="cv-example-add">引用 +</span>
                </div>
              </template>
            </div>

            <textarea
              v-model="answers[cur]"
              class="cv-answer"
              rows="6"
              placeholder="按引导写下你自己的回答……想不出来就点上面的「给点提示」或「看例子」。"
            ></textarea>

            <div class="cv-step-foot">
              <span class="cv-step-count">第 {{ step.step_no }} / {{ steps.length }} 步</span>
              <button class="cv-next" :disabled="loading" @click="submitStep">
                {{ loading ? '保存中…' : step.step_no === steps.length ? '完成训练' : '下一步 →' }}
              </button>
            </div>
          </div>
        </section>

        <aside class="cv-side">
          <h4>这一步在练什么</h4>
          <p>{{ step.guide_question }}</p>
          <div class="cv-side-note">
            按你之前定的规矩：系统一步步问，你照着答；每步都能「看例子」引用论证库弹药；答完自动留痕，去「今日训练」回看。全程不调 AI。
          </div>
        </aside>
      </div>
    </template>

    <div v-else-if="finished" class="cv-review">
      <div class="cv-review-head">
        <div class="cv-done-icon">✓</div>
        <div>
          <h3>这道题做完了</h3>
          <p>{{ q?.title }} · 共 {{ steps.length }} 步</p>
        </div>
      </div>

      <div class="cv-review-notice">
        最后一步「怎么做」就是答<strong>对策</strong>——政府、企业、个人各该怎么办，不是再讲一遍道理。对照下面的示范答案就清楚了。
      </div>

      <div v-if="diagnosisText" class="cv-diagnosis">
        <div class="cv-diagnosis-title">🎯 我的答题诊断 <span>WorkBuddy 离线生成 · 仅对照本次作答</span></div>
        <p>{{ diagnosisText }}</p>
      </div>
      <div v-else class="cv-diagnosis pending">
        本次作答已留痕。内容诊断由 WorkBuddy 离线生成，生成后刷新页面即可在这里看到。
      </div>

      <div v-for="s in steps" :key="s.step_no" class="cv-review-step">
        <div class="cv-review-step-head">
          <span class="cv-review-step-no">第 {{ s.step_no }} 步 · {{ s.step_title.replace('第','').replace('步 · ','') }}</span>
          <button class="cv-review-toggle" :aria-expanded="reviewOpen.has(s.step_no)" @click="toggleReview(s.step_no)">
            {{ reviewOpen.has(s.step_no) ? '收起示范' : '📖 对照示范答案' }}
          </button>
        </div>
        <p v-if="(answers[s.step_no - 1] || '').trim()" class="cv-review-mine">{{ answers[s.step_no - 1] }}</p>
        <p v-else class="cv-review-empty">（这一步空着没写）</p>
        <div v-if="reviewOpen.has(s.step_no) && s.model_answer" class="cv-review-model">{{ s.model_answer }}</div>
        <div v-else-if="reviewOpen.has(s.step_no)" class="cv-review-empty">这道题暂无示范答案。</div>
      </div>

      <div v-if="fullAnswer" class="cv-full-answer">
        <button class="cv-full-toggle" :aria-expanded="showFullAnswer" @click="showFullAnswer = !showFullAnswer">
          {{ showFullAnswer ? '收起完整参考答案' : '📄 看完整参考答案（三步合并，先自己答完再看）' }}
        </button>
        <p v-if="showFullAnswer" class="cv-full-text">{{ fullAnswer }}</p>
      </div>

      <div class="cv-review-next">
        <button class="cv-next-btn primary" @click="emit('replay', q?.id || '')">重做这道题<div>对照后再答一遍</div></button>
        <button class="cv-next-btn" @click="emit('nextSameType', q?.theory_id || '', q?.id || '')">练同类型下一题<div>再来一道同题型</div></button>
        <button class="cv-next-btn" @click="emit('finished')">回今日训练<div>看全部记录</div></button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.cv { font-size: 14px; }
.cv-head { display: flex; align-items: center; gap: 10px; margin-bottom: 16px; flex-wrap: wrap; }
.cv-back { border: 1px solid #d8dde6; background: #fff; padding: 7px 12px; border-radius: 8px; cursor: pointer; font-size: 13px; color: #374151; }
.cv-badge { font-size: 11px; padding: 3px 9px; border-radius: 999px; background: #eef2ff; color: #1e3a8a; font-weight: 600; }
.cv-badge-type { background: #fffbeb; color: #b45309; }
.cv-head-title { font-size: 15px; font-weight: 700; color: #1f2937; margin-left: auto; }
.cv-msg { background: #fffbeb; color: #92400e; padding: 8px 14px; border-radius: 8px; margin-bottom: 14px; font-size: 13px; border: 1px solid #fde68a; }
.cv-loading { text-align: center; padding: 60px; color: #9ca3af; }
.cv-layout { display: grid; grid-template-columns: minmax(0, 1fr) 260px; gap: 18px; align-items: start; }
.cv-main { background: #fff; border: 1px solid #eceff4; border-radius: 12px; padding: 22px 24px; }
.cv-progress { display: flex; gap: 8px; flex-wrap: wrap; margin-bottom: 18px; }
.cv-progress-step { font-size: 12px; padding: 5px 12px; border-radius: 999px; background: #f1f3f7; color: #9ca3af; }
.cv-progress-step.active { background: #1e3a8a; color: #fff; font-weight: 600; }
.cv-progress-step.done { background: #e0f2fe; color: #0369a1; }
.cv-question { font-size: 15px; line-height: 1.7; color: #1f2937; background: #f7f9fc; border-radius: 8px; padding: 14px 16px; margin-bottom: 20px; }
.cv-step-card { border: 1px solid #e5e9f0; border-radius: 10px; padding: 18px; }
.cv-step-head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px; }
.cv-step-title { font-size: 15px; font-weight: 700; color: #1e3a8a; }
.cv-timer { font-variant-numeric: tabular-nums; color: #6b7280; font-size: 13px; }
.cv-guide { font-size: 14px; color: #374151; line-height: 1.6; margin: 0 0 14px; }
.cv-actions { display: flex; gap: 10px; margin-bottom: 12px; }
.cv-hint-btn, .cv-example-btn, .cv-model-btn { padding: 7px 12px; border-radius: 8px; font-size: 13px; cursor: pointer; font-weight: 600; }
.cv-hint-btn { border: 1px solid #fcd34d; background: #fffbeb; color: #92400e; }
.cv-example-btn { border: 1px solid #c7d2fe; background: #eef2ff; color: #1e3a8a; }
.cv-model-btn { border: 1px solid #99f6e4; background: #f0fdfa; color: #0f766e; }
.cv-model-box { background: #f0fdfa; border-left: 3px solid #14b8a6; padding: 12px 14px; border-radius: 0 8px 8px 0; margin-bottom: 12px; }
.cv-model-label { font-size: 12px; font-weight: 700; color: #0f766e; margin-bottom: 6px; }
.cv-model-box p { margin: 0; font-size: 13px; color: #134e4a; line-height: 1.75; }
.cv-hint-box { background: #fffbeb; border-left: 3px solid #f59e0b; padding: 12px 14px; border-radius: 0 8px 8px 0; font-size: 13px; color: #78350f; line-height: 1.6; margin-bottom: 12px; }
.cv-hint-label { font-weight: 700; margin-right: 8px; }
.cv-example-box { background: #f7f9fc; border: 1px solid #e5e9f0; border-radius: 8px; padding: 8px; margin-bottom: 12px; max-height: 280px; overflow-y: auto; }
.cv-example-empty { font-size: 12px; color: #9ca3af; padding: 10px; text-align: center; }
.cv-example-item { display: flex; gap: 8px; align-items: flex-start; padding: 8px; border-radius: 6px; cursor: pointer; }
.cv-example-item:hover { background: #eef2ff; }
.cv-example-code { flex: 0 0 auto; font-size: 11px; color: #1e3a8a; background: #eef2ff; padding: 2px 6px; border-radius: 4px; font-weight: 600; }
.cv-example-text { flex: 1; font-size: 12px; color: #4b5563; line-height: 1.5; }
.cv-example-add { flex: 0 0 auto; font-size: 11px; color: #b45309; }
.cv-arg-label { font-size: 11px; font-weight: 700; color: #15803d; background: #f0fdf4; border-left: 3px solid #16a34a; border-radius: 4px; padding: 6px 9px; margin: 8px 0 4px; }
.cv-arg-item { background: #f7fcf8; }
.cv-arg-cat { flex: 0 0 auto; font-size: 10px; color: #15803d; background: #dcfce7; padding: 2px 6px; border-radius: 999px; font-weight: 600; }
.cv-answer { width: 100%; box-sizing: border-box; padding: 12px; border: 1px solid #d8dde6; border-radius: 8px; font-size: 14px; font-family: inherit; color: #1f2937; line-height: 1.6; resize: vertical; }
.cv-answer:focus { outline: none; border-color: #1e3a8a; box-shadow: 0 0 0 2px rgba(30,58,138,.1); }
.cv-step-foot { display: flex; justify-content: space-between; align-items: center; margin-top: 14px; }
.cv-step-count { font-size: 12px; color: #9ca3af; }
.cv-next { padding: 9px 22px; border: none; border-radius: 8px; background: #1e3a8a; color: #fff; font-weight: 700; cursor: pointer; font-size: 14px; }
.cv-next:disabled { opacity: .6; cursor: default; }
.cv-side { background: #fff; border: 1px solid #eceff4; border-radius: 12px; padding: 18px; }
.cv-side h4 { margin: 0 0 10px; font-size: 13px; color: #1e3a8a; }
.cv-side p { font-size: 13px; color: #4b5563; line-height: 1.6; margin: 0 0 14px; }
.cv-side-note { font-size: 12px; color: #9ca3af; line-height: 1.6; border-top: 1px dashed #e5e9f0; padding-top: 12px; }
.cv-review { background: #fff; border: 1px solid #eceff4; border-radius: 12px; padding: 24px; }
.cv-review-head { display: flex; align-items: center; gap: 14px; margin-bottom: 16px; }
.cv-review-head .cv-done-icon { margin: 0; flex: 0 0 auto; width: 48px; height: 48px; font-size: 26px; }
.cv-review-head h3 { margin: 0 0 4px; font-size: 17px; color: #1f2937; }
.cv-review-head p { margin: 0; font-size: 12px; color: #6b7280; line-height: 1.5; }
.cv-review-notice { background: #eff6ff; color: #1e40af; border-radius: 8px; padding: 10px 14px; font-size: 13px; line-height: 1.6; margin-bottom: 16px; }
.cv-review-step { border: 1px solid #e5e9f0; border-radius: 10px; padding: 12px 14px; margin-bottom: 10px; }
.cv-review-step-head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px; }
.cv-review-step-no { font-size: 13px; font-weight: 700; color: #1e3a8a; }
.cv-review-toggle { padding: 5px 10px; border: 1px solid #c7d2fe; background: #eef2ff; color: #1e3a8a; border-radius: 6px; font-size: 12px; cursor: pointer; font-weight: 600; }
.cv-review-mine { margin: 0; font-size: 13px; color: #374151; line-height: 1.6; padding-left: 10px; border-left: 2px solid #cbd5e1; white-space: pre-wrap; }
.cv-review-empty { margin: 0; font-size: 12px; color: #9ca3af; }
.cv-review-model { margin-top: 10px; background: #f0fdfa; border: 1px solid #ccfbf1; border-radius: 8px; padding: 10px 12px; font-size: 13px; color: #134e4a; line-height: 1.75; }
.cv-review-next { display: grid; grid-template-columns: repeat(3, 1fr); gap: 10px; margin-top: 18px; }
.cv-next-btn { padding: 11px 8px; border: 1px solid #d1d5db; background: #fff; border-radius: 8px; cursor: pointer; font-size: 13px; color: #374151; font-weight: 600; text-align: center; }
.cv-next-btn div { font-size: 11px; color: #9ca3af; font-weight: 400; margin-top: 3px; }
.cv-next-btn.primary { background: #1e3a8a; color: #fff; border-color: #1e3a8a; }
.cv-next-btn.primary div { color: #bfdbfe; }
.cv-diagnosis { background: #fff7ed; border: 1px solid #fed7aa; border-radius: 10px; padding: 14px 16px; margin-bottom: 16px; }
.cv-diagnosis.pending { background: #f9fafb; border: 1px dashed #d1d5db; color: #9ca3af; font-size: 12px; padding: 10px 14px; }
.cv-diagnosis-title { font-size: 13px; font-weight: 700; color: #9a3412; margin-bottom: 8px; }
.cv-diagnosis-title span { font-size: 11px; font-weight: 400; color: #b45309; margin-left: 6px; }
.cv-diagnosis p { margin: 0; font-size: 13px; line-height: 1.85; color: #7c2d12; white-space: pre-wrap; }
.cv-full-answer { border: 1px solid #e5e9f0; border-radius: 10px; padding: 12px 14px; margin-bottom: 12px; }
.cv-full-toggle { padding: 6px 12px; border: 1px solid #c7d2fe; background: #eef2ff; color: #1e3a8a; border-radius: 6px; font-size: 12px; font-weight: 700; cursor: pointer; }
.cv-full-text { margin: 10px 0 0; font-size: 13px; line-height: 1.9; color: #374151; background: #f7f9fc; border-radius: 8px; padding: 12px 14px; white-space: pre-wrap; }

@media (max-width: 960px) {
  .cv-layout { grid-template-columns: 1fr; }
}
</style>
