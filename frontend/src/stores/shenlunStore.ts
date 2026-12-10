import { defineStore } from 'pinia'
import { ref } from 'vue'
import { shenlunApi, type SourceRecord } from '@/api/shenlun'
import { SL_DEFAULT_NODE_ID, routeQueryToNodeId } from '@/data/shenlunTree'

export const useShenlunStore = defineStore('shenlun', () => {
  const selectedNodeId = ref<string>(SL_DEFAULT_NODE_ID)

  const questionText = ref('')
  const materialText = ref('')
  const paperYear = ref('')
  const paperProvince = ref('')
  const paperSuiteType = ref('')

  const sourceRecord = ref<SourceRecord | null>(null)
  const sourceLoading = ref(false)
  const sourceError = ref<string | null>(null)

  let autosaveTimer: ReturnType<typeof setTimeout> | null = null

  function scheduleAutosave() {
    if (autosaveTimer) clearTimeout(autosaveTimer)
    autosaveTimer = setTimeout(() => void autosave(), 1500)
  }

  async function autosave() {
    if (!questionText.value.trim() && !materialText.value.trim()) return
    try {
      sourceLoading.value = true
      sourceError.value = null
      const rec = await shenlunApi.upsertSource({
        question_text_raw: questionText.value,
        material_text_raw: materialText.value,
        node_id: selectedNodeId.value,
        paper_year: paperYear.value,
        paper_province: paperProvince.value,
        paper_suite_type: paperSuiteType.value,
      })
      sourceRecord.value = rec
      paperYear.value = rec.paper_year ?? ''
      paperProvince.value = rec.paper_province ?? ''
      paperSuiteType.value = rec.paper_suite_type ?? ''
    } catch (e) {
      sourceError.value = (e as Error).message
    } finally {
      sourceLoading.value = false
    }
  }

  async function saveSource(): Promise<SourceRecord | null> {
    if (!questionText.value.trim() || !materialText.value.trim()) {
      sourceError.value = '请填写题目与材料'
      return null
    }
    if (autosaveTimer) clearTimeout(autosaveTimer)
    try {
      sourceLoading.value = true
      sourceError.value = null
      const rec = await shenlunApi.upsertSource({
        question_text_raw: questionText.value,
        material_text_raw: materialText.value,
        node_id: selectedNodeId.value,
        paper_year: paperYear.value,
        paper_province: paperProvince.value,
        paper_suite_type: paperSuiteType.value,
      })
      sourceRecord.value = rec
      return rec
    } catch (e) {
      sourceError.value = (e as Error).message
      return null
    } finally {
      sourceLoading.value = false
    }
  }

  function bootstrapFromRoute(query: Record<string, unknown>) {
    selectedNodeId.value = routeQueryToNodeId(query.node)
    questionText.value = ''
    materialText.value = ''
    paperYear.value = ''
    paperProvince.value = ''
    paperSuiteType.value = ''
    sourceRecord.value = null
    sourceError.value = null
    if (autosaveTimer) clearTimeout(autosaveTimer)
  }

  function resetInput() {
    questionText.value = ''
    materialText.value = ''
    paperYear.value = ''
    paperProvince.value = ''
    paperSuiteType.value = ''
    sourceRecord.value = null
    sourceError.value = null
    if (autosaveTimer) clearTimeout(autosaveTimer)
  }

  return {
    selectedNodeId,
    questionText,
    materialText,
    paperYear,
    paperProvince,
    paperSuiteType,
    sourceRecord,
    sourceLoading,
    sourceError,
    scheduleAutosave,
    saveSource,
    bootstrapFromRoute,
    resetInput,
  }
})
