const BASE = '/api/interview/boost'

export interface TheoryModule {
  id: string
  parent_id: string
  question_type: string
  mantra: string
  skeleton_json: string
  skeleton_list: string[]
  pitfalls: string
  mastery_level: number
  sort_order: number
}

export interface Tag {
  id: string
  name: string
  category: string
}

export interface CorpusItem {
  id: string
  category: string
  short_code: string
  memory_hint: string
  content: string
  tags: string
  tags_list: string[]
  usage_count: number
  is_verified: number
  created_at: string
}

export interface BoostQuestion {
  id: string
  title: string
  region_year: string
  theory_id: string
  source: string
  tags: string
  tags_list: string[]
  scene_tags_list: string[]
  reference_outline: string
  material?: string
  is_benchmark: number
  created_at: string
}

export interface ReferenceAnswer {
  label: string
  source: string
  text: string
}

export type QuestionSource = 'gd_real' | 'other_real' | 'mock'

export interface ExamContextItem {
  id: string
  scope: string
  title: string
  content: string
  source_note: string
}

export interface TopicGuide {
  id: string
  question_type: string
  position: number
  title: string
  review_points: string
  skeleton_json: string
  high_score_points: string
  pitfalls: string
  templates_json: string
  review_points_list: string[]
  skeleton_json_list: string[]
  high_score_points_list: string[]
  pitfalls_list: string[]
  templates_json_list: { name: string; how: string }[]
  source_note: string
}

export interface ArgumentItem {
  id: string
  category: string
  title: string
  content: string
  applicable_types: string[]
  tags: string[]
  source_note: string
  usage_count: number
}

export interface IbKnowledgeNode {
  id: string
  parent_id: string
  title: string
  sort_order: number
  created_at: string
  updated_at: string
}

export interface IbNoteRecord {
  node_id: string
  body_md: string
  updated_at: string
}

export interface ActionBullet {
  id: string
  text: string
  type: string
  scene_tags_list: string[]
  topic_tags_list: string[]
  act_tags_list: string[]
  steps_list: string[]
  prove: string
  source: string
  source_qid: string
  q_title: string
  q_year: string
}

export interface ActionBulletStepNode {
  id: string
  name: string
  count: number
}

export interface ActionBulletScene {
  id: string
  name: string
  icon: string
  steps: ActionBulletStepNode[]
}

export interface ActionBulletTreeResult {
  ok: boolean
  scenes: ActionBulletScene[]
  bullets: ActionBullet[]
  total: number
  step_names: Record<string, string>
}

// ===== v6 三步向导弹药库（三层卡片 + 频次打标） =====
export interface AmmoBullet {
  bullet_id: string
  scene: '通用' | '综合' | '动作'
  category: string
  subnode: string
  primary_node: string
  title: string
  hint: string
  case_details_list: { topic: string; detail: string; from?: string; year?: string }[]
  tags_list: string[]
  freq_tier: 'global_high' | 'category_high' | 'medium' | 'detail_only'
  tier_label: string
  freq_stats: {
    question_count: number
    category_count: number
    year_count: number
    score: number
    hit_categories: string[]
    hit_years?: string[]
    hit_questions?: { id: string; title: string; region_year?: string; year?: string }[]
  }
  sort_order: number
  /** v7：具体操作（可直接口述的动作序列） */
  steps_list?: string[]
  /** v7：语义关联的真实来源题 id */
  source_questions?: string[]
  /** v9：做法按视角分组（一颗子弹=一个调用框架，做法分3-5组常显） */
  groups_list?: { name: string; items: string[] }[]
}
/** 三级树：树 → 阶段 → 字段（字段引用子弹原文） */
export interface AmmoField {
  id: string
  bullet_id: string
  bullet: AmmoBullet
}
/** 并列组：阶段内的一个分组维度，组间有先后，组内字段也有顺序 */
export interface AmmoGroup {
  name: string
  /** par=并列维度（组内可挑着用），seq=单独/顺序组 */
  rule: 'par' | 'seq'
  fields: AmmoField[]
}
export interface AmmoStage {
  id: string
  title: string
  /** 该阶段可挂的论证库类别 */
  arg_cats: string[]
  fields: AmmoField[]
  /** 阶段内按并列组聚合（组间先后 + 组内顺序） */
  groups: AmmoGroup[]
}
export interface AmmoTree {
  id: string
  title: string
  stages: AmmoStage[]
}
export interface AmmoTreeViewResult {
  ok: boolean
  total: number
  trees: AmmoTree[]
  bullets: AmmoBullet[]
  answer_map: Record<string, ReferenceAnswer[]>
  tier_label: Record<string, string>
  tier_order: string[]
}
export interface AmmoTreeResult {
  ok: boolean
  total: number
  scenes: {
    name: string
    categories: {
      name: string
      subnodes: { name: string; bullet_ids: string[] }[]
      /** 动作类：按事前/事中/事后聚合的阶段层 */
      phases?: { name: string; subnodes: { name: string; full_name?: string; bullet_ids: string[] }[] }[]
    }[]
  }[]
  bullets: AmmoBullet[]
  by_tier: Record<string, string[]>
  /** 命中真题解析表：题目 id 前 8 位 → 解析数组（粉笔优先） */
  answer_map: Record<string, ReferenceAnswer[]>
  tier_order: string[]
  tier_label: Record<string, string>
  scene_order: Record<string, string[]>
}

export interface InitData {
  ok: boolean
  theory: TheoryModule[]
  tags: Tag[]
  pending_corpus: number
  weak_count: number
  question_total: number
  question_practiced: number
  coverage: number
  exam_context: ExamContextItem[]
  topic_guides: TopicGuide[]
  argument_bank: ArgumentItem[]
}

export interface DrawResult {
  ok: boolean
  mode: string
  batch_id: string
  questions: BoostQuestion[]
}

export interface BankQuestion {
  id: string
  title: string
  region_year: string
  theory_id: string
  source: QuestionSource
  tags_list: string[]
  practice_count: number
  last_proficiency: string
  reference_answers?: ReferenceAnswer[]
}

export interface BankPaper {
  region_year: string
  questions: BankQuestion[]
}

export interface BankListResult {
  ok: boolean
  papers: BankPaper[]
  total_questions: number
  total_papers: number
  available_years: string[]
  available_sources: { value: QuestionSource; label: string }[]
}

export interface CoachingStep {
  step_no: number
  step_key: string
  step_title: string
  guide_question: string
  hint: string
  my_answer: string
  time_spent_sec: number
  example_ids: string[]
  reference?: string
  model_answer?: string
}

export interface CoachingStartResult {
  ok: boolean
  record_id: string
  question: { id: string; title: string; theory_id: string; source: QuestionSource; scene_tags_list?: string[]; reference_answers?: ReferenceAnswer[] }
  steps: CoachingStep[]
}

export interface CoachingResumeResult {
  ok: boolean
  record_id: string
  status: string
  resume_at: number
  question: {
    id: string
    title: string
    theory_id: string
    source: QuestionSource
    tags_list: string[]
    scene_tags_list?: string[]
    reference_answers?: ReferenceAnswer[]
  }
  steps: CoachingStep[]
}

export interface CoachingRecord {
  id: string
  question_id: string
  question_title: string
  theory_id: string
  source: QuestionSource
  mode: string
  status: string
  total_steps: number
  done_steps: number
  time_spent_sec: number
  created_at: string
  finished_at: string
  ai_report?: string
  diagnosis_text?: string
  full_answer?: string
  reference_answers?: ReferenceAnswer[]
  has_diagnosis?: boolean
  steps?: CoachingStep[]
}

export interface MeetingDoc {
  id: string
  title: string
  meeting_date: string
  source_name: string
  file_name: string
  file_ext: string
  size_bytes: number
  char_count: number
  excerpt: string
  note: string
  ai_status: string
  doc_type?: string
  created_at: string
  updated_at: string
  content_text?: string
  ai_report?: string
}

export interface PracticeRecord {
  id: string
  batch_id: string
  question_id: string
  user_id: string
  mode: string
  time_spent_sec: number
  outline_snapshot: string
  clean_transcript: string
  speech_stats: string
  ai_review_report: string
  decision_score: number
  proficiency_tag: string
  status: string
  updated_at: string
  title: string
  theory_id: string
  outline_list: string[]
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    credentials: 'include',
    headers: { 'Content-Type': 'application/json', ...(init?.headers ?? {}) },
    ...init,
  })
  if (!res.ok) {
    let msg = `HTTP ${res.status}`
    try {
      const err = await res.json()
      msg = err?.detail ? String(err.detail) : msg
    } catch {
      /* ignore */
    }
    throw new Error(msg)
  }
  return res.json() as Promise<T>
}

export const interviewBoostApi = {
  init() {
    return request<InitData>('/init')
  },
  listCorpus(verified = 1) {
    return request<{ ok: boolean; items: CorpusItem[] }>(`/corpus/list?verified=${verified}`)
  },
  addTag(name: string, category = '') {
    return request<{ ok: boolean; id: string; created: boolean }>('/tags', {
      method: 'POST',
      body: JSON.stringify({ name, category }),
    })
  },
  setTheoryMastery(id: string, masteryLevel: number) {
    return request<{ ok: boolean; mastery_level: number }>(`/theory/${id}/mastery`, {
      method: 'PATCH',
      body: JSON.stringify({ mastery_level: masteryLevel }),
    })
  },
  verifyCorpus(id: string, isVerified: number) {
    return request<{ ok: boolean }>(`/corpus/${id}/verify`, {
      method: 'PATCH',
      body: JSON.stringify({ is_verified: isVerified }),
    })
  },
  recommend(tags: string[], opts?: { question_id?: string; step_no?: number }) {
    return request<{ ok: boolean; aces: CorpusItem[]; expand: CorpusItem[]; source?: string }>('/corpus/recommend', {
      method: 'POST',
      body: JSON.stringify({
        tags,
        question_id: opts?.question_id || '',
        step_no: opts?.step_no || 0,
      }),
    })
  },
  argumentBank(category = '') {
    return request<{ ok: boolean; items: ArgumentItem[] }>(
      `/knowledge/argument-bank${category ? `?category=${encodeURIComponent(category)}` : ''}`,
    )
  },
  useArgument(id: string) {
    return request<{ ok: boolean; updated: boolean }>(`/knowledge/argument/${id}/use`, {
      method: 'POST',
    })
  },
  actionBullets() {
    return request<ActionBulletTreeResult>('/knowledge/action-bullets')
  },
  ammo() {
    return request<AmmoTreeResult>('/knowledge/ammo')
  },
  ammoTree() {
    return request<AmmoTreeViewResult>('/knowledge/tree')
  },
  ibListNodes() {
    return request<{ ok: boolean; builtin: { id: string; title: string }[]; custom_nodes: IbKnowledgeNode[] }>(
      '/knowledge/nodes',
    )
  },
  ibCreateNode(parentId: string, title: string) {
    return request<{ ok: boolean; node: IbKnowledgeNode }>('/knowledge/nodes', {
      method: 'POST',
      body: JSON.stringify({ parent_id: parentId, title }),
    })
  },
  ibPatchNode(nodeId: string, title: string) {
    return request<{ ok: boolean; node: IbKnowledgeNode }>(`/knowledge/nodes/${nodeId}`, {
      method: 'PATCH',
      body: JSON.stringify({ title }),
    })
  },
  ibDeleteNode(nodeId: string) {
    return request<{ ok: boolean; deleted: number }>(`/knowledge/nodes/${nodeId}`, { method: 'DELETE' })
  },
  ibGetNote(nodeId: string) {
    return request<IbNoteRecord>(`/knowledge/notes?node_id=${encodeURIComponent(nodeId)}`)
  },
  ibPutNote(nodeId: string, bodyMd: string) {
    return request<IbNoteRecord>('/knowledge/notes', {
      method: 'PUT',
      body: JSON.stringify({ node_id: nodeId, body_md: bodyMd }),
    })
  },
  questionList(filters: { year?: string; question_type?: string; keyword?: string; source?: QuestionSource | '' } = {}) {
    const q = new URLSearchParams()
    if (filters.year) q.set('year', filters.year)
    if (filters.question_type) q.set('question_type', filters.question_type)
    if (filters.keyword) q.set('keyword', filters.keyword)
    if (filters.source) q.set('source', filters.source)
    const suffix = q.toString() ? `?${q.toString()}` : ''
    return request<BankListResult>(`/questions/list${suffix}`)
  },
  draw(
    mode: 'single' | 'exam3' | 'wrong_pool' | 'by_id' | 'by_paper',
    opts: { year?: string; question_id?: string; paper?: string; source?: QuestionSource | ''; theory_id?: string } = {},
  ) {
    const q = new URLSearchParams({ mode })
    if (opts.year) q.set('year', opts.year)
    if (opts.question_id) q.set('question_id', opts.question_id)
    if (opts.paper) q.set('paper', opts.paper)
    if (opts.source) q.set('source', opts.source)
    if (opts.theory_id) q.set('theory_id', opts.theory_id)
    return request<DrawResult>(`/questions/draw?${q.toString()}`)
  },
  coachingStart(questionId: string, mode = 'coaching_single') {
    return request<CoachingStartResult>('/coaching/start', {
      method: 'POST',
      body: JSON.stringify({ question_id: questionId, mode }),
    })
  },
  coachingResume(recordId: string) {
    return request<CoachingResumeResult>(`/coaching/resume/${encodeURIComponent(recordId)}`)
  },
  coachingStep(recordId: string, data: {
    step_no: number
    my_answer: string
    time_spent_sec: number
    example_ids?: string[]
  }) {
    return request<{ ok: boolean; step_no: number }>(`/coaching/step?record_id=${encodeURIComponent(recordId)}`, {
      method: 'POST',
      body: JSON.stringify(data),
    })
  },
  coachingFinish(recordId: string) {
    return request<{ ok: boolean; finished_at: string }>(`/coaching/finish?record_id=${encodeURIComponent(recordId)}`, {
      method: 'POST',
    })
  },
  coachingRecords(limit = 0) {
    return request<{ ok: boolean; records: CoachingRecord[] }>(`/coaching/records?limit=${limit}`)
  },
  coachingRecord(recordId: string) {
    return request<{ ok: boolean; record: CoachingRecord }>(`/coaching/record/${encodeURIComponent(recordId)}`)
  },
  deleteCoachingRecord(recordId: string) {
    return request<{ ok: boolean }>(`/coaching/record/${encodeURIComponent(recordId)}`, {
      method: 'DELETE',
    })
  },
  deleteCoachingRecords(recordIds: string[]) {
    return request<{ ok: boolean; deleted: number }>('/coaching/records/batch-delete', {
      method: 'POST',
      body: JSON.stringify({ record_ids: recordIds }),
    })
  },
  saveOutline(data: {
    question_id: string
    outline: string[]
    time_spent_sec: number
    batch_id?: string
    mode?: string
  }) {
    return request<{
      ok: boolean
      record_id: string
      sample_answer: string
      reference_outline: string
    }>('/practice/outline', {
      method: 'POST',
      body: JSON.stringify(data),
    })
  },
  setMastery(
    recordId: string,
    data: {
      proficiency_tag: string
      clean_transcript?: string
      ai_review_report?: string
      decision_score?: number
    },
  ) {
    return request<{ ok: boolean; promotion_suggestion: unknown }>(
      `/practice/${recordId}/mastery`,
      {
        method: 'PATCH',
        body: JSON.stringify(data),
      },
    )
  },
  weakPool() {
    return request<{ ok: boolean; records: PracticeRecord[] }>('/practice/weak')
  },
  records(limit = 50) {
    return request<{ ok: boolean; records: PracticeRecord[] }>(`/practice/records?limit=${limit}`)
  },

  // ---- 会议纪要留存 ----
  async uploadMeetingDoc(
    file: File,
    meta: { title?: string; meeting_date?: string; source_name?: string; note?: string },
  ) {
    const form = new FormData()
    form.append('file', file)
    if (meta.title) form.append('title', meta.title)
    if (meta.meeting_date) form.append('meeting_date', meta.meeting_date)
    if (meta.source_name) form.append('source_name', meta.source_name)
    if (meta.note) form.append('note', meta.note)
    // multipart 不能手动设 Content-Type，交给浏览器带 boundary
    const res = await fetch(`${BASE}/meeting-docs/upload`, {
      method: 'POST',
      credentials: 'include',
      body: form,
    })
    if (!res.ok) {
      let msg = `HTTP ${res.status}`
      try {
        const err = await res.json()
        msg = err?.detail ? String(err.detail) : msg
      } catch {
        /* ignore */
      }
      throw new Error(msg)
    }
    return res.json() as Promise<{
      ok: boolean
      id: string
      title: string
      char_count: number
      created_at: string
    }>
  },
  createChatDoc(data: { title?: string; content: string; chat_date?: string; note?: string }) {
    return request<{ ok: boolean; id: string; title: string; char_count: number; created_at: string }>('/chat-docs', {
      method: 'POST',
      body: JSON.stringify(data),
    })
  },
  meetingDocs() {
    return request<{ ok: boolean; docs: MeetingDoc[] }>('/meeting-docs')
  },
  meetingDoc(id: string) {
    return request<{ ok: boolean; doc: MeetingDoc }>(`/meeting-docs/${encodeURIComponent(id)}`)
  },
  deleteMeetingDoc(id: string) {
    return request<{ ok: boolean }>(`/meeting-docs/${encodeURIComponent(id)}`, {
      method: 'DELETE',
    })
  },
  trackActivity(events: Array<{ event_type: string; event_data?: Record<string, unknown>; occurred_at?: string }>) {
    return request<{ ok: boolean; written: number }>('/activity/events', {
      method: 'POST',
      body: JSON.stringify({ events }),
    })
  },
  learningPath() {
    return request<LearningPathData>('/learning-path')
  },
  answerBreakdown() {
    return request<{ ok: boolean; breakdown: Record<string, AnswerStep[]> }>('/answer-breakdown')
  },
  listReferences() {
    return request<{ ok: boolean; docs: ReferenceDoc[] }>('/references')
  },
  referenceDownloadUrl(id: string) {
    return `${BASE}/references/${encodeURIComponent(id)}/download`
  },
}

export interface ReferenceDoc {
  id: string
  title: string
  ext: string
  size_bytes: number
}

export interface AnswerStep {
  step_no: number
  step_title: string
  fill_in: string
  template: string
  pitfalls: string
}

export interface LearningPathData {
  ok: boolean
  overall: number
  stages: {
    foundation: {
      name: string
      status: string
      progress_pct: number
      node_total: number
      noted_nodes: number
      note_count: number
      argument_bank_count: number
      corpus_count: number
      example_total: number
      passed_theory_count: number
      pass_threshold_chars: number
      mastery_done: number
      mastery_sum: number
      theory_total: number
      note_count: number
      target_tab: string
    }
    practice: {
      name: string
      status: string
      progress_pct: number
      practiced: number
      question_total: number
      review_count: number
      coverage: Array<{ theory_id: string; bank_count: number; trained_count: number; coverage_pct: number }>
      target_tab: string
    }
    sprint: {
      name: string
      status: string
      progress_pct: number
      unlock_at: number
      practiced: number
      weakest_theory_id: string
      weakest_theory_title: string
      timed_sets: number
      target_tab: string
    }
  }
}
