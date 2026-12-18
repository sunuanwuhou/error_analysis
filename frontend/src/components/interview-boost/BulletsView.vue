<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { interviewBoostApi as api, type AmmoBullet, type AmmoTreeResult } from '@/api/interviewBoost'

const emit = defineEmits<{ ammoDrill: [questionId: string] }>()

const loading = ref(true)
const loadError = ref('')
const scenes = ref<AmmoTreeResult['scenes']>([])
const bullets = ref<AmmoBullet[]>([])
const byTier = ref<Record<string, string[]>>({})
const tierLabel = ref<Record<string, string>>({})
const total = ref(0)

const selectedScene = ref('')
const selectedCategory = ref('')
const selectedSubnode = ref('')
const selectedPhase = ref('') // 动作类阶段筛选：事前 / 事中 / 事后
const expandedScenes = ref<Set<string>>(new Set())
const expandedCategories = ref<Set<string>>(new Set())
const treeKeyword = ref('') // 左侧树搜索：场景 / 题型 / 节点 / 子弹标题
const keyword = ref('') // 右侧子弹搜索
const tierFilter = ref('')
const expandedBullets = ref<Set<string>>(new Set())
const answerMap = ref<Record<string, { label: string; source: string; text: string }[]>>({})
const openQuestionId = ref('') // 当前展开解析的真题 id（手风琴，一次一道）

// 答题动线视图：按教练主链把子弹归位（纯前端映射，不改数据）
type ViewMode = 'chain' | 'tree'
const viewMode = ref<ViewMode>('chain')
const selectedChain = ref('')
function setView(mode: ViewMode) {
  viewMode.value = mode
  try { localStorage.setItem('abl_view_mode', mode) } catch { /* ignore */ }
}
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
// 每颗子弹归到哪个环节：按 category + subnode 判断，和整理预览一致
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
    const data = await api.ammo()
    scenes.value = data.scenes || []
    bullets.value = data.bullets || []
    byTier.value = data.by_tier || {}
    tierLabel.value = data.tier_label || {}
    total.value = data.total || 0
    answerMap.value = data.answer_map || {}
    if (scenes.value.length) {
      selectedScene.value = scenes.value[0].name
      expandedScenes.value = new Set([selectedScene.value])
      if (scenes.value[0].categories.length) {
        selectedCategory.value = scenes.value[0].categories[0].name
      }
    }
    try {
      const saved = localStorage.getItem('abl_view_mode') as ViewMode | null
      if (saved === 'tree' || saved === 'chain') viewMode.value = saved
    } catch { /* ignore */ }
    if (!selectedChain.value && CHAIN.length) selectedChain.value = CHAIN[0].key
  } catch (e) {
    loadError.value = e instanceof Error ? e.message : String(e)
  } finally {
    loading.value = false
  }
})

function toggleScene(name: string) {
  selectedScene.value = name
  selectedCategory.value = ''
  selectedSubnode.value = ''
  selectedPhase.value = ''
  tierFilter.value = ''
  const s = new Set(expandedScenes.value)
  if (s.has(name)) s.delete(name)
  else s.add(name)
  expandedScenes.value = s
}

function toggleCategory(sceneName: string, catName: string) {
  selectedScene.value = sceneName
  selectedCategory.value = catName
  selectedSubnode.value = ''
  selectedPhase.value = ''
  const key = `${sceneName}/${catName}`
  const s = new Set(expandedCategories.value)
  if (s.has(key)) s.delete(key)
  else s.add(key)
  expandedCategories.value = s
}

function selectSubnode(sceneName: string, catName: string, subName: string) {
  selectedScene.value = sceneName
  selectedCategory.value = catName
  selectedSubnode.value = subName
  selectedPhase.value = ''
}

function toggleBullet(id: string) {
  const s = new Set(expandedBullets.value)
  if (s.has(id)) s.delete(id)
  else s.add(id)
  expandedBullets.value = s
}

// 点阶段名：右侧筛出该阶段全部子弹（事前/事中/事后）
function selectPhase(sceneName: string, catName: string, phaseName: string) {
  selectedScene.value = sceneName
  selectedCategory.value = catName
  selectedSubnode.value = ''
  selectedPhase.value = phaseName
  const key = `${sceneName}/${catName}/${phaseName}`
  if (!expandedPhases.value.has(key)) {
    const s = new Set(expandedPhases.value)
    s.add(key)
    expandedPhases.value = s
  }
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

// 动作类：事前/事中/事后 阶段展开状态
const expandedPhases = ref<Set<string>>(new Set())
function phaseExpanded(key: string) {
  return !!treeKeyword.value.trim() || expandedPhases.value.has(key)
}
function togglePhase(scene: string, cat: string, phaseName: string) {
  const key = `${scene}/${cat}/${phaseName}`
  const s = new Set(expandedPhases.value)
  if (s.has(key)) s.delete(key)
  else s.add(key)
  expandedPhases.value = s
  // 点阶段即筛选右侧该阶段全部子弹
  if (selectedPhase.value === phaseName && selectedCategory.value === cat) {
    selectedPhase.value = '' // 再点一次取消阶段筛选
  } else {
    selectPhase(scene, cat, phaseName)
  }
}

const bulletMap = computed(() => new Map(bullets.value.map((b) => [b.bullet_id, b])))

// 左侧树搜索：命中场景/题型/节点名，或命中该节点下子弹的标题/提示/标签。
const filteredScenes = computed<AmmoTreeResult['scenes']>(() => {
  const kw = treeKeyword.value.trim().toLowerCase()
  if (!kw) return scenes.value
  const out: AmmoTreeResult['scenes'] = []
  for (const root of scenes.value) {
    const sceneHit = root.name.toLowerCase().includes(kw)
    const cats: AmmoTreeResult['scenes'][number]['categories'] = []
    for (const cat of root.categories) {
      const catHit = sceneHit || cat.name.toLowerCase().includes(kw)
      const subs: AmmoTreeResult['scenes'][number]['categories'][number]['subnodes'] = []
      for (const sub of cat.subnodes) {
        const subHit = catHit || sub.name.toLowerCase().includes(kw) || sub.bullet_ids.some((id) => {
          const b = bulletMap.value.get(id)
          return !!b && [b.title, b.hint, ...b.tags_list, ...(b.steps_list || []), groupsText(b)].join(' ').toLowerCase().includes(kw)
        })
        if (subHit) subs.push(sub)
      }
      if (catHit || subs.length) {
        cats.push({ ...cat, subnodes: catHit && !subs.length ? cat.subnodes : subs })
      }
    }
    if (cats.length) out.push({ ...root, categories: cats })
  }
  return out
})

function sceneExpanded(name: string) {
  return !!treeKeyword.value.trim() || expandedScenes.value.has(name)
}
function categoryExpanded(key: string) {
  return !!treeKeyword.value.trim() || expandedCategories.value.has(key)
}

// 搜索模式：有关键词时忽略左侧树选择，做全库搜索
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

const filteredBullets = computed(() => {
  const kw = keyword.value.trim().toLowerCase()
  // 全库搜索：标题/提示/做法/案例/真题/标签都搜，结果标注所属位置
  if (kw) {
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
  }
  // 树选择模式
  let list = bullets.value
  if (selectedScene.value) list = list.filter((b) => b.scene === selectedScene.value)
  if (selectedCategory.value) list = list.filter((b) => b.category === selectedCategory.value)
  if (selectedPhase.value) list = list.filter((b) => b.subnode.startsWith(selectedPhase.value + '·'))
  if (selectedSubnode.value) list = list.filter((b) => b.subnode === selectedSubnode.value)
  if (tierFilter.value) list = list.filter((b) => b.freq_tier === tierFilter.value)
  return list
})

// 动线视图：把全部子弹按 10 环节分组
const chainGroups = computed(() => CHAIN.map((c) => ({
  ...c,
  bullets: bullets.value.filter((b) => slotOf(b) === c.key),
})))
const chainBullets = computed(() => chainGroups.value.find((g) => g.key === selectedChain.value)?.bullets || [])

const headTitle = computed(() => {
  if (viewMode.value === 'chain') {
    if (isSearching.value) return `全库搜索「${keyword.value.trim()}」`
    const g = CHAIN.find((c) => c.key === selectedChain.value)
    return g ? g.label : '答题动线'
  }
  if (isSearching.value) return `全库搜索「${keyword.value.trim()}」`
  if (selectedPhase.value) return `${selectedCategory.value} · ${selectedPhase.value}阶段`
  if (selectedSubnode.value) return `${selectedCategory.value} · ${selectedSubnode.value}`
  if (selectedCategory.value) return `${selectedScene.value} · ${selectedCategory.value}`
  return selectedScene.value ? `${selectedScene.value} · 全部子弹` : '弹药库'
})

// 卡片网格的最终数据源：动线模式看当前环节，分类树模式看树筛选结果
const shownBullets = computed(() => viewMode.value === 'chain' ? chainBullets.value : filteredBullets.value)

function subCount(ids: string[]) {
  return ids.length
}
</script>

<template>
  <div class="abl-page">
    <div v-if="loading" class="abl-empty">正在加载弹药库…</div>
    <div v-else-if="loadError" class="abl-empty">加载失败：{{ loadError }}</div>
    <div v-else class="abl-layout">
      <div class="abl-viewbar">
        <button class="abl-viewtab" :class="{ active: viewMode === 'chain' }" @click="setView('chain')">答题动线</button>
        <button class="abl-viewtab" :class="{ active: viewMode === 'tree' }" @click="setView('tree')">原分类树</button>
        <span class="abl-viewhint">{{ viewMode === 'chain' ? '按教练主链归位：破题→定性→意义→问题→对策→结尾 / 事前→事中→事后' : '场景 → 题型 → 节点（系统原分类，未改动）' }}</span>
      </div>
      <aside class="abl-tree" v-if="viewMode === 'tree'">
        <div class="abl-tree-head">
          <h3>弹药库</h3>
          <span class="abl-total">{{ total }} 颗</span>
        </div>
        <input v-model="treeKeyword" class="abl-tree-search" type="search" placeholder="搜场景 / 题型 / 节点 / 子弹…" />
        <div v-if="treeKeyword && !filteredScenes.length" class="abl-tree-nomatch">没有匹配的节点</div>
        <div v-for="root in filteredScenes" :key="root.name" class="abl-tree-group">
          <div class="abl-tree-root" :class="{ active: selectedScene === root.name }" @click="toggleScene(root.name)">
            <span class="abl-root-title">{{ root.name }}</span>
            <span class="abl-arrow">{{ sceneExpanded(root.name) ? '▾' : '▸' }}</span>
          </div>
          <template v-if="sceneExpanded(root.name)">
            <div v-for="cat in root.categories" :key="cat.name" class="abl-tree-group abl-tree-group-l2">
              <div class="abl-tree-child">
                <span class="abl-tree-line"></span>
                <span class="abl-child-num">└</span>
                <span
                  class="abl-child-title"
                  :class="{ active: selectedScene === root.name && selectedCategory === cat.name && !selectedSubnode }"
                  @click="toggleCategory(root.name, cat.name)"
                >{{ cat.name }} <em>{{ cat.subnodes.reduce((n, s) => n + s.bullet_ids.length, 0) }}</em> <span class="abl-arrow">{{ categoryExpanded(`${root.name}/${cat.name}`) ? '▾' : '▸' }}</span></span>
              </div>
              <template v-if="categoryExpanded(`${root.name}/${cat.name}`)">
                <!-- 动作类：事前/事中/事后 阶段中间层 -->
                <template v-if="cat.phases?.length">
                  <div v-for="phase in cat.phases" :key="phase.name" class="abl-phase-group">
                    <div class="abl-tree-child abl-tree-child-l3 abl-phase-head">
                      <span class="abl-tree-line"></span>
                      <span class="abl-phase-name"
                        :class="{ active: selectedPhase === phase.name && selectedCategory === cat.name }"
                        @click="togglePhase(root.name, cat.name, phase.name)">
                        <span class="abl-arrow">{{ phaseExpanded(`${root.name}/${cat.name}/${phase.name}`) ? '▾' : '▸' }}</span>
                        {{ phase.name }} <em>{{ phase.subnodes.reduce((n, s) => n + s.bullet_ids.length, 0) }}</em>
                      </span>
                    </div>
                    <template v-if="phaseExpanded(`${root.name}/${cat.name}/${phase.name}`)">
                      <div v-for="sub in phase.subnodes" :key="sub.full_name || sub.name" class="abl-tree-child abl-tree-child-l4">
                        <span
                          class="abl-child-title"
                          :class="{ active: selectedScene === root.name && selectedCategory === cat.name && selectedSubnode === (sub.full_name || sub.name) }"
                          @click="selectSubnode(root.name, cat.name, sub.full_name || sub.name)"
                        >{{ sub.name }} <em>{{ subCount(sub.bullet_ids) }}</em></span>
                      </div>
                    </template>
                  </div>
                  </template>
                <!-- 综合/通用：直接列节点 -->
                <template v-else>
                  <div v-for="sub in cat.subnodes" :key="sub.name" class="abl-tree-child abl-tree-child-l3">
                    <span class="abl-tree-line"></span>
                    <span
                      class="abl-child-title"
                      :class="{ active: selectedScene === root.name && selectedCategory === cat.name && selectedSubnode === sub.name }"
                      @click="selectSubnode(root.name, cat.name, sub.name)"
                    >{{ sub.name }} <em>{{ subCount(sub.bullet_ids) }}</em></span>
                  </div>
                </template>
              </template>
            </div>
          </template>
        </div>
        <p class="abl-tree-note">场景 → 题型 → 节点；动作类按事前 / 事中 / 事后分组，点阶段名看该阶段全部子弹。右侧搜索为全库搜索。</p>
      </aside>

      <aside class="abl-tree abl-chain-tree" v-else>
        <div class="abl-tree-head">
          <h3>答题动线</h3>
          <span class="abl-total">{{ total }} 颗</span>
        </div>
        <p class="abl-chain-intro">按答题时"在哪一步用"归位，60 颗分成 10 环节。子弹内容与数据一字未改，可随时切回原分类树。</p>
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
        <p class="abl-tree-note">依据陪练聊天里教练讲的两条主链归位；同一步里子弹并列，原文完整保留。</p>
      </aside>

      <section class="abl-list">
        <div class="abl-list-head">
          <div>
            <h2>{{ headTitle }}</h2>
            <span v-if="viewMode === 'chain'" class="abl-list-sub">{{ CHAIN.find(c => c.key === selectedChain)?.desc }} · 本环节 {{ shownBullets.length }} 颗</span>
            <span v-else-if="isSearching" class="abl-list-sub">全库搜索 · 命中 {{ filteredBullets.length }} 颗 · 每张卡片标注所属场景 / 题型 / 节点</span>
            <span v-else class="abl-list-sub">共 {{ filteredBullets.length }} 颗子弹 · 做法按组常显 · 真题点击看解析</span>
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
          <!-- v9：做法按视角分组，常显 -->
          <div v-if="b.groups_list?.length" class="abl-groups">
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
          <div v-else-if="b.steps_list?.length" class="abl-steps">
            <div class="abl-steps-title">具体操作</div>
            <ol class="abl-steps-list">
              <li v-for="(step, si) in b.steps_list" :key="si" class="abl-step">{{ step }}</li>
            </ol>
          </div>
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
      </section>
    </div>
  </div>
</template>

<style scoped>
.abl-page { min-height: 400px; }
.abl-viewbar { display: flex; align-items: center; gap: 8px; margin-bottom: 16px; border-bottom: 1px solid #e5e9f0; padding-bottom: 10px; flex-wrap: wrap; }
.abl-viewtab { border: 1px solid #d8dde6; background: #fff; color: #6b7280; padding: 7px 18px; border-radius: 8px; font-size: 13px; font-weight: 700; cursor: pointer; }
.abl-viewtab:hover { border-color: #93c5fd; color: #1e3a8a; }
.abl-viewtab.active { background: #1e3a8a; color: #fff; border-color: #1e3a8a; }
.abl-viewhint { font-size: 12px; color: #9ca3af; margin-left: 6px; }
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
/* v9：做法按视角分组常显 */
.abl-groups { margin-top: 10px; display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: 8px; }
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
@media (max-width: 900px) { .abl-layout { flex-direction: column; } .abl-tree { flex: auto; width: 100%; position: static; max-height: none; } }
</style>
