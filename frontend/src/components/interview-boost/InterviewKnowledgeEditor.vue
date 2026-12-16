<script setup lang="ts">
import { nextTick, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import Vditor from 'vditor'
import 'vditor/dist/index.css'

const props = defineProps<{
  modelValue: string
  nodeTitle: string
}>()

const emit = defineEmits<{
  (e: 'update:modelValue', value: string): void
  (e: 'blur'): void
}>()

const root = ref<HTMLDivElement>()
const vditorInst = shallowRef<Vditor | null>(null)
let suppressInput = false

function normalizeMd(v: string): string {
  return v.replace(/\r\n/g, '\n')
}

function measureHeight(): number {
  const h = typeof window !== 'undefined' ? window.innerHeight : 800
  return Math.min(Math.max(h - 280, 420), 1000)
}

// 内嵌面板里 Vditor 全屏会盖住页面导航且退出按钮点不到，统一禁用
function escapeFullscreen() {
  document.querySelectorAll('.vditor.vditor--fullscreen').forEach((node) => {
    const el = node as HTMLElement
    el.classList.remove('vditor--fullscreen')
    el.style.zIndex = ''
  })
  // Vditor 自身的 ESC 处理可能先摘掉全屏 class，导致上面的循环不执行；
  // 无论有没有残留全屏节点，都必须无条件解锁 body 滚动，否则整页滚不动。
  document.body.style.overflow = ''
  document.documentElement.style.overflow = ''
}

function attachVditor(value: string) {
  const el = root.value!
  el.innerHTML = ''
  escapeFullscreen()
  let vd: Vditor
  vd = new Vditor(el, {
    value,
    lang: 'zh_CN',
    placeholder: `在此整理「${props.nodeTitle}」的知识点……支持标题、表格、[toc] 目录、列表、代码块。`,
    height: measureHeight(),
    minHeight: 420,
    theme: 'classic',
    icon: 'ant',
    mode: 'ir',
    outline: { enable: true, position: 'right' },
    cache: { enable: false },
    toolbarConfig: { pin: false, hide: false },
    preview: { markdown: { toc: true, gfmAutoLink: true }, theme: { current: 'light' } },
    toolbar: [
      'headings', 'bold', 'italic', 'strike', '|',
      'list', 'ordered-list', 'check', 'outdent', 'indent', '|',
      'quote', 'line', 'code', 'inline-code', '|',
      'table', 'link', '|',
      'undo', 'redo', '|',
      'outline', 'edit-mode', '|',
      { name: 'more', toolbar: ['both', 'code-theme', 'content-theme', 'export', 'preview', 'info'] },
    ],
    input(md: string) {
      if (suppressInput) return
      emit('update:modelValue', md)
    },
    blur() {
      emit('blur')
    },
  })
  vditorInst.value = vd
}

function setEditorValue(next: string) {
  const vd = vditorInst.value
  if (!vd) return
  const cur = normalizeMd(vd.getValue())
  const normalized = normalizeMd(next)
  if (normalized === cur) return
  suppressInput = true
  try {
    vd.setValue(normalized)
  } finally {
    suppressInput = false
  }
}

watch(() => props.modelValue, (next) => setEditorValue(next))

function onKeydown(e: KeyboardEvent) {
  if (e.key === 'Escape') {
    // 无条件兜底：即使 Vditor 已自行退出全屏，也要解锁可能被锁死的 body 滚动
    escapeFullscreen()
  }
}

onMounted(async () => {
  await nextTick()
  if (!root.value) return
  attachVditor(props.modelValue)
  window.addEventListener('keydown', onKeydown)
})

onBeforeUnmount(() => {
  window.removeEventListener('keydown', onKeydown)
  const vd = vditorInst.value
  if (vd) {
    vd.destroy()
    vditorInst.value = null
  }
  escapeFullscreen()
})
</script>

<template>
  <div class="ik-wrap">
    <div ref="root" class="ik-vditor" />
  </div>
</template>

<style scoped>
.ik-wrap { width: 100%; max-width: 100%; min-width: 0; overflow: hidden; }
.ik-vditor { width: 100%; min-width: 0; }
.ik-vditor :deep(.vditor) { width: 100% !important; max-width: 100%; box-sizing: border-box; border-radius: 8px; border-color: #e5e7eb; }
.ik-vditor :deep(.vditor-toolbar) { max-width: 100%; flex-wrap: wrap; }
.ik-vditor :deep(.vditor-outline) { flex-shrink: 0; width: clamp(190px, 16vw, 230px); box-sizing: border-box; }
.ik-vditor :deep(.vditor-reset) { font-size: 15px; line-height: 1.75; }
.ik-vditor :deep(.vditor-ir pre.vditor-reset),
.ik-vditor :deep(.vditor-preview > .vditor-reset) { overflow-x: auto; max-width: 100%; box-sizing: border-box; }
.ik-vditor :deep(.vditor-content table) { display: block; max-width: 100%; overflow-x: auto; border-collapse: collapse; }
.ik-vditor :deep(.vditor-content pre),
.ik-vditor :deep(.vditor-content .hljs) { overflow-x: auto; max-width: 100%; }
.ik-vditor :deep(.vditor-content a) { overflow-wrap: anywhere; }
</style>
