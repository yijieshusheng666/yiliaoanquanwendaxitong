<template>
  <div class="pdf-viewer">
    <div class="pdf-toolbar">
      <div class="page-nav">
        <button type="button" :disabled="pageCount <= 1 || currentPage <= 1" @click="goPage(currentPage - 1)">
          上一页
        </button>
        <span class="page-indicator">第 {{ currentPage }} / {{ pageCount || '…' }} 页</span>
        <button
          type="button"
          :disabled="pageCount <= 1 || currentPage >= pageCount"
          @click="goPage(currentPage + 1)"
        >
          下一页
        </button>
      </div>
      <span v-if="highlightActive" class="loc-badge">已高亮证据原文</span>
      <span v-else class="loc-badge muted">未高亮</span>
    </div>

    <div ref="scrollEl" class="pdf-scroll">
      <div v-if="loading" class="pdf-state">正在加载 PDF 原文…</div>
      <div v-else-if="error" class="pdf-state error">{{ error }}</div>
      <div
        v-show="!loading && !error"
        class="pdf-stage"
        :style="{ width: `${stageWidth}px`, height: `${stageHeight}px` }"
      >
        <canvas ref="canvasRef" class="pdf-canvas"></canvas>
        <div v-if="highlightActive" class="pdf-overlay" aria-hidden="true">
          <div
            v-for="(box, i) in pageBoxes"
            :key="`${box.page}-${i}-${box.x}-${box.y}`"
            class="pdf-highlight"
            :style="boxStyle(box)"
          ></div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import * as pdfjsLib from 'pdfjs-dist'
// 让 Vite 输出独立的 .js worker，避免部署环境将原始 .mjs 作为二进制文件返回。
import pdfWorkerUrl from 'pdfjs-dist/build/pdf.worker.min.mjs?worker&url'
import type { PDFDocumentLoadingTask, PDFDocumentProxy, RenderTask } from 'pdfjs-dist'
import type { EvidenceBoundingBox } from '@/types/evidence'
import { revealHighlights } from '@/utils/revealHighlights'

pdfjsLib.GlobalWorkerOptions.workerSrc = pdfWorkerUrl

const props = withDefaults(
  defineProps<{
    url: string
    pageNumber?: number | null
    boxes?: EvidenceBoundingBox[]
    locationAvailable?: boolean
    zoom?: number
  }>(),
  { pageNumber: null, boxes: () => [], locationAvailable: true, zoom: 1 },
)

const emit = defineEmits<{
  (e: 'loaded', info: { numPages: number }): void
  (e: 'error', message: string): void
}>()

const scrollEl = ref<HTMLElement>()
const canvasRef = ref<HTMLCanvasElement>()
const loading = ref(true)
const error = ref('')
const pageCount = ref(0)
const currentPage = ref(1)
const stageWidth = ref(0)
const stageHeight = ref(0)
const pageWidth = ref(0)
const pageHeight = ref(0)
const renderedPage = ref<number | null>(null)

let pdfDoc: PDFDocumentProxy | null = null
let loadingTask: PDFDocumentLoadingTask | null = null
let renderTask: RenderTask | null = null
let resizeObserver: ResizeObserver | null = null
let resizeTimer: number | undefined
let disposed = false
let renderSeq = 0

const pageBoxes = computed(() =>
  props.boxes.filter((box) =>
    Number(box.page) === currentPage.value && box.width > 0 && box.height > 0,
  ),
)

const highlightActive = computed(
  () => !loading.value && !error.value && renderedPage.value === currentPage.value &&
    props.locationAvailable && pageBoxes.value.length > 0,
)

function boxStyle(box: EvidenceBoundingBox) {
  // 后端按可见页面左上角给出坐标。按比例映射到 CSS 页面，独立于画布像素密度。
  const width = box.page_width || pageWidth.value
  const height = box.page_height || pageHeight.value
  return {
    left: `${100 * box.x / width}%`,
    top: `${100 * box.y / height}%`,
    width: `${100 * box.width / width}%`,
    height: `${100 * box.height / height}%`,
  }
}

function clampPage(page: number) {
  if (!pageCount.value) return 1
  return Math.min(Math.max(1, page), pageCount.value)
}

function friendlyError(err: unknown): string {
  const e = err as { status?: number; message?: string; name?: string } | null
  const status = e?.status
  if (status === 401) return '需要有效的访问身份，请刷新页面后重试。'
  if (status === 404) return '原始说明书不存在，暂无法打开原文。'
  if (status === 409) return '暂无法精准定位原文：说明书文件已更新或被替换，与生成答案时的版本不一致。'
  if (e?.name === 'PasswordException') return '该 PDF 已加密，暂无法展示原文。'
  return 'PDF 原文加载失败，请稍后重试或下载原始文档核对。'
}

function cancelRender() {
  if (renderTask) {
    try {
      renderTask.cancel()
    } catch {
      /* ignore */
    }
    renderTask = null
  }
}

function cleanupDocument() {
  renderSeq += 1
  renderedPage.value = null
  cancelRender()
  pdfDoc = null
  if (loadingTask) {
    try {
      void loadingTask.destroy()
    } catch {
      /* ignore */
    }
    loadingTask = null
  }
}

async function renderCurrentPage() {
  const canvas = canvasRef.value
  const container = scrollEl.value
  const doc = pdfDoc
  if (!canvas || !container || !doc) return
  const seq = ++renderSeq
  renderedPage.value = null
  cancelRender()
  try {
    const page = await doc.getPage(currentPage.value)
    if (seq !== renderSeq || disposed) return
    const baseViewport = page.getViewport({ scale: 1 })
    const availableWidth = Math.max(220, container.clientWidth - 24)
    const fitScale = Math.min(1.35, Math.max(0.45, availableWidth / baseViewport.width))
    const scale = fitScale * Math.max(0.5, Math.min(2.6, props.zoom || 1))
    const viewport = page.getViewport({ scale })
    // 窄侧栏下小字号需要足够的采样像素；画布和高亮层共享同一 CSS 尺寸。
    const dpr = Math.max(2, window.devicePixelRatio || 1)
    canvas.width = Math.max(1, Math.round(viewport.width * dpr))
    canvas.height = Math.max(1, Math.round(viewport.height * dpr))
    stageWidth.value = viewport.width
    stageHeight.value = viewport.height
    pageWidth.value = baseViewport.width
    pageHeight.value = baseViewport.height
    const ctx = canvas.getContext('2d')
    if (!ctx) throw new Error('canvas context unavailable')
    const task = page.render({
      canvasContext: ctx,
      viewport,
      transform: [canvas.width / viewport.width, 0, 0, canvas.height / viewport.height, 0, 0],
    })
    renderTask = task
    await task.promise
    if (seq !== renderSeq || disposed) return
    renderTask = null
    renderedPage.value = currentPage.value
    await nextTick()
    if (seq === renderSeq && !disposed) scrollHighlightIntoView()
  } catch (err) {
    const name = (err as { name?: string } | null)?.name
    if (name === 'RenderingCancelledException') return
    if (seq === renderSeq && !disposed) {
      error.value = friendlyError(err)
      emit('error', error.value)
    }
  }
}

function scrollHighlightIntoView() {
  if (scrollEl.value) revealHighlights(scrollEl.value, '.pdf-highlight')
}

function goPage(page: number) {
  const target = clampPage(page)
  if (target === currentPage.value) return
  currentPage.value = target
  void renderCurrentPage()
}

async function loadDocument() {
  cleanupDocument()
  loading.value = true
  error.value = ''
  pageCount.value = 0
  pdfDoc = null
  if (!props.url) {
    loading.value = false
    error.value = '缺少原始文档地址。'
    return
  }
  let task: PDFDocumentLoadingTask | null = null
  try {
    task = pdfjsLib.getDocument({ url: props.url, withCredentials: true })
    loadingTask = task
    const doc = await task.promise
    if (disposed || task !== loadingTask) return
    pdfDoc = doc
    pageCount.value = doc.numPages
    currentPage.value = clampPage(props.pageNumber || 1)
    loading.value = false
    emit('loaded', { numPages: doc.numPages })
    await nextTick()
    await renderCurrentPage()
  } catch (err) {
    if (disposed || task !== loadingTask) return
    loading.value = false
    error.value = friendlyError(err)
    emit('error', error.value)
  }
}

watch(
  () => props.url,
  () => {
    void loadDocument()
  },
)

watch(
  () => props.zoom,
  () => {
    if (pdfDoc) void renderCurrentPage()
  },
)

watch(
  [() => props.pageNumber, () => props.boxes, () => props.locationAvailable],
  () => {
    if (!pdfDoc) return
    if (props.pageNumber) goPage(props.pageNumber)
    if (renderedPage.value === currentPage.value) nextTick(scrollHighlightIntoView)
  },
)

onMounted(() => {
  void loadDocument()
  if (typeof ResizeObserver !== 'undefined' && scrollEl.value) {
    resizeObserver = new ResizeObserver(() => {
      window.clearTimeout(resizeTimer)
      resizeTimer = window.setTimeout(() => {
        if (pdfDoc) void renderCurrentPage()
      }, 120)
    })
    resizeObserver.observe(scrollEl.value)
  }
})

onBeforeUnmount(() => {
  disposed = true
  window.clearTimeout(resizeTimer)
  resizeObserver?.disconnect()
  resizeObserver = null
  cleanupDocument()
})
</script>

<style scoped>
.pdf-viewer {
  display: flex;
  flex-direction: column;
  min-height: 0;
  height: 100%;
}

.pdf-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-2);
  padding: 6px 10px;
  border-bottom: 1px solid var(--line);
  background: var(--canvas-2);
  flex-shrink: 0;
}

.page-nav {
  display: flex;
  align-items: center;
  gap: 6px;
}

.page-nav button {
  height: 24px;
  padding: 0 8px;
  border: 1px solid var(--line);
  border-radius: var(--radius-4);
  background: var(--surface);
  color: var(--ink-2);
  font-size: var(--text-11);
  cursor: pointer;
}

.page-nav button:hover:not(:disabled) {
  border-color: var(--line-strong);
  color: var(--ink);
}

.page-nav button:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}

.page-indicator {
  font-size: var(--text-11);
  color: var(--ink-2);
  font-variant-numeric: tabular-nums;
}

.loc-badge {
  padding: 1px 6px;
  border-radius: var(--radius-full);
  background: var(--ok-soft);
  border: 1px solid var(--ok-line);
  color: var(--ok);
  font-size: 10px;
  line-height: 16px;
}

.loc-badge.muted {
  background: var(--surface-2);
  border-color: var(--line);
  color: var(--ink-3);
}

.pdf-scroll {
  flex: 1;
  min-height: 0;
  overflow: auto;
  padding: 12px;
  background: #ecece7;
  display: flex;
  align-items: flex-start;
}

.pdf-stage,
.pdf-state {
  /* 仅在有余量时居中，溢出时让页首始终可滚动到达。 */
  margin-inline: auto;
}

.pdf-state {
  padding: var(--space-8) var(--space-4);
  font-size: var(--text-12);
  color: var(--ink-3);
  text-align: center;
  line-height: 1.7;
}

.pdf-state.error {
  color: var(--danger);
  max-width: 360px;
}

.pdf-stage {
  position: relative;
  flex-shrink: 0;
  background: #fff;
  box-shadow: 0 2px 10px rgba(26, 26, 26, 0.12);
}

.pdf-canvas {
  display: block;
  width: 100%;
  height: 100%;
}

.pdf-overlay {
  position: absolute;
  inset: 0;
  pointer-events: none;
}

.pdf-highlight {
  position: absolute;
  background: rgba(255, 218, 70, 0.55);
  border-radius: 1px;
  mix-blend-mode: multiply;
}
</style>
