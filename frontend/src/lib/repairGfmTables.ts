/**
 * Repair AI-generated GFM tables whose cells contain hard line breaks.
 * Standard GFM requires one row per line; multi-line cells otherwise break rendering.
 */

function isSeparatorLine(line: string): boolean {
  const t = line.trim()
  if (!t.includes('-')) return false
  return /^\|?(\s*:?-+:?\s*\|)+\s*:?-+:?\s*\|?\s*$/.test(t)
}

function isPipeRow(line: string): boolean {
  return line.trimStart().startsWith('|')
}

function cellCount(row: string): number {
  const t = row.trim()
  if (!t.includes('|')) return 0
  const inner = t.replace(/^\|/, '').replace(/\|$/, '')
  return inner.split('|').length
}

function isCompleteRow(row: string, expectedCols: number): boolean {
  const t = row.trimEnd()
  if (!t.endsWith('|')) return false
  const n = cellCount(t)
  if (expectedCols > 0) return n >= expectedCols
  return n >= 2
}

/**
 * Flatten multi-line GFM table rows so marked/GFM can parse them.
 * Internal newlines become <br> (allowed inline HTML in GFM cells).
 */
export function repairGfmTables(markdown: string): string {
  const src = String(markdown || '').replace(/\r\n/g, '\n').replace(/\r/g, '\n')
  if (!src.includes('|')) return src

  const lines = src.split('\n')
  const out: string[] = []
  let i = 0

  while (i < lines.length) {
    const header = lines[i]
    const sep = i + 1 < lines.length ? lines[i + 1] : ''

    if (isPipeRow(header) && isSeparatorLine(sep)) {
      const cols = cellCount(header)
      out.push(header)
      out.push(sep)
      i += 2

      while (i < lines.length) {
        const line = lines[i]
        if (!line.trim()) {
          out.push(line)
          i += 1
          break
        }
        if (!isPipeRow(line) && !isSeparatorLine(line)) {
          // Orphan text after table ended early — leave as-is
          break
        }
        if (isSeparatorLine(line)) {
          out.push(line)
          i += 1
          continue
        }

        let row = line
        i += 1
        while (i < lines.length && !isCompleteRow(row, cols)) {
          const next = lines[i]
          if (!next.trim()) {
            // Blank inside incomplete cell: keep as soft break
            row += '<br>'
            i += 1
            continue
          }
          if (isPipeRow(next) && !row.trimEnd().endsWith('|')) {
            // Next row started while previous never closed — force-close
            row = `${row.trimEnd()} |`
            break
          }
          if (isPipeRow(next) && isCompleteRow(row, cols)) {
            break
          }
          row += `<br>${next.trim()}`
          i += 1
        }

        if (!row.trimEnd().endsWith('|') && cellCount(row) >= Math.max(2, cols - 1)) {
          row = `${row.trimEnd()} |`
        }
        out.push(row.replace(/\n/g, '<br>'))
      }
      continue
    }

    out.push(header)
    i += 1
  }

  return out.join('\n')
}
