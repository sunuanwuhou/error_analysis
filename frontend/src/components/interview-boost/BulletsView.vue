<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { interviewBoostApi as api, type AmmoBullet, type ArgumentItem } from '@/api/interviewBoost'

const emit = defineEmits<{ ammoDrill: [questionId: string] }>()

const loading = ref(true)
const loadError = ref('')
const bullets = ref<AmmoBullet[]>([])
const tierLabel = ref<Record<string, string>>({})
const total = ref(0)

const keyword = ref('') // 全库搜索
const tierFilter = ref('')
const expandedBullets = ref<Set<string>>(new Set())
const answerMap = ref<Record<string, { label: string; source: string; text: string }[]>>({})
const openQuestionId = ref('') // 当前展开解析的真题 id（手风琴，一次一道）

// 论证库：18 条按类别挂到答题动线环节，作为「论证弹药」随环节看
const argBank = ref<ArgumentItem[]>([])
const arguedIds = ref<Set<string>>(new Set()) // 本次已引用（点了就 +1，避免重复刷）
const ARG_CATEGORY_TO_SLOT: Record<string, string> = {
  金句: 'break', 意义: 'meaning', 原因: 'problem', 问题: 'problem',
  对策: 'solution', 论证方法: 'frame',
}
const ARG_SLOT_TITLE: Record<string, string> = {
  break: '开头不知道怎么开口时，套一句',
  meaning: '意义讲不厚时，按层次展开',
  problem: '提不出问题时按角度找、用对策反推',
  solution: '对策写不具体时，照着展开',
  frame: '把论点说厚的四种句式，全题通用',
}
const slotArgs = computed(() => argBank.value.filter((a) => ARG_CATEGORY_TO_SLOT[a.category] === selectedChain.value))
async function citeArgument(a: ArgumentItem) {
  if (arguedIds.value.has(a.id)) return
  try {
    await api.useArgument(a.id)
    const next = new Set(arguedIds.value)
    next.add(a.id)
    arguedIds.value = next
    a.usage_count += 1
  } catch { /* 引用计数失败不影响查看 */ }
}

// 答题动线：按教练主链把子弹归位（纯前端映射，不改数据）
const selectedChain = ref('')
const CHAIN: { key: string; label: string; kind: '分析' | '做事'; desc: string }[] = [
  { key: 'break', label: '① 破题 · 定调', kind: '分析', desc: '开头亮判断：引用 / 现象定位 / 表态 / 辩证两端 / 点破本质 / 名言递进' },
  { key: 'nature', label: '② 定性 · 挖深度', kind: '分析', desc: '给现象定性：精神价值 / 多元价值 / 人民性 / 深层解读 / 使用者主体' },
  { key: 'meaning', label: '③ 讲意义', kind: '分析', desc: '分层讲价值：多主体 / 需求侧 / 三维比喻 / 破时空 / 产业基础 / 三保障' },
  { key: 'problem', label: '④ 讲问题 · 挖成因', kind: '分析', desc: '理性看隐患：动力机制 / 供需矛盾 / 执行走样 / 观念升级' },
  { key: 'solution', label: '⑤ 讲对策 · 开药方', kind: '分析', desc: '给解决办法：监管服务 / 多方协同 / 闭环管理 / 制度体系 等' },
  { key: 'frame', label: '⑥ 贯穿骨架', kind: '分析', desc: '撑起整篇结构：知行理论 / 比喻骨架 / 三段对策 / 全过程防护' },
  { key: 'ending', label: '⑦ 结尾 · 升华', kind: '分析', desc: '收束表态：青年升华 / 目标回扣' },
  { key: 'do_before', label: '⑧ 做事 · 事前筹备', kind: '做事', desc: '开始前：调研 / 筹备 / 宣传 / 对接 / 接诉核实' },
  { key: 'do_during', label: '⑨ 做事 · 事中处置', kind: '做事', desc: '进行中：帮扶 / 办活动 / 公平安全 / 控险止损 / 分类处置 等' },
  { key: 'do_after', label: '⑩ 做事 · 事后长效', kind: '做事', desc: '收尾防反弹：长效机制（回访 / 巡查 / 动态评估）' },
]
// 每颗子弹归到哪个环节：按 category + subnode 判断
function slotOf(b: AmmoBullet): string {
  const c = b.category, s = b.subnode
  if (c === '开头') return 'break'
  if (c === '定性') return ['辩证破题', '本质定性', '名言破题'].includes(s) ? 'break' : 'nature'
  if (c === '影响') return 'meaning'
  if (c === '成因') return 'problem'
  if (c === '药方') return 'solution'
  if (c === '结尾') return 'ending'
  if (c === '骨架') return 'frame'
  if (c === '组织管理' || c === '应急应变') {
    if (s.startsWith('事前')) return 'do_before'
    if (s.startsWith('事中')) return 'do_during'
    if (s.startsWith('事后')) return 'do_after'
  }
  return 'frame'
}
function selectChain(key: string) {
  selectedChain.value = key
  keyword.value = ''
}

onMounted(async () => {
  try {
    const [data, args] = await Promise.all([api.ammo(), api.argumentBank()])
    bullets.value = data.bullets || []
    tierLabel.value = data.tier_label || {}
    total.value = data.total || 0
    answerMap.value = data.answer_map || {}
    argBank.value = args.items || []
    if (!selectedChain.value && CHAIN.length) selectedChain.value = CHAIN[0].key
  } catch (e) {
    loadError.value = e instanceof Error ? e.message : String(e)
  } finally {
    loading.value = false
  }
})

function toggleBullet(id: string) {
  const s = new Set(expandedBullets.value)
  if (s.has(id)) s.delete(id)
  else s.add(id)
  expandedBullets.value = s
}

function questionAnswers(id: string) {
  return answerMap.value[String(id || '').slice(0, 8)] || []
}

function toggleQuestion(id: string) {
  openQuestionId.value = openQuestionId.value === id ? '' : id
}

// 用这颗子弹去练：取它命中的第一道真题 id，带去实战向导
function drillBullet(b: AmmoBullet) {
  const hq = b.freq_stats?.hit_questions || []
  if (!hq.length) return
  emit('ammoDrill', String(hq[0].id))
}

// 搜索模式：有关键词时做全库搜索
const isSearching = computed(() => !!keyword.value.trim())

function groupsText(b: AmmoBullet) {
  return (b.groups_list || []).map((g) => `${g.name} ${g.items.join(' ')}`).join(' ')
}

// 提纲标签：从完整做法里提炼短标签（默认显示），点开仍是完整原文，数据一字不动
const OUTLINE_LEAD = /^(先点明|分别说清|用辩证|点明|落到|先讲|再讲|讲|说明|拆|补|建议|警惕|先安抚|表明态度|第一时间|收尾|收束|具体|明确|核心|关键)\s*[:：]?\s*/
function outlineLabel(t: string): string {
  const s = t.replace(OUTLINE_LEAD, '').trim()
  const m = s.match(/^([^：:，,、；;]{2,12})[：:]/)
  if (m) return m[1]
  const first = s.split(/[,，;；、]/)[0].trim()
  if (first.length >= 2 && first.length <= 12) return first
  return s.slice(0, 11) + (s.length > 11 ? '…' : '')
}

// 全库搜索：标题/提示/做法/案例/真题/标签都搜
const filteredBullets = computed(() => {
  const kw = keyword.value.trim().toLowerCase()
  if (!kw) return []
  let list = bullets.value.filter((b) =>
    [b.title, b.hint, b.primary_node, b.subnode, b.scene, b.category, ...b.tags_list,
     ...b.case_details_list.map((c) => c.topic + ' ' + c.detail),
     ...(b.steps_list || []), groupsText(b),
     ...(b.freq_stats?.hit_questions || []).map((h) => h.title || '')]
      .join(' ')
      .toLowerCase()
      .includes(kw),
  )
  if (tierFilter.value) list = list.filter((b) => b.freq_tier === tierFilter.value)
  return list
})

// 把全部子弹按 10 环节分组
const chainGroups = computed(() => CHAIN.map((c) => ({
  ...c,
  bullets: bullets.value.filter((b) => slotOf(b) === c.key),
})))
const chainBullets = computed(() => {
  const list = chainGroups.value.find((g) => g.key === selectedChain.value)?.bullets || []
  return tierFilter.value ? list.filter((b) => b.freq_tier === tierFilter.value) : list
})

const headTitle = computed(() => {
  if (isSearching.value) return `全库搜索「${keyword.value.trim()}」`
  const g = CHAIN.find((c) => c.key === selectedChain.value)
  return g ? g.label : '答题动线'
})

// 卡片网格数据源：搜索时看全库命中，平时看当前环节
const shownBullets = computed(() => isSearching.value ? filteredBullets.value : chainBullets.value)
</script>

<template>
  <div class="abl-page">
    <div v-if="loading" class="abl-empty">正在加载弹药库…</div>
    <div v-else-if="loadError" class="abl-empty">加载失败：{{ loadError }}</div>
    <div v-else class="abl-layout">
      <aside class="abl-tree abl-chain-tree">
        <div class="abl-tree-head">
          <h3>答题动线</h3>
          <span class="abl-total">{{ total }} 颗</span>
        </div>
        <p class="abl-chain-intro">按答题时"在哪一步用"归位，60 颗分成 10 环节。子弹内容与数据一字未改。</p>
        <div class="abl-chain-group-label">综合分析题 →</div>
        <div
          v-for="g in chainGroups.slice(0, 7)"
          :key="g.key"
          class="abl-chain-item"
          :class="{ active: selectedChain === g.key }"
          @click="selectChain(g.key)"
        >
          <span class="abl-chain-kind an">分析</span>
          <span class="abl-chain-label">{{ g.label }}</span>
          <em>{{ g.bullets.length }}</em>
        </div>
        <div class="abl-chain-group-label">做事题 →</div>
        <div
          v-for="g in chainGroups.slice(7)"
          :key="g.key"
          class="abl-chain-item"
          :class="{ active: selectedChain === g.key }"
          @click="selectChain(g.key)"
        >
          <span class="abl-chain-kind doing">做事</span>
          <span class="abl-chain-label">{{ g.label }}</span>
          <em>{{ g.bullets.length }}</em>
        </div>
        <p class="abl-tree-note">依据陪练聊天里教练讲的两条主链归位；同一步里子弹并列，原文完整保留。下方搜索为全库搜索。</p>
      </aside>

      <section class="abl-list">
        <div class="abl-list-head">
          <div>
            <h2>{{ headTitle }}</h2>
            <span v-if="isSearching" class="abl-list-sub">全库搜索 · 命中 {{ shownBullets.length }} 颗 · 每张卡片标注所属场景 / 题型 / 节点</span>
            <span v-else class="abl-list-sub">{{ CHAIN.find(c => c.key === selectedChain)?.desc }} · 本环节 {{ shownBullets.length }} 颗</span>
          </div>
          <div class="abl-filters">
            <select v-model="tierFilter" class="abl-select">
              <option value="">全部频次</option>
              <option v-for="t in Object.keys(tierLabel)" :key="t" :value="t">{{ tierLabel[t] }}</option>
            </select>
            <input v-model="keyword" class="abl-search" type="text" placeholder="全库搜：标题 / 做法 / 真题 / 案例…" />
            <button v-if="isSearching" class="abl-clear-search" @click="keyword = ''">清除</button>
          </div>
        </div>

        <div v-if="!shownBullets.length" class="abl-empty">这个节点还没有子弹。</div>
        <div v-else class="abl-card-grid">
        <article v-for="b in shownBullets" :key="b.bullet_id" class="abl-card"
          :class="{ 'abl-card-expanded': expandedBullets.has(b.bullet_id) }">
          <div class="abl-card-top">
            <span class="abl-card-id">{{ b.bullet_id }}</span>
            <span class="abl-tier" :class="`tier-${b.freq_tier}`">{{ b.tier_label }}</span>
            <span v-for="tag in b.tags_list" :key="tag" class="abl-tag">{{ tag }}</span>
          </div>
          <h3 class="abl-card-title">{{ b.title }}</h3>
          <div class="abl-meta">
            <span class="abl-loc">{{ b.scene }} / {{ b.category }} / {{ b.subnode }}</span>
            <span v-if="isSearching" class="abl-search-here">← 命中位置</span>
            <span class="abl-primary">主节点：{{ b.primary_node }}</span>
          </div>
          <div class="abl-card-hint">{{ b.hint }}</div>
          <!-- 做法按视角分组，默认收起，点标题展开 -->
          <details v-if="b.groups_list?.length" class="abl-groups-fold">
            <summary class="abl-groups-fold-sum">做法要点 · {{ b.groups_list.length }} 组 / {{ b.groups_list.reduce((n, g) => n + g.items.length, 0) }} 条</summary>
            <div class="abl-groups">
              <div v-for="(g, gi) in b.groups_list" :key="gi" class="abl-group">
                <div class="abl-group-name">{{ g.name }}</div>
                <ol class="abl-group-items">
                  <li v-for="(it, ii) in g.items" :key="ii" class="abl-group-item">
                    <details v-if="outlineLabel(it) !== it.trim()" class="abl-outline-item">
                      <summary class="abl-outline-sum">{{ outlineLabel(it) }}</summary>
                      <div class="abl-outline-full">{{ it }}</div>
                    </details>
                    <span v-else class="abl-outline-plain">{{ it }}</span>
                  </li>
                </ol>
              </div>
            </div>
          </details>
          <details v-else-if="b.steps_list?.length" class="abl-groups-fold">
            <summary class="abl-groups-fold-sum">具体操作 · {{ b.steps_list.length }} 条</summary>
            <div class="abl-steps">
              <ol class="abl-steps-list">
                <li v-for="(step, si) in b.steps_list" :key="si" class="abl-step">{{ step }}</li>
              </ol>
            </div>
          </details>
          <div class="abl-card-actions">
            <button class="abl-expand" @click="toggleBullet(b.bullet_id)">
              {{ expandedBullets.has(b.bullet_id) ? '收起案例与真题' : `展开案例 / 真题 (${b.case_details_list.length})` }}
            </button>
            <button v-if="b.freq_stats?.hit_questions?.length" class="abl-drill" @click="drillBullet(b)">用这颗去练 →</button>
          </div>
          <template v-if="expandedBullets.has(b.bullet_id)">
            <div v-for="(c, i) in b.case_details_list" :key="i" class="abl-case">
              <span class="abl-case-topic">{{ c.topic }}</span>
              <span v-if="c.year" class="abl-case-year">{{ c.year }}</span>
              <span class="abl-case-detail">{{ c.detail }}</span>
            </div>
            <div class="abl-stats">
              <span>命中真题 <b>{{ b.freq_stats?.question_count || 0 }}</b> 道</span>
              <span>覆盖题型 <b>{{ b.freq_stats?.category_count || 0 }}</b> 类</span>
              <span>跨 <b>{{ b.freq_stats?.year_count || 0 }}</b> 个年份</span>
              <span>全库热度 <b>{{ b.freq_stats?.score || 0 }}</b></span>
              <span v-if="b.freq_stats?.hit_categories?.length" class="abl-hit">命中题型：{{ b.freq_stats.hit_categories.join('、') }}</span>
            </div>
            <div v-if="b.freq_stats?.hit_questions?.length" class="abl-questions">
              <div class="abl-questions-title">命中的真题 <span class="abl-q-tip">点击查看解析</span></div>
              <div v-for="hq in b.freq_stats.hit_questions" :key="hq.id" class="abl-q-wrap">
                <button type="button" class="abl-question"
                  :class="{ open: openQuestionId === hq.id }"
                  @click="toggleQuestion(hq.id)">
                  <span class="abl-question-year">{{ hq.region_year || hq.year || '' }}</span>
                  <span class="abl-question-title">{{ hq.title }}</span>
                  <span class="abl-q-arrow">{{ openQuestionId === hq.id ? '▾' : '▸' }}</span>
                </button>
                <div v-if="openQuestionId === hq.id" class="abl-q-answers">
                  <template v-if="questionAnswers(hq.id).length">
                    <div v-for="(ans, ai) in questionAnswers(hq.id)" :key="ai" class="abl-q-answer"
                      :class="{ fenbi: (ans.label + ans.source).includes('粉笔') }">
                      <div class="abl-q-ans-head">
                        <b>{{ ans.label || ('解析' + (ai + 1)) }}</b>
                        <span v-if="ans.source" class="abl-q-ans-src">{{ ans.source }}</span>
                        <span v-if="(ans.label + ans.source).includes('粉笔')" class="abl-q-fenbi-badge">粉笔</span>
                      </div>
                      <p class="abl-q-ans-text">{{ ans.text }}</p>
                    </div>
                  </template>
                  <div v-else class="abl-q-empty">该题暂无解析（题库中未找到对应解析）</div>
                </div>
              </div>
            </div>
            <div v-else class="abl-questions-empty">暂无关联真题</div>
          </template>
        </article>
        </div>

        <!-- 论证弹药：按当前环节挂接论证库条目，默认收起，点开可引用 -->
        <details v-if="!isSearching && slotArgs.length" class="abl-argbox">
          <summary class="abl-argbox-sum">
            🧠 论证弹药 · 本环节可用 {{ slotArgs.length }} 条
            <span class="abl-argbox-tip">{{ ARG_SLOT_TITLE[selectedChain] || '' }}</span>
          </summary>
          <div class="abl-argbox-body">
            <div v-for="a in slotArgs" :key="a.id" class="abl-arg-item">
              <div class="abl-arg-head">
                <span class="abl-arg-cat">{{ a.category }}</span>
                <b>{{ a.title }}</b>
                <button
                  class="abl-arg-cite"
                  :class="{ cited: arguedIds.has(a.id) }"
                  :disabled="arguedIds.has(a.id)"
                  @click="citeArgument(a)"
                >{{ arguedIds.has(a.id) ? `已引用 · ${a.usage_count}` : `引用 · ${a.usage_count}` }}</button>
              </div>
              <p class="abl-arg-content">{{ a.content }}</p>
            </div>
          </div>
        </details>
      </section>
    </div>
  </div>
</template>

<style scoped>
.abl-page { min-height: 400px; }
.abl-layout { display: flex; gap: 24px; align-items: flex-start; }
.abl-chain-intro { font-size: 11px; color: #6b7280; line-height: 1.6; margin: 0 4px 12px; padding: 9px 10px; background: #f8fafc; border-radius: 7px; }
.abl-chain-group-label { font-size: 11px; font-weight: 700; color: #9ca3af; padding: 8px 6px 4px; }
.abl-chain-item { display: flex; align-items: center; gap: 7px; padding: 9px 8px; border-radius: 7px; cursor: pointer; font-size: 13px; color: #374151; margin-bottom: 2px; }
.abl-chain-item:hover { background: #f8f9fc; }
.abl-chain-item.active { background: #eef2ff; color: #1e3a8a; font-weight: 700; }
.abl-chain-kind { font-size: 10px; font-weight: 700; padding: 1px 6px; border-radius: 5px; flex-shrink: 0; }
.abl-chain-kind.an { background: #eef2ff; color: #4338ca; }
.abl-chain-kind.doing { background: #ecfdf5; color: #047857; }
.abl-chain-label { flex: 1; }
.abl-chain-item em { font-style: normal; font-size: 11px; color: #9ca3af; }
.abl-tree { flex: 0 0 284px; background: #fff; border: 1px solid #eceff4; border-radius: 10px; padding: 14px; position: sticky; top: 70px; max-height: calc(100vh - 90px); overflow-y: auto; }
.abl-tree-head { display: flex; align-items: baseline; justify-content: space-between; gap: 6px; padding: 0 4px 10px; border-bottom: 1px solid #f0f1f4; margin-bottom: 8px; }
.abl-tree-head h3 { margin: 0; font-size: 14px; color: #1e3a8a; }
.abl-total { font-size: 11px; color: #1e3a8a; background: #eef2ff; padding: 2px 8px; border-radius: 999px; }
.abl-tree-search { width: 100%; box-sizing: border-box; margin-bottom: 8px; padding: 7px 9px; border: 1px solid #d8dde6; border-radius: 6px; font-size: 12px; outline: none; }
.abl-tree-search:focus { border-color: #1e3a8a; }
.abl-tree-nomatch { padding: 12px 4px; font-size: 12px; color: #9ca3af; }
.abl-tree-group { margin-bottom: 6px; }
.abl-tree-group-l2 { margin: 0; }
.abl-tree-root { display: flex; align-items: center; gap: 6px; padding: 8px; border-radius: 7px; cursor: pointer; font-weight: 700; color: #374151; }
.abl-tree-root:hover { background: #f8f9fc; }
.abl-tree-root.active { background: #eef2ff; color: #1e3a8a; }
.abl-root-title { flex: 1; }
.abl-arrow { font-size: 11px; color: #9ca3af; }
.abl-tree-child { display: flex; align-items: center; gap: 5px; padding: 5px 6px 5px 14px; font-size: 13px; color: #4b5563; }
.abl-tree-child-l3 { padding-left: 32px; }
.abl-tree-child-l4 { padding-left: 52px; }
.abl-phase-group { margin: 1px 0; }
.abl-phase-head { font-weight: 600; color: #1e3a8a; }
.abl-phase-name { cursor: pointer; display: inline-flex; align-items: center; gap: 4px; }
.abl-phase-name:hover { color: #2563eb; }
.abl-phase-name em { font-style: normal; font-size: 11px; color: #9ca3af; font-weight: 400; }
.abl-phase-name.active { background: #dbeafe; color: #1e40af; border-radius: 4px; padding: 1px 4px; }
.abl-tree-line { width: 12px; height: 1px; background: #d8dde6; flex-shrink: 0; }
.abl-child-num { font-size: 11px; color: #9ca3af; flex-shrink: 0; }
.abl-child-title { flex: 1; min-width: 0; cursor: pointer; padding: 2px 6px; border-radius: 5px; }
.abl-child-title em { font-style: normal; font-size: 11px; color: #9ca3af; }
.abl-child-title:hover { background: #f8f9fc; }
.abl-child-title.active { background: #eef2ff; color: #1e3a8a; font-weight: 700; }
.abl-tree-note { margin: 12px 4px 0; font-size: 11px; color: #b0b7c3; line-height: 1.5; }
.abl-list { flex: 1; min-width: 0; }
.abl-list-head { display: flex; justify-content: space-between; align-items: center; gap: 12px; margin-bottom: 12px; flex-wrap: wrap; }
.abl-list-head h2 { margin: 0 0 2px; font-size: 18px; color: #1e3a8a; }
.abl-list-sub { font-size: 12px; color: #9ca3af; }
.abl-filters { display: flex; gap: 8px; flex-wrap: wrap; }
.abl-search, .abl-select { padding: 8px 10px; border: 1px solid #d8dde6; border-radius: 6px; font-size: 12px; outline: none; background: #fff; }
.abl-search:focus, .abl-select:focus { border-color: #1e3a8a; }
.abl-clear-search { padding: 8px 12px; border: 1px solid #d8dde6; border-radius: 6px; background: #fff; color: #6b7280; font-size: 12px; cursor: pointer; }
.abl-clear-search:hover { border-color: #1e3a8a; color: #1e3a8a; }
.abl-loc { color: #6b7280; font-weight: 600; }
.abl-primary { color: #9ca3af; margin-left: 8px; }
.abl-search-here { color: #1e3a8a; background: #dbeafe; font-size: 10px; padding: 0 6px; border-radius: 999px; margin-left: 6px; }
.abl-card-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(300px, 1fr)); gap: 12px; align-items: start; }
.abl-card { background: #fff; border: 1px solid #eceff4; border-radius: 10px; padding: 14px 16px; min-width: 0; }
.abl-card-expanded { grid-column: 1 / -1; }
.abl-card-grid .abl-groups { grid-template-columns: 1fr; }
.abl-card-top { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; margin-bottom: 6px; }
.abl-card-id { font-size: 10px; color: #b0b7c3; font-family: monospace; }
.abl-tier { font-size: 11px; padding: 2px 8px; border-radius: 999px; background: #eef2ff; color: #1e3a8a; }
.tier-global_high { background: #fee2e2; color: #b91c1c; }
.tier-category_high { background: #ffedd5; color: #c2410c; }
.tier-medium { background: #eef2ff; color: #1e3a8a; }
.tier-detail_only { background: #f3f4f6; color: #6b7280; }
.abl-tag { font-size: 11px; padding: 2px 8px; border-radius: 999px; background: #ecfdf5; color: #0f766e; }
.abl-card-title { margin: 0 0 4px; font-size: 15px; color: #1f2937; }
.abl-meta { font-size: 11px; color: #9ca3af; margin-bottom: 8px; }
.abl-card-hint { font-size: 13px; line-height: 1.7; color: #374151; background: #f8fafc; border-radius: 6px; padding: 8px 10px; }
.abl-steps { margin-top: 10px; padding: 8px 10px 8px 12px; background: #f0fdf4; border-left: 3px solid #16a34a; border-radius: 4px; }
.abl-steps-title { font-size: 11px; font-weight: 700; color: #15803d; margin-bottom: 5px; }
.abl-steps-list { margin: 0; padding-left: 18px; }
.abl-step { font-size: 12px; line-height: 1.65; color: #374151; padding: 2px 0; }
.abl-step::marker { color: #16a34a; font-weight: 700; }
/* 做法分组默认收起 */
.abl-groups-fold { margin-top: 10px; }
.abl-groups-fold-sum { cursor: pointer; list-style: none; display: inline-flex; align-items: center; gap: 6px; font-size: 12px; font-weight: 700; color: #1e3a8a; background: #eef2ff; padding: 5px 10px; border-radius: 6px; }
.abl-groups-fold-sum::-webkit-details-marker { display: none; }
.abl-groups-fold-sum::before { content: "▸"; font-size: 10px; transition: transform .15s; }
.abl-groups-fold[open] .abl-groups-fold-sum::before { transform: rotate(90deg); }
.abl-groups-fold-sum:hover { background: #dbeafe; }
/* v9：做法按视角分组 */
.abl-groups { margin-top: 8px; display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: 8px; }
.abl-group { background: #f8fafc; border: 1px solid #e8edf5; border-left: 3px solid #2563eb; border-radius: 6px; padding: 8px 10px 8px 12px; }
.abl-group-name { font-size: 12px; font-weight: 700; color: #1e40af; margin-bottom: 4px; }
.abl-group-items { margin: 0; padding-left: 17px; }
.abl-group-item { font-size: 12px; line-height: 1.6; color: #374151; padding: 1.5px 0; }
.abl-group-item::marker { color: #2563eb; font-weight: 700; }
/* 提纲化展示：默认短标签，点开看完整原文（数据不动） */
.abl-outline-plain { color: #374151; }
.abl-outline-item { font-size: 12px; }
.abl-outline-sum { cursor: pointer; color: #047857; font-weight: 600; list-style: none; display: inline-flex; align-items: center; gap: 5px; border-radius: 4px; padding: 1px 4px; }
.abl-outline-sum::-webkit-details-marker { display: none; }
.abl-outline-sum::before { content: "▸"; color: #10b981; font-size: 10px; transition: transform .15s; }
.abl-outline-item[open] .abl-outline-sum::before { transform: rotate(90deg); }
.abl-outline-sum:hover { background: #ecfdf5; }
.abl-outline-full { margin: 3px 0 6px; padding: 6px 9px; background: #f0fdf4; border-left: 2px solid #a7f3d0; border-radius: 0 4px 4px 0; color: #475467; font-weight: 400; line-height: 1.6; }
.abl-card-actions { display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-top: 8px; }
.abl-expand { border: none; background: none; color: #1e3a8a; font-size: 12px; cursor: pointer; padding: 0; }
.abl-drill { border: 1px solid #1e3a8a; background: #1e3a8a; color: #fff; font-size: 11px; font-weight: 600; padding: 4px 10px; border-radius: 6px; cursor: pointer; white-space: nowrap; }
.abl-drill:hover { background: #1e40af; }
.abl-case { display: flex; gap: 10px; margin-top: 8px; font-size: 12px; line-height: 1.6; }
.abl-case-topic { color: #b45309; flex: 0 0 96px; font-weight: 600; }
.abl-case-year { flex: 0 0 auto; font-size: 10px; color: #1e3a8a; background: #eef2ff; border: 1px solid #dbe4ff; padding: 1px 6px; border-radius: 4px; white-space: nowrap; height: fit-content; }
.abl-case-detail { color: #4b5563; flex: 1; }
.abl-stats { display: flex; flex-wrap: wrap; gap: 4px 14px; margin-top: 10px; padding-top: 8px; border-top: 1px dashed #eef0f4; font-size: 11px; color: #9ca3af; }
.abl-stats b { color: #1e3a8a; font-weight: 700; }
.abl-stats .abl-hit { flex-basis: 100%; color: #6b7280; }
.abl-questions { margin-top: 10px; padding: 8px 10px; background: #f8fafc; border-radius: 6px; }
.abl-questions-title { font-size: 11px; font-weight: 700; color: #1e3a8a; margin-bottom: 5px; }
.abl-q-tip { font-weight: 400; color: #9ca3af; margin-left: 6px; }
.abl-question { display: flex; gap: 8px; align-items: baseline; width: 100%; text-align: left; background: transparent; border: 0; border-radius: 5px; font-size: 12px; line-height: 1.6; padding: 4px 6px; cursor: pointer; font-family: inherit; }
.abl-question:hover { background: #eef2ff; }
.abl-question.open { background: #eef2ff; }
.abl-q-wrap + .abl-q-wrap { border-top: 1px dashed #e5e7eb; }
.abl-question-year { flex: 0 0 108px; font-size: 10px; color: #b45309; background: #fffbeb; border: 1px solid #fde68a; padding: 1px 5px; border-radius: 4px; white-space: nowrap; }
.abl-question-title { color: #374151; flex: 1; }
.abl-q-arrow { flex: 0 0 auto; font-size: 10px; color: #9ca3af; transition: transform .15s; }
.abl-question.open .abl-q-arrow { transform: rotate(90deg); color: #1e3a8a; }
.abl-q-answers { padding: 6px 6px 10px 122px; }
.abl-q-answer { background: #fff; border: 1px solid #e5e7eb; border-left: 3px solid #cbd5e1; border-radius: 6px; padding: 8px 10px; margin-bottom: 6px; }
.abl-q-answer.fenbi { border-left-color: #1e3a8a; background: #f5f7ff; }
.abl-q-ans-head { display: flex; flex-wrap: wrap; align-items: baseline; gap: 6px; margin-bottom: 4px; font-size: 11px; }
.abl-q-ans-head b { color: #1e3a8a; }
.abl-q-ans-src { color: #9ca3af; }
.abl-q-fenbi-badge { color: #fff; background: #1e3a8a; font-size: 10px; padding: 0 6px; border-radius: 999px; }
.abl-q-ans-text { margin: 0; font-size: 12px; line-height: 1.7; color: #374151; white-space: pre-wrap; }
.abl-q-empty { font-size: 11px; color: #b0b7c3; padding: 4px 0; }
.abl-questions-empty { margin-top: 8px; font-size: 11px; color: #b0b7c3; }
.abl-empty { padding: 60px; text-align: center; color: #9ca3af; background: #fff; border-radius: 10px; }
/* 论证弹药：随环节挂接，默认收起 */
.abl-argbox { margin-top: 16px; background: #f0fdf4; border: 1px solid #a7f3d0; border-left: 4px solid #16a34a; border-radius: 10px; }
.abl-argbox-sum { cursor: pointer; list-style: none; display: flex; align-items: center; gap: 10px; flex-wrap: wrap; padding: 12px 16px; font-size: 13px; font-weight: 700; color: #15803d; }
.abl-argbox-sum::-webkit-details-marker { display: none; }
.abl-argbox-sum::before { content: "▸"; font-size: 11px; transition: transform .15s; }
.abl-argbox[open] .abl-argbox-sum::before { transform: rotate(90deg); }
.abl-argbox-tip { font-size: 11px; font-weight: 400; color: #65a30d; }
.abl-argbox-body { padding: 0 16px 14px; display: grid; grid-template-columns: repeat(auto-fill, minmax(320px, 1fr)); gap: 10px; }
.abl-arg-item { background: #fff; border: 1px solid #dcfce7; border-radius: 8px; padding: 10px 12px; }
.abl-arg-head { display: flex; align-items: center; gap: 7px; flex-wrap: wrap; margin-bottom: 6px; }
.abl-arg-head b { font-size: 13px; color: #1f2937; }
.abl-arg-cat { font-size: 10px; color: #15803d; background: #dcfce7; padding: 1px 7px; border-radius: 999px; flex-shrink: 0; }
.abl-arg-cite { margin-left: auto; border: 1px solid #16a34a; background: #16a34a; color: #fff; font-size: 11px; padding: 2px 9px; border-radius: 5px; cursor: pointer; white-space: nowrap; }
.abl-arg-cite:hover { background: #15803d; }
.abl-arg-cite.cited { background: #f3f4f6; border-color: #d1d5db; color: #9ca3af; cursor: default; }
.abl-arg-content { margin: 0; font-size: 12px; line-height: 1.65; color: #4b5563; white-space: pre-wrap; }
@media (max-width: 900px) { .abl-layout { flex-direction: column; } .abl-tree { flex: auto; width: 100%; position: static; max-height: none; } }
</style>
