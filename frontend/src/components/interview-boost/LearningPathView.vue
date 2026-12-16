<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { interviewBoostApi as api, type LearningPathData } from '@/api/interviewBoost'
import { track } from '@/api/activityTracker'

const emit = defineEmits<{
  (e: 'go', tab: string, theoryId?: string): void
}>()

const data = ref<LearningPathData | null>(null)
const error = ref('')

async function load() {
  error.value = ''
  try {
    data.value = await api.learningPath()
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e)
  }
}
onMounted(load)

function go(tab: string, theoryId?: string) {
  track('learning_path_go', { tab, theory_id: theoryId || '' })
  emit('go', tab, theoryId)
}

const statusLabel: Record<string, string> = {
  active: '进行中', done: '已完成', locked: '未解锁', unlocked: '可开始',
}
function barColor(pct: number) {
  return pct >= 100 ? '#16a34a' : pct > 0 ? '#2563eb' : '#9ca3af'
}
const covText = (d: LearningPathData) =>
  (d.stages.practice.coverage || [])
    .map((c) => `${c.trained_count}/${c.bank_count}`)
    .join(' · ')
</script>

<template>
  <div class="ilp-page">
    <div v-if="error" class="ilp-error">加载失败：{{ error }}　<button @click="load">重试</button></div>
    <div v-else-if="!data" class="ilp-loading">正在加载学习路径…</div>
    <template v-else>
      <div class="ilp-head">
        <div>
          <h2>学习路径</h2>
          <p class="ilp-sub">跟着走就行，不用自己想下一步学什么</p>
        </div>
        <div class="ilp-overall">
          <strong>{{ data.overall }}<small>%</small></strong>
          <span>总进度</span>
        </div>
      </div>
      <div class="ilp-track"><div class="ilp-track-fill" :style="{ width: data.overall + '%' }"></div></div>

      <div class="ilp-stages">
        <!-- 阶段1 打基础 -->
        <section class="ilp-card ilp-blue">
          <div class="ilp-card-head">
            <span class="ilp-num">1</span>
            <h3>打基础</h3>
            <span class="ilp-status" :class="'st-' + data.stages.foundation.status">
              {{ statusLabel[data.stages.foundation.status] || data.stages.foundation.status }}
            </span>
          </div>
          <p class="ilp-desc">看拆解卡 + 真刀真枪答出来，三步答满才算过</p>
          <div class="ilp-bar"><div class="ilp-bar-fill" :style="{ width: data.stages.foundation.progress_pct + '%', background: barColor(data.stages.foundation.progress_pct) }"></div></div>
          <ul class="ilp-stats">
            <li>真正练会 <b>{{ data.stages.foundation.passed_theory_count }}/{{ data.stages.foundation.theory_total }} 题型</b>（三步答满 180 字才算过关）</li>
            <li>答题拆解卡 <b>{{ data.stages.foundation.theory_total }} 类</b>（每步填什么 / 套用句式 / 常见坑）</li>
            <li class="ilp-note">笔记、例证、自评等级仅供参考，不计入进度</li>
          </ul>
          <button class="ilp-go" @click="go(data.stages.foundation.target_tab)">去看拆解卡 →</button>
        </section>

        <!-- 阶段2 练起来 -->
        <section class="ilp-card ilp-teal">
          <div class="ilp-card-head">
            <span class="ilp-num">2</span>
            <h3>练起来</h3>
            <span class="ilp-status" :class="'st-' + data.stages.practice.status">
              {{ statusLabel[data.stages.practice.status] || data.stages.practice.status }}
            </span>
          </div>
          <p class="ilp-desc">按固定步骤练习，练完立刻复盘</p>
          <div class="ilp-bar"><div class="ilp-bar-fill" :style="{ width: data.stages.practice.progress_pct + '%', background: barColor(data.stages.practice.progress_pct) }"></div></div>
          <ul class="ilp-stats">
            <li>已练 <b>{{ data.stages.practice.practiced }}/{{ data.stages.practice.question_total }} 题</b></li>
            <li>完成复盘 <b>{{ data.stages.practice.review_count }} 次</b></li>
            <li>题型覆盖 <b>{{ covText(data) }}</b></li>
          </ul>
          <button class="ilp-go" @click="go(data.stages.practice.target_tab)">开始练习 →</button>
        </section>

        <!-- 阶段3 突击 -->
        <section class="ilp-card ilp-gray">
          <div class="ilp-card-head">
            <span class="ilp-num">3</span>
            <h3>突击</h3>
            <span class="ilp-status" :class="'st-' + data.stages.sprint.status">
              {{ statusLabel[data.stages.sprint.status] || data.stages.sprint.status }}
            </span>
          </div>
          <p class="ilp-desc">针对薄弱题型限时专练，考前冲刺</p>
          <div class="ilp-bar"><div class="ilp-bar-fill" :style="{ width: data.stages.sprint.progress_pct + '%', background: barColor(data.stages.sprint.progress_pct) }"></div></div>
          <ul class="ilp-stats">
            <li>解锁条件：练满 <b>{{ data.stages.sprint.unlock_at }} 题</b>（当前 {{ data.stages.sprint.practiced }}）</li>
            <li>当前薄弱：<b>{{ data.stages.sprint.weakest_theory_title || '待积累' }}</b></li>
            <li>限时套题 <b>{{ data.stages.sprint.timed_sets }} 套</b>（开发中）</li>
          </ul>
          <button class="ilp-go" :disabled="data.stages.sprint.status === 'locked'" @click="go(data.stages.sprint.target_tab, data.stages.sprint.weakest_theory_id)">
            {{ data.stages.sprint.status === 'locked' ? '先去练习' : '突击薄弱题型 →' }}
          </button>
        </section>
      </div>

      <p class="ilp-foot">进度来自真实数据 · 每次操作后自动更新 · 点卡片直达对应模块</p>
    </template>
  </div>
</template>

<style scoped>
.ilp-page { padding: 4px 0 20px; }
.ilp-head { display: flex; align-items: center; justify-content: space-between; gap: 16px; margin-bottom: 10px; }
.ilp-head h2 { font-size: 18px; margin: 0; color: #1e3a8a; }
.ilp-sub { font-size: 13px; color: #9ca3af; margin: 3px 0 0; }
.ilp-overall { text-align: right; }
.ilp-overall strong { display: block; font-size: 26px; color: #1e3a8a; line-height: 1; }
.ilp-overall small { font-size: 13px; font-weight: 500; }
.ilp-overall span { font-size: 12px; color: #9ca3af; }
.ilp-track { height: 7px; background: #eef1f6; border-radius: 999px; overflow: hidden; margin-bottom: 20px; }
.ilp-track-fill { height: 100%; background: #2563eb; border-radius: 999px; transition: width .4s; }
.ilp-stages { display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 14px; }
.ilp-card { background: #fff; border: 1px solid #e8eaef; border-left: 3px solid #9ca3af; border-radius: 10px; padding: 16px 18px; }
.ilp-blue { border-left-color: #2563eb; }
.ilp-teal { border-left-color: #0d9488; }
.ilp-gray { border-left-color: #9ca3af; }
.ilp-card-head { display: flex; align-items: center; gap: 9px; margin-bottom: 8px; }
.ilp-num { display: inline-flex; align-items: center; justify-content: center; width: 24px; height: 24px; border-radius: 50%; background: #2563eb; color: #fff; font-size: 12px; font-weight: 700; }
.ilp-teal .ilp-num { background: #0d9488; }
.ilp-gray .ilp-num { background: #9ca3af; }
.ilp-card-head h3 { font-size: 15px; margin: 0; color: #1f2937; }
.ilp-status { margin-left: auto; font-size: 11px; padding: 2px 8px; border-radius: 999px; background: #f3f4f6; color: #6b7280; white-space: nowrap; }
.ilp-status.st-active { background: #eff6ff; color: #2563eb; }
.ilp-status.st-done, .ilp-status.st-unlocked { background: #ecfdf5; color: #059669; }
.ilp-status.st-locked { background: #f3f4f6; color: #9ca3af; }
.ilp-desc { font-size: 12px; color: #9ca3af; margin: 0 0 12px; line-height: 1.5; }
.ilp-bar { height: 5px; background: #eef1f6; border-radius: 999px; overflow: hidden; margin-bottom: 12px; }
.ilp-bar-fill { height: 100%; border-radius: 999px; transition: width .4s; }
.ilp-stats { list-style: none; margin: 0 0 14px; padding: 0; font-size: 12px; color: #6b7280; line-height: 1.9; }
.ilp-stats b { color: #1f2937; font-weight: 600; }
.ilp-stats .ilp-note { color: #9ca3af; font-size: 11px; line-height: 1.5; }
.ilp-go { width: 100%; padding: 8px; border: 1px solid #dbe3f0; border-radius: 7px; background: #f8faff; color: #1e3a8a; font-size: 13px; font-weight: 600; cursor: pointer; }
.ilp-go:hover:not(:disabled) { background: #eef3ff; }
.ilp-go:disabled { opacity: .55; cursor: not-allowed; }
.ilp-foot { font-size: 12px; color: #9ca3af; margin: 16px 0 0; }
.ilp-error, .ilp-loading { padding: 40px 20px; text-align: center; color: #6b7280; font-size: 14px; }
.ilp-error button { margin-left: 8px; padding: 4px 12px; border: 1px solid #d1d5db; border-radius: 6px; background: #fff; cursor: pointer; }
@media (max-width: 700px) { .ilp-stages { grid-template-columns: 1fr; } }
</style>
