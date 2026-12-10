// ============================================================
// Notes tab filtering and editor actions
// ============================================================
function filterNoteErrorList() {
  const searchInput = document.getElementById('noteSearchInput');
  const searchTerm = searchInput ? searchInput.value.trim().toLowerCase() : '';
  const list = document.getElementById('noteErrorList');
  if (!list) return;

  const filteredErrors = getErrorEntries().filter(e => {
    const pathText = typeof getErrorKnowledgePathText === 'function' ? getErrorKnowledgePathText(e) : '';
    const text = `${pathText} ${e.type || ''} ${e.subtype || ''} ${e.subSubtype || ''} ${e.question || ''}`.toLowerCase();
    return text.includes(searchTerm);
  });

  list.innerHTML = filteredErrors.map(e => `
    <div class="error-card" id="card-${escapeHtml(String(e.id || ''))}" data-error-id="${escapeHtml(String(e.id || ''))}" onclick="highlightNoteChapter('${escapeHtml(String((typeof resolveErrorKnowledgeNodeId === 'function' ? resolveErrorKnowledgeNodeId(e) : (e.noteNodeId || '')) || ''))}')">
      <div class="card-question">${escapeHtml(e.question)}</div>
      <div class="card-options">${escapeHtml(e.options)}</div>
      <div class="card-actions">
        <span class="badge">路径: ${escapeHtml(typeof getErrorKnowledgePathText === 'function' ? getErrorKnowledgePathText(e) : '')}</span>
      </div>
    </div>
  `).join('');
}

function highlightNoteChapter(type, subtype, subSubtype) {
  document.querySelectorAll('.note-panel-item-header').forEach(el => el.classList.remove('note-chapter-highlight'));
  let nodeId = '';
  if (type && !subtype && !subSubtype && typeof getKnowledgeNodeById === 'function' && getKnowledgeNodeById(type)) {
    nodeId = type;
  } else if (type || subtype || subSubtype) {
    const titles = [type || '', subtype || '', subSubtype || ''].filter(Boolean);
    if (titles.length && typeof getKnowledgeNodeByPathTitles === 'function') {
      const node = getKnowledgeNodeByPathTitles(titles);
      nodeId = node && node.id ? node.id : '';
    }
  }
  if (!nodeId) return;
  const target = document.querySelector(`[data-knowledge-node-id="${nodeId}"] .note-panel-item-header`);
  if (!target) return;
  target.classList.add('note-chapter-highlight');
  target.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
}

function toggleTablePicker() {
  const panel = document.getElementById('tablePickerPanel');
  if (!panel) return;
  const visible = panel.style.display !== 'none';
  panel.style.display = visible ? 'none' : '';
  if (!visible) {
    setTimeout(() => {
      const close = e => {
        if (!panel.contains(e.target) && e.target.id !== 'tablePickerBtn') {
          panel.style.display = 'none';
          document.removeEventListener('click', close);
        }
      };
      document.addEventListener('click', close);
    }, 0);
  }
}

function insertMdTable() {
  const rows = Math.min(20, Math.max(1, parseInt(document.getElementById('tblRows').value) || 3));
  const cols = Math.min(10, Math.max(1, parseInt(document.getElementById('tblCols').value) || 3));
  const ta = document.getElementById('noteTypeTextarea');
  if (!ta) return;
  const header = '| ' + Array.from({length: cols}, (_, i) => `列${i + 1}`).join(' | ') + ' |';
  const separator = '| ' + Array(cols).fill('---').join(' | ') + ' |';
  const row = '| ' + Array(cols).fill('    ').join(' | ') + ' |';
  const table = '\n' + [header, separator, ...Array(rows).fill(row)].join('\n') + '\n';
  const start = ta.selectionStart, end = ta.selectionEnd;
  ta.value = ta.value.substring(0, start) + table + ta.value.substring(end);
  ta.selectionStart = ta.selectionEnd = start + table.length;
  ta.focus();
  liveNotePreview();
  document.getElementById('tablePickerPanel').style.display = 'none';
}

function insertQuickMdTable(rows, cols) {
  const ta = document.getElementById('noteTypeTextarea');
  if (!ta) return;
  const safeRows = Math.min(20, Math.max(1, parseInt(rows, 10) || 3));
  const safeCols = Math.min(10, Math.max(1, parseInt(cols, 10) || 3));
  const header = '| ' + Array.from({ length: safeCols }, (_, i) => `Col${i + 1}`).join(' | ') + ' |';
  const separator = '| ' + Array(safeCols).fill('---').join(' | ') + ' |';
  const row = '| ' + Array(safeCols).fill('    ').join(' | ') + ' |';
  const table = '\n' + [header, separator, ...Array(safeRows).fill(row)].join('\n') + '\n';
  const start = ta.selectionStart;
  const end = ta.selectionEnd;
  ta.value = ta.value.substring(0, start) + table + ta.value.substring(end);
  ta.selectionStart = ta.selectionEnd = start + table.length;
  ta.focus();
  liveNotePreview();
  const panel = document.getElementById('tablePickerPanel');
  if (panel) panel.style.display = 'none';
}

function liveNotePreview() {
  const ta = document.getElementById('noteTypeTextarea');
  const preview = document.getElementById('noteSplitPreview');
  if (ta && preview) {
    const anchorPrefix = getKnowledgeNoteAnchorPrefix(selectedKnowledgeNodeId);
    const liveHeadings = extractMdHeadings(ta.value);
    const tocHtml = renderFloatingHeadingPanel(liveHeadings, anchorPrefix);
    preview.innerHTML = ta.value
      ? renderNotePreviewLayout(renderMd(ta.value, { anchorPrefix }), tocHtml)
      : '<span style="color:#ccc;font-size:12px;font-style:italic">输入 Markdown 后在此预览</span>';
  }
  if (preview) {
    requestAnimationFrame(() => {
      syncActiveNoteToc(preview);
      renderMathInElement(preview);
    });
  }
  const gta = document.getElementById('globalNoteTA');
  const gpv = document.getElementById('noteEditPreview');
  if (gta && gpv) requestAnimationFrame(() => renderMathInElement(gpv));
  if (gta && gpv) gpv.innerHTML = renderMd(gta.value) || '<span style="color:#ccc;font-size:12px;font-style:italic">右侧实时预览</span>';
}

function saveNoteTypeContent() {
  const ta = document.getElementById('noteTypeTextarea');
  if (!ta) return;
  ensureKnowledgeState({ preserveTreeShape: true, repair: false, persist: false });
  if (!selectedKnowledgeNodeId) return;
  const node = getKnowledgeNodeById(selectedKnowledgeNodeId);
  if (!node) return;
  node.contentMd = ta.value;
  node.updatedAt = new Date().toISOString();
  rememberSelectedKnowledgeNodeId(node.id);
  saveKnowledgeState({ preserveTreeShape: true });
  scheduleKnowledgeNoteSyncPush();
}

function setKnowledgeRelatedMode(mode) {
  knowledgeRelatedMode = mode === 'direct' ? 'direct' : 'all';
  renderKnowledgeNotesViewV2();
}

function markdownNoteToReadableText(md) {
  let text = String(md || '').replace(/\r\n/g, '\n');
  text = text.replace(/```[\s\S]*?```/g, (block) =>
    block.replace(/^```\w*\n?/, '').replace(/```$/, '').trim()
  );
  text = text.replace(/!\[[^\]]*\]\([^)]*\)/g, '');
  text = text.replace(/\[([^\]]+)\]\([^)]*\)/g, '$1');
  text = text.replace(/^#{1,6}\s+/gm, '');
  text = text.replace(/\*\*\*(.+?)\*\*\*/g, '$1');
  text = text.replace(/\*\*(.+?)\*\*/g, '$1');
  text = text.replace(/\*(.+?)\*/g, '$1');
  text = text.replace(/__(.+?)__/g, '$1');
  text = text.replace(/_(.+?)_/g, '$1');
  text = text.replace(/`([^`]+)`/g, '$1');
  text = text.replace(/^>\s?/gm, '');
  text = text.replace(/^(-{3,}|\*{3,}|_{3,})\s*$/gm, '');
  text = text.replace(/\n{3,}/g, '\n\n');
  return text.trim();
}

function compressNoteTextForAi(text) {
  return String(text || '').replace(/[\s\u3000\uFEFF\u200B\u00A0]+/g, '');
}

function buildKnowledgeNotePlainCopyPayload(src) {
  const title = String(src.title || '').trim();
  const path = String(src.path || '').trim();
  const parts = [];
  if (title) parts.push(title);
  if (path && path !== title) parts.push(path);
  if (parts.length) parts.push('');
  parts.push(markdownNoteToReadableText(src.markdown));
  return parts.join('\n');
}

function getCurrentKnowledgeNoteCopySource() {
  const nodeId = String(selectedKnowledgeNodeId || '').trim();
  const currentNode = typeof getKnowledgeNodeById === 'function' ? getKnowledgeNodeById(nodeId) : null;
  const workspaceMode = typeof kwGetWorkspaceMode === 'function'
    ? kwGetWorkspaceMode('note')
    : String(window.knowledgeWorkspaceMode || 'note');
  const noteViewMode = typeof kwGetNoteViewMode === 'function'
    ? kwGetNoteViewMode()
    : String(window.knowledgeNoteViewMode || 'current');
  const isTopLevel = currentNode && typeof kwIsTopLevelKnowledgeNode === 'function'
    ? kwIsTopLevelKnowledgeNode(currentNode)
    : !!(currentNode && typeof findKnowledgeParent === 'function' && !findKnowledgeParent(currentNode.id));

  if (workspaceMode === 'note' && noteViewMode === 'directory' && isTopLevel) {
    const previewId = typeof kwGetDirectoryPreviewNodeId === 'function'
      ? kwGetDirectoryPreviewNodeId()
      : String(window.knowledgeDirectoryPreviewNodeId || '').trim();
    const previewNode = previewId && typeof getKnowledgeNodeById === 'function'
      ? getKnowledgeNodeById(previewId)
      : null;
    if (previewNode) {
      const markdown = typeof resolveKnowledgeNodeMarkdown === 'function'
        ? String(resolveKnowledgeNodeMarkdown(previewNode) || '').trim()
        : String(previewNode.contentMd || '').trim();
      const path = typeof getKnowledgePathTitles === 'function' && typeof collapseKnowledgePathTitles === 'function'
        ? collapseKnowledgePathTitles(getKnowledgePathTitles(previewNode.id)).join(' > ')
        : '';
      return {
        title: String(previewNode.title || ''),
        path,
        markdown: markdown && markdown.toLowerCase() !== 'undefined' ? markdown : '',
      };
    }
  }

  let markdown = '';
  const ta = document.getElementById('noteTypeTextarea');
  if (ta && window.noteEditing) {
    markdown = String(ta.value || '');
  } else if (typeof resolveKnowledgeNodeMarkdown === 'function') {
    markdown = String(resolveKnowledgeNodeMarkdown(currentNode || nodeId) || '');
  } else if (currentNode) {
    markdown = String(currentNode.contentMd || '');
  }
  markdown = markdown.trim();
  if (markdown.toLowerCase() === 'undefined') markdown = '';

  const path = currentNode && typeof getKnowledgePathTitles === 'function' && typeof collapseKnowledgePathTitles === 'function'
    ? collapseKnowledgePathTitles(getKnowledgePathTitles(currentNode.id)).join(' > ')
    : '';
  return {
    title: String((currentNode && currentNode.title) || ''),
    path,
    markdown,
  };
}

function buildKnowledgeNoteCopyPayload(format) {
  const src = getCurrentKnowledgeNoteCopySource();
  if (!src.markdown) return '';
  const title = String(src.title || '').trim();
  const path = String(src.path || '').trim();
  if (format === 'plain') {
    return buildKnowledgeNotePlainCopyPayload(src);
  }
  if (format === 'compact') {
    return compressNoteTextForAi(buildKnowledgeNotePlainCopyPayload(src));
  }
  const parts = [];
  if (title && !/^#\s/.test(src.markdown)) parts.push(`# ${title}`);
  if (path && path !== title) parts.push(`> ${path}`);
  if (parts.length) parts.push('');
  parts.push(src.markdown);
  return parts.join('\n');
}

function getKnowledgeNoteCopySuccessMessage(format, plainLength, compactLength) {
  if (format === 'plain') return '纯文本已复制';
  if (format === 'compact') {
    if (plainLength > 0 && compactLength >= 0) {
      const saved = Math.max(0, plainLength - compactLength);
      const pct = Math.round((saved / plainLength) * 100);
      return `压缩版已复制（${plainLength} → ${compactLength} 字，省 ${pct}%）`;
    }
    return '压缩版已复制';
  }
  return 'Markdown 已复制';
}

function toggleKnowledgeNoteCopyMenu(event) {
  if (event && typeof event.stopPropagation === 'function') event.stopPropagation();
  const menu = document.getElementById('knowledgeNoteCopyMenu');
  if (!menu) return;
  const willOpen = menu.hasAttribute('hidden');
  if (willOpen) menu.removeAttribute('hidden');
  else menu.setAttribute('hidden', '');
  if (!willOpen) return;
  const close = (ev) => {
    const wrap = menu.closest('.knowledge-note-copy-wrap');
    if (wrap && wrap.contains(ev.target)) return;
    menu.setAttribute('hidden', '');
    document.removeEventListener('click', close);
  };
  setTimeout(() => document.addEventListener('click', close), 0);
}

function copyCurrentKnowledgeNote(format) {
  const menu = document.getElementById('knowledgeNoteCopyMenu');
  if (menu) menu.setAttribute('hidden', '');
  const mode = format === 'plain' ? 'plain' : (format === 'compact' ? 'compact' : 'md');
  const src = getCurrentKnowledgeNoteCopySource();
  const plainText = mode === 'md' ? '' : buildKnowledgeNotePlainCopyPayload(src);
  const text = buildKnowledgeNoteCopyPayload(mode);
  if (!String(text || '').trim()) {
    if (typeof showToast === 'function') showToast('当前笔记为空', 'error');
    else window.alert('当前笔记为空');
    return;
  }
  const okMsg = getKnowledgeNoteCopySuccessMessage(mode, plainText.length, text.length);
  const onSuccess = () => {
    if (typeof showToast === 'function') showToast(okMsg, 'success');
  };
  const onFailure = () => {
    if (typeof fallbackCopyText === 'function' && fallbackCopyText(text)) onSuccess();
    else window.prompt('可复制以下内容（Ctrl+C）：', text);
  };
  if (navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
    navigator.clipboard.writeText(text).then(onSuccess).catch(onFailure);
    return;
  }
  onFailure();
}
