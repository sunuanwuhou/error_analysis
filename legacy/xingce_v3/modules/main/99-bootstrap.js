// 引导 & 移动端壳层
function openMobileSidebar() {
  if (!isMobileViewport()) return;
  document.body.classList.add('mobile-sidebar-open');
}
function closeMobileSidebar() {
  document.body.classList.remove('mobile-sidebar-open');
}
function toggleMobileSidebar() {
  if (!isMobileViewport()) return;
  document.body.classList.toggle('mobile-sidebar-open');
}
function syncMobileSidebarState() {
  if (!isMobileViewport()) {
    document.body.classList.remove('mobile-sidebar-open');
  }
}

async function refreshRuntimeBadge() {
  const badge = document.getElementById('runtimeBadge');
  if (!badge) return;
  const controller = (typeof AbortController !== 'undefined') ? new AbortController() : null;
  const timer = setTimeout(() => {
    try { controller && controller.abort(); } catch (e) {}
  }, 1200);
  try {
    const res = await fetch('/api/runtime-info', {
      credentials: 'same-origin',
      cache: 'no-store',
      signal: controller ? controller.signal : undefined
    });
    if (!res.ok) throw new Error('runtime-info failed');
    const data = await res.json();
    const mode = String(data.mode || 'unknown');
    const label = String(data.label || 'Unknown runtime');
    const origin = String(data.origin || '');
    badge.dataset.mode = mode;
    badge.textContent = label;
    badge.title = origin ? `${label}\n${origin}` : label;
  } catch (error) {
    badge.dataset.mode = 'unknown';
    badge.textContent = 'Runtime: unknown';
    badge.title = 'Failed to load runtime info';
  } finally {
    clearTimeout(timer);
  }
}

function scheduleStartupNoteSync() {
  const run = () => {
    try {
      if (typeof syncNotesWithErrors === 'function') syncNotesWithErrors();
    } catch (error) {
      console.warn('startup note sync failed', error);
    }
  };
  if (typeof window.requestIdleCallback === 'function') {
    window.requestIdleCallback(run, { timeout: 1500 });
    return;
  }
  setTimeout(run, 300);
}

function scheduleWorkspaceWarmup() {
  if (typeof hasFullWorkspaceDataLoaded === 'function' && !hasFullWorkspaceDataLoaded()) return;
  if (typeof getErrorEntries === 'function' && getErrorEntries().length >= 800) return;
  const run = () => {
    if (appView !== 'workspace') return;
    if (typeof renderNotesByType !== 'function') return;
    try {
      renderNotesByType();
    } catch (error) {
      console.warn('workspace warmup failed', error);
    }
  };
  if (typeof window.requestIdleCallback === 'function') {
    window.requestIdleCallback(run, { timeout: 3200 });
    return;
  }
  setTimeout(run, 1600);
}

const LEGACY_SPLIT_BUNDLE_VERSION = '20260508-root-move-fix';
const LEGACY_MODAL_BUNDLE_SRC = `/assets/modules/legacy-app.modal.bundle.js?v=${LEGACY_SPLIT_BUNDLE_VERSION}`;
const LEGACY_WORKSPACE_BUNDLE_SRC = `/assets/modules/legacy-app.workspace.bundle.js?v=${LEGACY_SPLIT_BUNDLE_VERSION}`;
let legacyModalBundlePromise = null;
let legacyModalBundleLoaded = false;
let legacyWorkspaceBundlePromise = null;
let legacyWorkspaceBundleLoaded = false;

function hasLoadedScript(src) {
  if (document.querySelector(`script[src="${src}"]`)) return true;
  const file = String(src || '').split('/').pop().split('?')[0];
  if (!file) return false;
  return Array.from(document.getElementsByTagName('script')).some((el) => {
    const elSrc = el.getAttribute('src') || '';
    return elSrc.includes(file);
  });
}

function loadScriptBySrc(src) {
  if (hasLoadedScript(src)) return Promise.resolve();
  return new Promise((resolve, reject) => {
    const script = document.createElement('script');
    script.src = src;
    script.async = false;
    script.onload = () => resolve();
    script.onerror = () => reject(new Error(`script load failed: ${src}`));
    document.head.appendChild(script);
  });
}

function ensureLegacyModalBundleLoaded() {
  if (legacyModalBundleLoaded || hasLoadedScript(LEGACY_MODAL_BUNDLE_SRC)) {
    legacyModalBundleLoaded = true;
    return Promise.resolve();
  }
  if (typeof window.__v53EnsureLegacyModalBundleLoaded === 'function') {
    return Promise.resolve(window.__v53EnsureLegacyModalBundleLoaded()).then(() => {
      legacyModalBundleLoaded = true;
    });
  }
  if (legacyModalBundlePromise) return legacyModalBundlePromise;
  legacyModalBundlePromise = loadScriptBySrc(LEGACY_MODAL_BUNDLE_SRC)
    .then(() => {
      legacyModalBundleLoaded = true;
    })
    .finally(() => {
      legacyModalBundlePromise = null;
    });
  return legacyModalBundlePromise;
}

function ensureLegacyWorkspaceBundleLoaded() {
  if (legacyWorkspaceBundleLoaded || hasLoadedScript(LEGACY_WORKSPACE_BUNDLE_SRC)) {
    legacyWorkspaceBundleLoaded = true;
    return Promise.resolve();
  }
  if (legacyWorkspaceBundlePromise) return legacyWorkspaceBundlePromise;
  legacyWorkspaceBundlePromise = loadScriptBySrc(LEGACY_WORKSPACE_BUNDLE_SRC)
    .then(() => {
      legacyWorkspaceBundleLoaded = true;
    })
    .finally(() => {
      legacyWorkspaceBundlePromise = null;
    });
  return legacyWorkspaceBundlePromise;
}

if (typeof window !== 'undefined') {
  window.ensureLegacyModalBundleLoaded = ensureLegacyModalBundleLoaded;
  window.ensureLegacyWorkspaceBundleLoaded = ensureLegacyWorkspaceBundleLoaded;
  window.__resolveDeclarativeHandler = async function resolveDeclarativeHandler(payload) {
    const error = payload && payload.error;
    const isReferenceError = Boolean(
      error && (
        error.name === 'ReferenceError' ||
        /is not defined/i.test(String(error.message || ''))
      )
    );
    if (!isReferenceError) return false;
    const message = String((error && error.message) || '');
    const missingNameMatch = message.match(/^([A-Za-z_$][A-Za-z0-9_$]*) is not defined$/);
    const missingName = missingNameMatch ? missingNameMatch[1] : '';
    const workspaceLikelyNames = new Set([
      'renderAll',
      'renderNotesByType',
      'renderSidebar',
      'openWorkspaceView',
      'switchTab',
      'openEditModal',
      'openKnowledgeTreeSortModal',
      'setKnowledgeTreeSortParent',
      'moveKnowledgeTreeSortSibling',
    ]);
    if (!legacyWorkspaceBundleLoaded && workspaceLikelyNames.has(missingName)) {
      await ensureLegacyWorkspaceBundleLoaded();
      return true;
    }
    const modalLikelyNames = new Set([
      'startRandomNoteReview',
      'startRandomQuestion',
      'openQuickAddModal',
      'startQuiz',
      'startFullPractice',
      'openModal',
      'closeModal',
      'showToast',
      'openKnowledgeScopeExportModal',
      'selectKnowledgeScopeExportFmt',
      'confirmKnowledgeScopeExport',
      'exportKnowledgeScopeForAI',
    ]);
    if (legacyModalBundleLoaded && missingName && typeof window[missingName] !== 'function') {
      legacyModalBundleLoaded = false;
    }
    if (legacyModalBundleLoaded && !modalLikelyNames.has(missingName)) return false;
    await ensureLegacyModalBundleLoaded();
    return typeof window[missingName] === 'function' || modalLikelyNames.has(missingName);
  };
}

function flushKnowledgeNoteOnPageHide() {
  if (typeof saveKnowledgeNoteDraftToLocalStorage === 'function') {
    saveKnowledgeNoteDraftToLocalStorage();
  }
  if (typeof flushKnowledgeNoteDraftFromDom === 'function') {
    flushKnowledgeNoteDraftFromDom();
  }
  if (typeof persistKnowledgeStateNow === 'function') {
    persistKnowledgeStateNow().catch(() => {});
  }
}

function scheduleStartupKnowledgeNoteRecovery() {
  const run = () => {
    if (typeof maybePullKnowledgeNotesOnStartup === 'function') {
      maybePullKnowledgeNotesOnStartup().catch((e) => {
        console.warn('[bootstrap] knowledge note startup pull failed', e);
      });
    }
  };
  setTimeout(run, 2500);
}

(async () => {
  try {
  const ALL_KEYS = [
    KEY_ERRORS, KEY_REVEALED, KEY_EXP_TYPES, KEY_EXP_MAIN, KEY_EXP_SUB2,
    KEY_GLOBAL_NOTE, KEY_TODAY_DATE, KEY_TODAY_DONE, KEY_HISTORY,
    KEY_TYPE_RULES, KEY_NOTES_BY_TYPE, KEY_NOTE_IMAGES, KEY_DIR_TREE,
    KEY_KNOWLEDGE_TREE, KEY_KNOWLEDGE_NOTES
  ];
  await DB.migrateFromLocalStorage(ALL_KEYS);
  const deferErrorsOnStartup = typeof shouldDeferFullDataLoadOnStartup === 'function'
    ? shouldDeferFullDataLoadOnStartup()
    : false;
  await loadData({ deferErrors: deferErrorsOnStartup });
  // ensureKnowledgeState is defined in workspace bundle; do not eager-load it here.
  if (typeof hasFullWorkspaceDataLoaded !== 'function' || hasFullWorkspaceDataLoaded()) {
    const allTypes = [...new Set(errors.map(e => e.type))];
    allTypes.forEach(t => expMain.add(t));
    errors.forEach(e => {
      expMainSub.add('sub:' + (e.type || '') + '::' + ((e.subtype) || '未分类'));
      if (e.subSubtype) expMainSub2.add('s2:' + (e.type || '') + '::' + ((e.subtype) || '未分类') + '::' + e.subSubtype);
    });
    saveExpMain();
    scheduleStartupNoteSync();
  }
  initUiChromePrefs();
  syncMobileSidebarState();
  window.addEventListener('resize', syncMobileSidebarState);
  document.getElementById('navScroll')?.addEventListener('click', () => { if (isMobileViewport()) closeMobileSidebar(); });
  renderSidebar();
  if (typeof ensureLocalBackupMenuButton === 'function') ensureLocalBackupMenuButton();
  if (typeof ensureCloudFullBackupMenuButton === 'function') ensureCloudFullBackupMenuButton();
  if (typeof ensureCloudFullRestoreMenuButton === 'function') ensureCloudFullRestoreMenuButton();
  if (typeof syncAppViewChrome === 'function') syncAppViewChrome();
  if (typeof switchAppView === 'function') switchAppView('workspace');
  refreshRuntimeBadge().catch(() => {});
  refreshCloudSession().catch(() => {}).finally(() => {
    scheduleStartupKnowledgeNoteRecovery();
  });
  if (deferErrorsOnStartup && typeof scheduleDeferredFullWorkspaceLoad === 'function') {
    scheduleDeferredFullWorkspaceLoad();
  }
  scheduleWorkspaceWarmup();
  checkStorageUsage();
  setTimeout(() => {
    if (typeof ensureDailyLocalBackup === 'function') ensureDailyLocalBackup();
  }, 4000);

  window.addEventListener('beforeunload', () => {
    flushKnowledgeNoteOnPageHide();
    if (typeof persistKnowledgeWorkspaceNow === 'function') {
      persistKnowledgeWorkspaceNow().catch(() => {});
    }
    if (typeof flushPendingPersists === 'function') {
      flushPendingPersists().catch(() => {});
    }
    if (typeof isManualCloudSyncOnly === 'function' && isManualCloudSyncOnly()) return;
    if (cloudSaveTimer) {
      clearTimeout(cloudSaveTimer);
      saveCloudBackup({ silent: true });
    }
  });
  window.addEventListener('pagehide', () => {
    flushKnowledgeNoteOnPageHide();
  });
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'hidden') {
      flushKnowledgeNoteOnPageHide();
    }
    if (typeof isManualCloudSyncOnly === 'function' && isManualCloudSyncOnly()) return;
    if (document.visibilityState === 'visible' && typeof scheduleForegroundCloudWakeCheck === 'function') {
      scheduleForegroundCloudWakeCheck();
    }
    if (document.visibilityState === 'hidden' && cloudSaveTimer) {
      clearTimeout(cloudSaveTimer);
      saveCloudBackup({ silent: true });
    }
  });
  window.addEventListener('focus', () => {
    if (typeof isManualCloudSyncOnly === 'function' && isManualCloudSyncOnly()) return;
    if (typeof scheduleForegroundCloudWakeCheck === 'function') {
      scheduleForegroundCloudWakeCheck();
    }
  });
  setInterval(() => {
    if (typeof isManualCloudSyncOnly === 'function' && isManualCloudSyncOnly()) return;
    if (document.visibilityState !== 'visible') return;
    if (typeof scheduleForegroundCloudWakeCheck === 'function') {
      scheduleForegroundCloudWakeCheck();
    }
  }, 3 * 60 * 1000);
  } catch (error) {
    console.error('[bootstrap] startup failed', error);
  }
})();
