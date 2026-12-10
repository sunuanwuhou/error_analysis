/** 申论题目剪贴板打包：原文 / 空行切割版（与后端 `_split_segments` 对齐） */

export type ShenlunCopyFields = {
  question_text_raw?: string | null
  material_text_raw?: string | null
}

/** 与 backend `_split_segments` 一致：按连续空行切开，丢掉空段 */
export function splitMaterialByBlankLines(material: string): string[] {
  const raw = material.trim()
  if (!raw) return []
  return raw
    .split(/\n{2,}/)
    .map((chunk) => chunk.trim())
    .filter(Boolean)
}

const EXTRACTION_SLOT = '```\n**你的提炼**\n```'

export function sourceCopyPackRaw(row: ShenlunCopyFields): string {
  const material = row.material_text_raw?.trim?.() ?? ''
  const question = row.question_text_raw?.trim?.() ?? ''
  const mBlock = material || '（暂无材料正文）'
  const qBlock = question || '（暂无题干）'
  return `【材料】\n${mBlock}\n\n【题目】\n${qBlock}`
}

/** 每段材料后插入提炼空槽，末尾附题目 */
export function sourceCopyPackSegmented(row: ShenlunCopyFields): string {
  const material = row.material_text_raw?.trim?.() ?? ''
  const question = row.question_text_raw?.trim?.() ?? ''
  const qBlock = question || '（暂无题干）'
  const segments = splitMaterialByBlankLines(material)

  const body =
    segments.length === 0
      ? `（暂无材料正文）\n\n${EXTRACTION_SLOT}`
      : segments.map((seg) => `${seg}\n\n${EXTRACTION_SLOT}`).join('\n\n')

  return `${body}\n\n【题目】\n${qBlock}`
}
