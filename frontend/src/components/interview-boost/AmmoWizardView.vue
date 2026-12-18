<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted } from 'vue'
import {
  interviewBoostApi as api,
  type BoostQuestion,
  type CoachingStep,
  type AmmoBullet,
  type AmmoTreeResult,
  type ReferenceAnswer,
} from '@/api/interviewBoost'
import { track } from '@/api/activityTracker'

const props = defineProps<{
  question?: BoostQuestion
  typeLabel?: string
  tags?: string[]
  sceneTags?: string[]
  resumeRecordId?: string
}>()
const emit = defineEmits<{
  finished: []
  back: []
}>()

// ===== 题目与记录（复用 coaching 链路，今日训练兼容） =====
const q = ref<{ id: string; title: string; theory_id: string; sceneTags: string[]; referenceAnswers: ReferenceAnswer[]; material?: string } | null>(null)
const recordId = ref('')
const steps = ref<CoachingStep[]>([])
const loading = ref(true)
const msg = ref('')

// ===== 弹药库数据 =====
const ammo = ref<AmmoTreeResult | null>(null)
const bulletMap = computed(() => {
  const m: Record<string, AmmoBullet> = {}
  for (const b of ammo.value?.bullets || []) m[b.bullet_id] = b
  return m
})

// ===== 三步向导状态 =====
const cur = ref(0)
// 每步：草稿（先想）、是否掀开候选、已选子弹id、每颗的具体动作输入
const drafts = ref<string[]>(['', '', ''])
const revealed = ref<boolean[]>([false, false, false])
const selected = ref<string[][]>([[], [], []])
const actions = ref<Record<string, string>>({}) // bullet_id -> 用户填的具体动作
const stepSec = ref(0)
let timer: number | null = null

const finished = ref(false)
const showReferenceAnswers = ref(false) // 网搜真题解析，2 份，显式点击才展开
const outlineCopied = ref(false)

interface Candidate {
  bullet: AmmoBullet
  stepTier: string
  stepLabel: string
  globalLabel: string
}

const TIER_RANK: Record<string, number> = {
  global_high: 0, category_high: 1, medium: 2, detail_only: 3,
}

// 按题目场景标签确定主题型；调研题即使挂在“计划组织”下，也走调研三步。
function mainScene(): string {
  const tags = q.value?.sceneTags || []
  if (tags.includes('调研')) return '调查研究'
  if (tags.includes('应急')) return '应急应变'
  if (tags.includes('宣传')) return '宣传动员'
  if (tags.includes('组织')) return '组织管理'
  if (tags.includes('综合')) return '综合分析'
  return q.value?.theory_id === 'th_emergency' ? '应急应变'
    : q.value?.theory_id === 'th_planning' ? '组织管理'
    : '综合分析'
}

// v9.1：场景 × 步骤 → 取弹规则（category 白名单 + subnode 关键词）。
// 子弹库已重构成「一颗弹多种做法」，故按 category / 阶段匹配，而非旧碎节点名。
type StepRule = { cats: string[]; kw?: string[] }
const SCENE_STEPS: Record<string, StepRule[]> = {
  '综合分析': [
    { cats: ['定性'] },
    { cats: ['影响', '成因'] },
    { cats: ['药方', '骨架'] },
  ],
  '组织管理': [
    { cats: ['组织管理'], kw: ['事前·'] },
    { cats: ['组织管理'], kw: ['事中·'] },
    { cats: ['组织管理'], kw: ['事后·'] },
  ],
  '应急应变': [
    { cats: ['应急应变'], kw: ['事前·', '控险止损'] },
    { cats: ['应急应变'], kw: ['事中·'] },
    { cats: ['应急应变'], kw: ['事后·'] },
  ],
  '调查研究': [
    { cats: ['组织管理'], kw: ['事前·调研', '事前·摸底对接'] },
    { cats: ['组织管理'], kw: ['事中·', '事前·调研'] },
    { cats: ['组织管理'], kw: ['事后·', '事前·调研'] },
  ],
  '宣传动员': [
    { cats: ['组织管理'], kw: ['事前·宣传动员'] },
    { cats: ['组织管理'], kw: ['事前·宣传动员', '事前·方案筹备'] },
    { cats: ['组织管理'], kw: ['事后·', '事中·'] },
  ],
}

// 三步的显示标题：按场景给更贴切的名字（仅前端显示，不改后端记录）
const SCENE_STEP_LABELS: Record<string, string[]> = {
  '综合分析': ['是什么 · 定性破题', '为什么 · 意义成因', '怎么做 · 对策收尾'],
  '组织管理': ['事前 · 筹备定盘', '事中 · 执行落地', '事后 · 长效固化'],
  '应急应变': ['先稳场面 · 控险安抚', '分类处置 · 查因破局', '善后长效 · 防复发'],
  '调查研究': ['定题抽样 · 定对象', '进场拿数 · 挖实情', '转化落地 · 出对策'],
  '宣传动员': ['找准人群 · 定对象', '选对渠道 · 讲清门槛', '验真效果 · 保热度'],
}
function stepTitleFor(i: number) {
  const labels = SCENE_STEP_LABELS[mainScene()] || SCENE_STEP_LABELS['综合分析']
  return `第${i + 1}步 · ${labels[i] || labels[0]}`
}

// 候选不足时的补位：第1步补通用开头，第3步补结尾，再用同场景子弹按频次补齐。
function supportPool(scene: string, stepIdx: number, all: AmmoBullet[], primaryIds: Set<string>): AmmoBullet[] {
  const rest = all.filter(b => !primaryIds.has(b.bullet_id))
  const general = rest.filter(b =>
    (stepIdx === 0 && b.category === '开头') || (stepIdx === 2 && b.category === '结尾'))
  const sceneCat = scene === '综合分析' ? '定性' : (scene === '应急应变' ? '应急应变' : '组织管理')
  const sameScene = rest.filter(b => b.category === sceneCat)
  return [...general, ...sameScene]
}

function bulletScore(b: AmmoBullet) {
  const s = b.freq_stats || {}
  return (s.score || 0) * 10 + (s.question_count || 0) + (s.year_count || 0)
}

// 候选按“当前步骤”重新排序与分档：先按 v9.1 规则取本步弹药，不足则补位。
function candidateForStep(stepIdx: number): Candidate[] {
  const all = ammo.value?.bullets || []
  if (!q.value || !all.length) return []
  const scene = mainScene()
  const rules = SCENE_STEPS[scene] || SCENE_STEPS['综合分析']
  const rule = rules[Math.min(stepIdx, rules.length - 1)]
  const matched = all.filter(b =>
    rule.cats.includes(b.category) && (!rule.kw || rule.kw.some(k => b.subnode.includes(k))))
  const matchedIds = new Set(matched.map(b => b.bullet_id))
  // 每步至少给到 4 颗：本步主弹不够时，用通用开头/结尾 + 同场景弹药补位
  const support = supportPool(scene, stepIdx, all, matchedIds).filter(b => !matchedIds.has(b.bullet_id))
  let pool = matched
  if (pool.length < 4) pool = [...pool, ...support].slice(0, 4)
  const list = [...pool].sort((a, b) => (
    bulletScore(b) - bulletScore(a) ||
    (TIER_RANK[a.freq_tier] ?? 9) - (TIER_RANK[b.freq_tier] ?? 9) ||
    a.sort_order - b.sort_order
  ))
  const n = list.length
  const highEnd = Math.max(1, Math.ceil(n * 0.3))
  const commonEnd = Math.max(highEnd + 1, Math.ceil(n * 0.7))
  return list.map((bullet, i) => ({
    bullet,
    stepTier: i < highEnd ? 'step-high' : i < commonEnd ? 'step-common' : 'step-extra',
    stepLabel: i < highEnd ? '本步高频' : i < commonEnd ? '本步常用' : '补充可选',
    globalLabel: bullet.tier_label || '常规',
  }))
}

const step = computed(() => steps.value[cur.value])
const doneAll = computed(() => cur.value >= steps.value.length)

function toggleSelect(bid: string) {
  const arr = selected.value[cur.value]
  const i = arr.indexOf(bid)
  if (i >= 0) {
    arr.splice(i, 1)
    delete actions.value[bid]
  } else {
    arr.push(bid)
  }
}
// 点库里的现成做法：追加到该子弹的动作里，再点一次则移除（避免重复）
function pickAction(bid: string, st: string) {
  const cur_text = actions.value[bid] || ''
  const lines = cur_text.split('\n').filter(Boolean)
  const i = lines.indexOf(st)
  if (i >= 0) lines.splice(i, 1)
  else lines.push(st)
  actions.value[bid] = lines.join('\n')
}
async function submitStep() {
  if (!recordId.value || !step.value) return
  const b = bulletMap.value
  // 把选中的子弹+具体动作拼进我的作答
  const chosen = selected.value[cur.value].map(id => {
    const act = (actions.value[id] || '').trim()
    return `· ${b[id]?.title || id}${act ? '：' + act : ''}`
  }).join('\n')
  const draft = drafts.value[cur.value].trim()
  const myAnswer = [draft, chosen].filter(Boolean).join('\n\n')
  if (!myAnswer) { msg.value = '先写下你的想法，或掀开候选挑几颗弹药。'; return }
  loading.value = true
  msg.value = ''
  try {
    await api.coachingStep(recordId.value, {
      step_no: step.value.step_no,
      my_answer: myAnswer,
      time_spent_sec: stepSec.value,
    })
    track('ammo_wizard_step', { step_no: step.value.step_no, question_id: q.value?.id, picked: selected.value[cur.value].length })
    stepSec.value = 0
    cur.value += 1
    if (doneAll.value) await finishRun()
  } catch (e: any) {
    msg.value = e?.message || '提交失败，请重试'
  } finally {
    loading.value = false
  }
}

async function finishRun() {
  await api.coachingFinish(recordId.value)
  track('ammo_wizard_finish', { question_id: q.value?.id })
  finished.value = true
}

const outlineText = computed(() => {
  const lines: string[] = [`【题目】${q.value?.title || ''}`]
  steps.value.forEach((s, i) => {
    const picks = selected.value[i].map(id => {
      const act = (actions.value[id] || '').trim()
      return `  - ${bulletMap.value[id]?.title || id}${act ? '：' + act : ''}`
    })
    lines.push(`【${stepTitleFor(i)}】`)
    lines.push(...(picks.length ? picks : ['  - ' + (drafts.value[i] || '（未填）')]))
  })
  return lines.join('\n')
})

async function copyOutline() {
  try {
    await navigator.clipboard.writeText(outlineText.value)
    outlineCopied.value = true
    setTimeout(() => (outlineCopied.value = false), 1800)
  } catch {
    outlineCopied.value = false
  }
}

onMounted(async () => {
  timer = window.setInterval(() => { if (!finished.value) stepSec.value += 1 }, 1000)
  loading.value = true
  try {
    const [ammoRes] = await Promise.all([api.ammo()])
    ammo.value = ammoRes
    let start: CoachingStep[] = []
    if (props.resumeRecordId) {
      const res = await api.coachingResume(props.resumeRecordId)
      recordId.value = res.record_id
      q.value = { id: res.question.id, title: res.question.title, theory_id: res.question.theory_id, sceneTags: res.question.scene_tags_list || [], referenceAnswers: res.question.reference_answers || [], material: (res.question as any).material || '' }
      steps.value = res.steps
      cur.value = Math.min(res.resume_at ?? 0, res.steps.length)
      // 回填已作答
      res.steps.forEach((s, i) => { if (i < cur.value) drafts.value[i] = s.my_answer || '' })
    } else if (props.question) {
      q.value = { id: props.question.id, title: props.question.title, theory_id: props.question.theory_id, sceneTags: props.sceneTags || props.question.scene_tags_list || [], referenceAnswers: props.question.reference_answers || [], material: (props.question as any).material || '' }
      const res = await api.coachingStart(props.question.id)
      if (!q.value.material && (res.question as any).material) q.value.material = (res.question as any).material
      recordId.value = res.record_id
      steps.value = res.steps
    }
  } catch (e: any) {
    msg.value = e?.message || '加载失败'
  } finally {
    loading.value = false
  }
})
onUnmounted(() => { if (timer) window.clearInterval(timer) })
</script>

<template>
  <div class="aw-wrap">
    <div class="aw-head">
      <button class="aw-back" @click="emit('back')">← 返回题库</button>
      <div class="aw-head-title">
        <strong>弹药库向导</strong>
        <span>先自己想，再掀开弹药 · 三步搭出提纲</span>
      </div>
      <div class="aw-progress">
        <span v-for="(s, i) in steps" :key="s.step_no" :class="['aw-dot', { done: i < cur, active: i === cur }]">{{ i + 1 }}</span>
      </div>
    </div>

    <div v-if="loading" class="aw-loading">正在准备弹药…</div>
    <div v-else-if="msg && !q" class="aw-msg">{{ msg }}</div>

    <!-- 三步进行中 -->
    <template v-else-if="!finished && step">
      <div class="aw-stepbar">
        <span class="aw-step-no">{{ stepTitleFor(cur) }}</span>
        <span class="aw-timer">本步 {{ Math.floor(stepSec / 60) }}:{{ String(stepSec % 60).padStart(2, '0') }}</span>
      </div>
      <div class="aw-question">{{ q?.title }}</div>
      <details v-if="q?.material" class="aw-material">
        <summary>📄 背景材料（材料结构化题）· 点开阅读</summary>
        <div class="aw-material-body">{{ q.material }}</div>
      </details>
      <div class="aw-q-actions">
        <button class="aw-analysis-btn" @click="showReferenceAnswers = !showReferenceAnswers">
          {{ showReferenceAnswers ? '收起解析' : `查看解析（${q?.referenceAnswers.length || 0}份）` }}
        </button>
        <span class="aw-analysis-tip">先自己答完再对照解析</span>
      </div>
      <div v-if="showReferenceAnswers" class="aw-analysis">
        <article v-for="(ans, ai) in q?.referenceAnswers" :key="ai" class="aw-answer-card">
          <div class="aw-answer-head">
            <b>{{ ans.label || `解析${ai + 1}` }}</b>
            <span>{{ ans.source }}</span>
          </div>
          <p>{{ ans.text }}</p>
        </article>
        <div v-if="!q?.referenceAnswers.length" class="aw-answer-empty">这道题暂无网搜解析。</div>
      </div>

      <!-- 第1层：题干 + 提问 + 先留白草稿 -->
      <div class="aw-speak">
        <div class="aw-guide">{{ step.guide_question }}</div>
        <textarea v-model="drafts[cur]" class="aw-draft" rows="3"
          placeholder="先记下你的想法（留白思考，哪怕只写关键词）…"></textarea>
      </div>

      <!-- 掀开候选按钮 -->
      <button v-if="!revealed[cur]" class="aw-reveal" @click="revealed[cur] = true">
        🔍 我已想好 · 掀开候选弹药（按本步优先排序）
      </button>
      <div v-else class="aw-candidates">
        <div class="aw-cand-head">
          <span>候选弹药 · 可多选（按本步高频优先）</span>
          <button class="aw-hide" @click="revealed[cur] = false">收起</button>
        </div>
        <div class="aw-card-list">
          <div v-for="item in candidateForStep(cur)" :key="item.bullet.bullet_id"
            :class="['aw-card', { picked: selected[cur].includes(item.bullet.bullet_id) }]"
            :title="`全库标签：${item.globalLabel} · 命中真题 ${item.bullet.freq_stats?.question_count || 0} 道`"
            @click="toggleSelect(item.bullet.bullet_id)">
            <div class="aw-card-top">
              <span class="aw-card-title">{{ item.bullet.title }}</span>
              <span :class="['aw-tier', item.stepTier]">{{ item.stepLabel }}</span>
            </div>
            <div class="aw-card-sub">{{ item.bullet.subnode }} · 全库 {{ item.globalLabel }}</div>
            <!-- 第2层 hint：点卡片展开 -->
            <div v-if="selected[cur].includes(item.bullet.bullet_id)" class="aw-card-hint">{{ item.bullet.hint }}</div>
            <!-- 选中后：直接摊开库里现成的做法 steps，点一条即写入动作 -->
            <div v-if="selected[cur].includes(item.bullet.bullet_id) && (item.bullet as any).steps_list?.length" class="aw-card-steps" @click.stop>
              <div class="aw-card-steps-label">现成做法 · 点一条收进你的动作</div>
              <div
                v-for="(st, si) in (item.bullet as any).steps_list"
                :key="si"
                :class="['aw-card-step', { used: (actions[item.bullet.bullet_id] || '').includes(st) }]"
                @click="pickAction(item.bullet.bullet_id, st)"
              >{{ si + 1 }}. {{ st }}</div>
            </div>
            <!-- 第2步：具体动作输入框（保留，可补自己的动作） -->
            <div v-if="selected[cur].includes(item.bullet.bullet_id) && cur === 1" class="aw-card-action" @click.stop>
              <input v-model="actions[item.bullet.bullet_id]" placeholder="这道题具体怎么做？写下你的动作…" />
            </div>
            <!-- 第3层 case_details：二次点击展开 -->
            <details v-if="selected[cur].includes(item.bullet.bullet_id)" class="aw-card-cases" @click.stop>
              <summary>看看真题里怎么用的（{{ item.bullet.case_details_list.length }}）</summary>
              <div v-for="(c, ci) in item.bullet.case_details_list" :key="ci" class="aw-case">
                <b>[{{ c.topic }}]</b> {{ c.detail }}
              </div>
            </details>
          </div>
        </div>
      </div>

      <div v-if="msg" class="aw-msg">{{ msg }}</div>
      <div class="aw-actions">
        <button class="aw-next" :disabled="loading" @click="submitStep">
          {{ cur === steps.length - 1 ? '完成并生成提纲' : '下一步 →' }}
        </button>
      </div>
    </template>

    <!-- 完成：极简提纲 + 参考口语全文折叠 -->
    <div v-else-if="finished" class="aw-result">
      <div class="aw-result-head">
        <h3>答题提纲</h3>
        <p>先顺着提纲自己开口说一遍，再对照真题解析看看别人怎么答。</p>
      </div>
      <pre class="aw-outline">{{ outlineText }}</pre>
      <div class="aw-result-actions">
        <button class="aw-copy" @click="copyOutline">{{ outlineCopied ? '✓ 已复制' : '复制提纲' }}</button>
        <button class="aw-analysis-btn" @click="showReferenceAnswers = !showReferenceAnswers">
          {{ showReferenceAnswers ? '收起解析' : `查看真题解析（${q?.referenceAnswers.length || 0}份）` }}
        </button>
      </div>
      <div v-if="showReferenceAnswers" class="aw-analysis">
        <article v-for="(ans, ai) in q?.referenceAnswers" :key="ai" class="aw-answer-card">
          <div class="aw-answer-head">
            <b>{{ ans.label || `解析${ai + 1}` }}</b>
            <span>{{ ans.source }}</span>
          </div>
          <p>{{ ans.text }}</p>
        </article>
        <div v-if="!q?.referenceAnswers.length" class="aw-answer-empty">这道题暂无网搜解析。</div>
      </div>
      <button class="aw-done" @click="emit('finished')">完成，回今日训练</button>
    </div>
  </div>
</template>

<style scoped>
.aw-wrap { max-width: 900px; margin: 0 auto; padding: 16px 4px 40px; color: #1f2937; }
.aw-head { display: flex; align-items: center; gap: 16px; margin-bottom: 18px; }
.aw-back { background: none; border: none; color: #6b7280; font-size: 13px; cursor: pointer; padding: 6px 0; }
.aw-back:hover { color: #1e3a8a; }
.aw-head-title { flex: 1; display: flex; flex-direction: column; gap: 2px; }
.aw-head-title strong { font-size: 17px; color: #1e3a8a; }
.aw-head-title span { font-size: 12px; color: #9ca3af; }
.aw-progress { display: flex; gap: 6px; }
.aw-dot { width: 26px; height: 26px; border-radius: 50%; display: grid; place-items: center;
  font-size: 12px; background: #eef0f4; color: #9ca3af; font-weight: 600; }
.aw-dot.done { background: #dcfce7; color: #15803d; }
.aw-dot.active { background: #1e3a8a; color: #fff; }
.aw-loading, .aw-msg { padding: 40px; text-align: center; color: #9ca3af; font-size: 14px; }
.aw-stepbar { display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px; }
.aw-step-no { font-size: 15px; font-weight: 700; color: #1e3a8a; }
.aw-timer { font-size: 12px; color: #9ca3af; font-variant-numeric: tabular-nums; }
.aw-question { background: #f8fafc; border-left: 3px solid #1e3a8a; padding: 14px 16px; border-radius: 0 8px 8px 0;
  font-size: 15px; line-height: 1.6; margin-bottom: 8px; }
.aw-material { margin: 0 0 10px; border: 1px solid #fde68a; background: #fffbeb; border-radius: 8px; }
.aw-material summary { cursor: pointer; padding: 8px 12px; font-size: 12px; color: #92400e; font-weight: 600; list-style: none; }
.aw-material summary::-webkit-details-marker { display: none; }
.aw-material summary::before { content: "▸ "; color: #d97706; }
.aw-material[open] summary::before { content: "▾ "; }
.aw-material-body { padding: 2px 14px 12px; font-size: 13px; line-height: 1.85; color: #78350f; white-space: pre-wrap; }
.aw-q-actions { display: flex; align-items: center; gap: 10px; margin-bottom: 12px; }
.aw-analysis-btn { background: #fff; color: #1e3a8a; border: 1px solid #93c5fd; border-radius: 7px; padding: 6px 14px; font-size: 12px; cursor: pointer; }
.aw-analysis-btn:hover { background: #eff6ff; }
.aw-analysis-tip { font-size: 11px; color: #9ca3af; }
.aw-analysis { background: #fffbeb; border: 1px solid #fde68a; border-radius: 10px; padding: 14px; margin-bottom: 16px; }
.aw-answer-card { background: #fff; border: 1px solid #fde68a; border-radius: 8px; padding: 12px; margin-bottom: 10px; }
.aw-answer-head { display: flex; justify-content: space-between; gap: 10px; font-size: 12px; margin-bottom: 6px; }
.aw-answer-head b { color: #b45309; }
.aw-answer-head span { color: #9ca3af; }
.aw-answer-card p { margin: 0; font-size: 13px; line-height: 1.75; color: #78350f; white-space: pre-wrap; }
.aw-answer-empty { font-size: 12px; color: #9ca3af; }
.aw-speak { margin-bottom: 14px; }
.aw-guide { font-size: 14px; color: #374151; margin-bottom: 8px; font-weight: 500; }
.aw-draft { width: 100%; box-sizing: border-box; padding: 12px; border: 1px solid #d1d5db; border-radius: 8px;
  font-size: 13px; line-height: 1.6; resize: vertical; font-family: inherit; }
.aw-draft:focus { outline: none; border-color: #1e3a8a; box-shadow: 0 0 0 2px rgba(30,58,138,.08); }
.aw-reveal { width: 100%; padding: 12px; background: #eff6ff; border: 1px dashed #93c5fd; border-radius: 8px;
  color: #1e3a8a; font-size: 13px; cursor: pointer; }
.aw-reveal:hover { background: #dbeafe; }
.aw-candidates { margin-top: 14px; }
.aw-cand-head { display: flex; justify-content: space-between; align-items: center; font-size: 13px;
  color: #6b7280; margin-bottom: 8px; }
.aw-hide { background: none; border: none; color: #9ca3af; font-size: 12px; cursor: pointer; }
.aw-card-list { display: grid; grid-template-columns: repeat(2, 1fr); gap: 10px; }
.aw-card { border: 1px solid #e5e7eb; border-radius: 10px; padding: 12px; cursor: pointer; background: #fff;
  transition: border-color .15s, background .15s; }
.aw-card:hover { border-color: #93c5fd; }
.aw-card.picked { border-color: #1e3a8a; background: #f0f5ff; }
.aw-card-top { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
.aw-card-title { font-size: 14px; font-weight: 700; color: #1f2937; }
.aw-tier { font-size: 10px; padding: 2px 7px; border-radius: 10px; white-space: nowrap; }
.aw-tier.step-high { background: #fee2e2; color: #b91c1c; }
.aw-tier.step-common { background: #ffedd5; color: #c2410c; }
.aw-tier.step-extra { background: #f3f4f6; color: #6b7280; }
.aw-card-sub { font-size: 11px; color: #9ca3af; margin-top: 4px; }
.aw-card-hint { font-size: 12px; color: #6b7280; margin-top: 8px; line-height: 1.5; }
.aw-card-steps { margin-top: 8px; display: flex; flex-direction: column; gap: 4px; }
.aw-card-steps-label { font-size: 10px; color: #047857; font-weight: 700; }
.aw-card-step { font-size: 11px; color: #374151; line-height: 1.5; cursor: pointer; padding: 5px 8px;
  background: #f0fdf4; border-left: 2px solid #10b981; border-radius: 4px; }
.aw-card-step:hover { background: #dcfce7; }
.aw-card-step.used { background: #bbf7d0; color: #065f46; font-weight: 700; }
.aw-card-action { margin-top: 8px; }
.aw-card-action input { width: 100%; box-sizing: border-box; padding: 7px 9px; border: 1px solid #d1d5db;
  border-radius: 6px; font-size: 12px; }
.aw-card-cases { margin-top: 8px; }
.aw-card-cases summary { font-size: 11px; color: #1e3a8a; cursor: pointer; }
.aw-case { font-size: 11px; color: #4b5563; line-height: 1.6; margin: 5px 0 0 10px; }
.aw-actions { margin-top: 20px; display: flex; justify-content: flex-end; }
.aw-next { background: #1e3a8a; color: #fff; border: none; padding: 10px 26px; border-radius: 8px;
  font-size: 14px; cursor: pointer; }
.aw-next:disabled { opacity: .5; cursor: not-allowed; }
.aw-result-head h3 { font-size: 18px; color: #1e3a8a; margin: 0 0 4px; }
.aw-result-head p { font-size: 13px; color: #6b7280; margin: 0 0 14px; }
.aw-outline { background: #f8fafc; border: 1px solid #e5e7eb; border-radius: 8px; padding: 16px;
  font-size: 13px; line-height: 1.8; white-space: pre-wrap; font-family: inherit; color: #374151; }
.aw-result-actions { display: flex; gap: 10px; margin: 14px 0; }
.aw-copy { background: #1e3a8a; color: #fff; border: none; padding: 9px 20px; border-radius: 8px; font-size: 13px; cursor: pointer; }
.aw-full-toggle { background: #fff; color: #1e3a8a; border: 1px solid #93c5fd; padding: 9px 20px;
  border-radius: 8px; font-size: 13px; cursor: pointer; }
.aw-full-answer { background: #fffbeb; border: 1px solid #fde68a; border-radius: 8px; padding: 14px; }
.aw-full-step { margin-bottom: 12px; }
.aw-full-step b { font-size: 13px; color: #92400e; }
.aw-full-step p { font-size: 13px; line-height: 1.7; color: #78350f; margin: 4px 0 0; }
.aw-done { margin-top: 18px; background: #059669; color: #fff; border: none; padding: 10px 24px;
  border-radius: 8px; font-size: 14px; cursor: pointer; }
@media (max-width: 640px) { .aw-card-list { grid-template-columns: 1fr; } }
</style>
