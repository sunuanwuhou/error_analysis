export type NoteCopyFormat = 'md' | 'plain' | 'compact'

export interface NoteCopySource {
  title: string
  path: string
  markdown: string
}

const WHITESPACE_RE = /[\s\u3000\uFEFF\u200B\u00A0]+/g

export function markdownToReadableText(md: string): string {
  let text = String(md || '').replace(/\r\n/g, '\n')
  text = text.replace(/```[\s\S]*?```/g, (block) =>
    block.replace(/^```\w*\n?/, '').replace(/```$/, '').trim(),
  )
  text = text.replace(/!\[[^\]]*\]\([^)]*\)/g, '')
  text = text.replace(/\[([^\]]+)\]\([^)]*\)/g, '$1')
  text = text.replace(/^#{1,6}\s+/gm, '')
  text = text.replace(/\*\*\*(.+?)\*\*\*/g, '$1')
  text = text.replace(/\*\*(.+?)\*\*/g, '$1')
  text = text.replace(/\*(.+?)\*/g, '$1')
  text = text.replace(/__(.+?)__/g, '$1')
  text = text.replace(/_(.+?)_/g, '$1')
  text = text.replace(/`([^`]+)`/g, '$1')
  text = text.replace(/^>\s?/gm, '')
  text = text.replace(/^(-{3,}|\*{3,}|_{3,})\s*$/gm, '')
  text = text.replace(/\n{3,}/g, '\n\n')
  return text.trim()
}

/** 去掉全部空白（空格、缩进、换行），用于 AI 字数受限场景 */
export function compressTextForAi(text: string): string {
  return String(text || '').replace(WHITESPACE_RE, '')
}

export function buildNoteCopyPayload(src: NoteCopySource, format: NoteCopyFormat): string {
  if (!String(src.markdown || '').trim()) return ''
  const title = String(src.title || '').trim()
  const path = String(src.path || '').trim()

  if (format === 'md') {
    const parts: string[] = []
    if (title && !/^#\s/.test(src.markdown)) parts.push(`# ${title}`)
    if (path && path !== title) parts.push(`> ${path}`)
    if (parts.length) parts.push('')
    parts.push(src.markdown)
    return parts.join('\n')
  }

  const parts: string[] = []
  if (title) parts.push(title)
  if (path && path !== title) parts.push(path)
  if (parts.length) parts.push('')
  parts.push(markdownToReadableText(src.markdown))
  const plain = parts.join('\n')
  if (format === 'plain') return plain
  return compressTextForAi(plain)
}

export function getNoteCopySuccessLabel(format: NoteCopyFormat, plainLength?: number, compactLength?: number): string {
  if (format === 'md') return 'Markdown 已复制'
  if (format === 'plain') return '纯文本已复制'
  if (plainLength != null && compactLength != null && plainLength > 0) {
    const saved = Math.max(0, plainLength - compactLength)
    const pct = Math.round((saved / plainLength) * 100)
    return `压缩版已复制（${plainLength} → ${compactLength} 字，省 ${pct}%）`
  }
  return '压缩版已复制'
}
