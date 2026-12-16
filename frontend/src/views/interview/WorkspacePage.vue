<script setup lang="ts">
import { onMounted, ref, computed } from 'vue'
import { savePortalLastModule } from '@/lib/portalPrefs'
import { interviewBoostApi as api, type InitData } from '@/api/interviewBoost'
import { track } from '@/api/activityTracker'
import PracticeView from '@/components/interview-boost/PracticeView.vue'
import KnowledgeView from '@/components/interview-boost/KnowledgeView.vue'
import ReviewView from '@/components/interview-boost/ReviewView.vue'
import TrainingLogView from '@/components/interview-boost/TrainingLogView.vue'
import ReferencesView from '@/components/interview-boost/ReferencesView.vue'
import BulletsView from '@/components/interview-boost/BulletsView.vue'

type Tab = 'practice' | 'knowledge' | 'bullets' | 'training' | 'review' | 'references'

const tab = ref<Tab>('practice')
const init = ref<InitData | null>(null)
const loadError = ref('')
const resumeRecordId = ref('') // 从「今日训练」点继续练习带过来的记录 id
const replayQuestionId = ref('') // 从「今日训练」点重做带过来的题目 id
const sameTypeTarget = ref<{ theoryId: string; excludeId: string } | null>(null) // 从复盘页点同类型下一题
const ammoDrillQuestionId = ref('') // 从弹药库点「用这颗去练」带过来的真题 id

// 从弹药库带题去实战：清空其它跳转态，按题目 id 直接进向导
function onAmmoDrill(questionId: string) {
  resumeRecordId.value = ''
  replayQuestionId.value = ''
  sameTypeTarget.value = null
  ammoDrillQuestionId.value = questionId
  tab.value = 'practice'
}

function onResume(recordId: string) {
  replayQuestionId.value = ''
  sameTypeTarget.value = null
  resumeRecordId.value = recordId
  tab.value = 'practice'
}
function onReplay(questionId: string) {
  resumeRecordId.value = ''
  sameTypeTarget.value = null
  replayQuestionId.value = questionId
  tab.value = 'practice'
}
function onNextSameType(theoryId: string, excludeId: string) {
  resumeRecordId.value = ''
  replayQuestionId.value = ''
  sameTypeTarget.value = { theoryId, excludeId }
  tab.value = 'practice'
}

// 从理论知识页跳转练习；带题型时自动按最弱题型抽题
function onPathGo(targetTab: string, theoryId?: string) {
  if (targetTab === 'practice' && theoryId) {
    resumeRecordId.value = ''
    replayQuestionId.value = ''
    sameTypeTarget.value = { theoryId, excludeId: '' }
  }
  switchTab(targetTab as Tab)
}

// 顶层状态
const weakCount = computed(() => init.value?.weak_count ?? 0)
const pendingCount = computed(() => init.value?.pending_corpus ?? 0)
const coverage = computed(() => {
  const c = init.value?.coverage ?? 0
  return `${Math.round(c * 100)}%`
})

async function bootstrap() {
  loadError.value = ''
  try {
    init.value = await api.init()
  } catch (e) {
    loadError.value = e instanceof Error ? e.message : String(e)
  }
}

function switchTab(next: Tab) {
  if (next !== tab.value) track('tab_switch', { to: next, from: tab.value })
  tab.value = next
  // v-show 切换不卸载子组件，知识页 Vditor 全屏可能锁死 body 滚动；
  // 切任意 Tab 都兜底解锁，避免实战页/复盘页滚不动。
  document.body.style.overflow = ''
  document.documentElement.style.overflow = ''
}

onMounted(() => {
  savePortalLastModule('interview')
  // 进入页面先解锁可能被上一屏 Vditor 全屏残留的 body 滚动锁
  document.body.style.overflow = ''
  document.documentElement.style.overflow = ''
  void bootstrap()
})
</script>

<template>
  <div class="ib-page">
    <header class="ib-topbar">
      <div class="ib-brand">
        <span class="ib-logo">⌁</span>
        <span class="ib-title">面试 · 提分工作台</span>
      </div>
      <div class="ib-badges">
        <span class="ib-badge ib-badge-amber" title="晨间待挑拣素材">📬 待挑拣 {{ pendingCount }} 条</span>
      </div>
      <nav class="ib-tabs" aria-label="工作台视图">
        <button :class="['ib-tab', { active: tab === 'knowledge' }]" @click="switchTab('knowledge')">
          理论知识
        </button>
        <button :class="['ib-tab', { active: tab === 'bullets' }]" @click="switchTab('bullets')">
          弹药库
        </button>
        <button :class="['ib-tab', { active: tab === 'practice' }]" @click="switchTab('practice')">
          实战练习
        </button>
        <button :class="['ib-tab', { active: tab === 'training' }]" @click="switchTab('training')">
          今日训练
        </button>
        <button :class="['ib-tab', { active: tab === 'review' }]" @click="switchTab('review')">
          会议复盘
        </button>
        <button :class="['ib-tab', { active: tab === 'references' }]" @click="switchTab('references')">
          相关资料
        </button>
      </nav>
      <div class="ib-topright">
        <span class="ib-coverage" title="真题覆盖率">真题覆盖 {{ coverage }}</span>
      </div>
    </header>

    <div v-if="loadError" class="ib-error">加载失败：{{ loadError }}　<button @click="bootstrap">重试</button></div>
    <div v-else-if="!init" class="ib-loading">正在加载工作台…</div>

    <main v-else class="ib-main">
      <PracticeView
        v-show="tab === 'practice'"
        :theory="init.theory"
        :tags="init.tags"
        :resume-record-id="resumeRecordId"
        :replay-question-id="replayQuestionId"
        :same-type-target="sameTypeTarget"
        :ammo-drill-question-id="ammoDrillQuestionId"
        @changed="bootstrap"
        @go-training-log="tab = 'training'"
        @resume-consumed="resumeRecordId = ''"
        @replay-consumed="replayQuestionId = ''"
        @same-type-consumed="sameTypeTarget = null"
        @ammo-drill-consumed="ammoDrillQuestionId = ''"
      />
      <TrainingLogView
        v-show="tab === 'training'"
        :theory="init.theory"
        @go-practice="tab = 'practice'"
        @resume="onResume"
        @replay="onReplay"
        @next-same-type="onNextSameType"
      />
      <KnowledgeView
        v-show="tab === 'knowledge'"
        :theory="init.theory"
        :tags="init.tags"
        :pending-count="init.pending_corpus"
        @changed="bootstrap"
        @practice="onPathGo('practice', $event)"
      />
      <BulletsView v-show="tab === 'bullets'" @ammo-drill="onAmmoDrill" />
      <ReviewView v-show="tab === 'review'" @changed="bootstrap" />
      <ReferencesView v-show="tab === 'references'" />
    </main>
  </div>
</template>

<style scoped>
.ib-page {
  /* AppShell 外壳是 height:100vh + overflow:hidden，且把面板直接子元素锁成 height:100%。
     这里必须自己成为滚动容器，否则超长内容（如题库列表）会被外壳裁掉、无法滚动。 */
  height: 100%;
  min-height: 0;
  overflow-y: auto;
  overflow-x: hidden;
  background: #f7f8fa;
  color: #1f2937;
  padding-bottom: 60px;
}
.ib-topbar {
  position: sticky;
  top: 0;
  z-index: 20;
  display: flex;
  align-items: center;
  gap: 20px;
  height: 54px;
  padding: 0 22px;
  background: #fff;
  border-bottom: 1px solid #e8eaef;
  box-shadow: 0 1px 3px rgba(30, 58, 138, 0.04);
}
.ib-brand {
  display: flex;
  align-items: center;
  gap: 8px;
  white-space: nowrap;
}
.ib-logo {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  border-radius: 8px;
  background: #1e3a8a;
  color: #fff;
  font-size: 18px;
  font-weight: 700;
}
.ib-title {
  font-size: 15px;
  font-weight: 700;
  color: #1e3a8a;
}
.ib-badges {
  display: flex;
  gap: 8px;
}
.ib-badge {
  font-size: 12px;
  padding: 4px 10px;
  border-radius: 999px;
  font-weight: 600;
  white-space: nowrap;
}
.ib-badge-red {
  background: #fef2f2;
  color: #b91c1c;
}
.ib-badge-amber {
  background: #fffbeb;
  color: #b45309;
}
.ib-tabs {
  display: flex;
  gap: 2px;
  margin: 0 auto;
  background: #f1f3f7;
  padding: 3px;
  border-radius: 999px;
}
.ib-tab {
  border: none;
  background: transparent;
  padding: 7px 18px;
  border-radius: 999px;
  font-size: 13px;
  font-weight: 600;
  color: #6b7280;
  cursor: pointer;
  transition: all 0.15s;
}
.ib-tab.active {
  background: #fff;
  color: #1e3a8a;
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.08);
}
.ib-topright {
  white-space: nowrap;
}
.ib-coverage {
  font-size: 12px;
  color: #6b7280;
  font-weight: 600;
}
.ib-main {
  /* 铺满面板宽度：不再锁 1240px，充分利用宽屏；左右留适度呼吸边距 */
  width: 100%;
  max-width: none;
  padding: 20px 26px;
  box-sizing: border-box;
}
.ib-loading,
.ib-error {
  padding: 60px 22px;
  text-align: center;
  color: #6b7280;
  font-size: 14px;
}
.ib-error button {
  margin-left: 8px;
  padding: 4px 12px;
  border: 1px solid #d1d5db;
  border-radius: 6px;
  background: #fff;
  cursor: pointer;
}

@media (max-width: 900px) {
  .ib-badges,
  .ib-topright {
    display: none;
  }
  .ib-topbar {
    gap: 10px;
    padding: 0 12px;
  }
}
</style>
