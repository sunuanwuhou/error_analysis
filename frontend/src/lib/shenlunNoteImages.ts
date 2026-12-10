/**
 * 申论 Hub 笔记 Markdown 里的图片地址规范化。
 * 历史上传曾写入绝对域名（如 https://erroranaly.qzz.io/api/images/...），
 * 换本地/其他域名打开时浏览器不会带上登录 Cookie，图片 401/403 破碎显示。
 */

const ABS_IMAGE_API_RE =
  /https?:\/\/[^)\s]+\/api\/images\/([a-f0-9]{32,64})(?=[)\s]|$)/gi
const MD_IMAGE_RE = /!\[([^\]]*)\]\(([^)\s]+)(?:\s+"[^"]*")?\)/g

/** 把任意 host 的 /api/images/{hash} 收成同站相对路径 */
export function normalizeHubNoteImageUrls(md: string): string {
  return String(md || '').replace(ABS_IMAGE_API_RE, '/api/images/$1')
}

/** 上传接口返回值 → 写入 Markdown 的相对地址 */
export function toHubNoteImageMarkdownUrl(apiUrl: string): string {
  const u = String(apiUrl || '').trim()
  if (!u) return ''
  const m = u.match(/\/api\/images\/([a-f0-9]{32,64})/i)
  if (m) return `/api/images/${m[1].toLowerCase()}`
  if (u.startsWith('/')) return u
  try {
    const parsed = new URL(u, typeof window !== 'undefined' ? window.location.origin : 'http://local')
    if (parsed.pathname.startsWith('/api/images/')) return parsed.pathname
  } catch {
    /* ignore */
  }
  return u
}

export function listHubNoteImageUrls(md: string): string[] {
  const out: string[] = []
  String(md || '').replace(MD_IMAGE_RE, (_, _alt, src) => {
    out.push(String(src || ''))
    return _
  })
  return out
}
