// 前端操作留痕：缓冲 + 批量上报，fire-and-forget，不阻塞用户交互。
// 事件类型约定见 backend/routers/interview_boost.py 的注释。
import { interviewBoostApi } from './interviewBoost'

type TrackEvent = {
  event_type: string
  event_data?: Record<string, unknown>
  occurred_at?: string
}

let queue: TrackEvent[] = []
let timer: number | null = null

function flush() {
  if (timer !== null) {
    window.clearTimeout(timer)
    timer = null
  }
  if (!queue.length) return
  const batch = queue
  queue = []
  // 静默失败：埋点绝不影响主流程
  void interviewBoostApi.trackActivity(batch).catch(() => {})
}

/** 记录一个操作事件。满 10 条或 3 秒后自动批量上报；页面隐藏时立即冲刷。 */
export function track(eventType: string, data: Record<string, unknown> = {}) {
  queue.push({
    event_type: eventType,
    event_data: data,
    occurred_at: new Date().toISOString(),
  })
  if (queue.length >= 10) {
    flush()
  } else if (timer === null) {
    timer = window.setTimeout(flush, 3000)
  }
}

if (typeof window !== 'undefined') {
  window.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'hidden') flush()
  })
  window.addEventListener('beforeunload', flush)
}

export const activityTracker = { track, flush }
