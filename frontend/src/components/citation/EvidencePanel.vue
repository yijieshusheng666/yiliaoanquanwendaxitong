<template>
  <aside class="evidence-panel" aria-label="引用证据与原文定位">
    <header class="panel-head">
      <div class="panel-title-wrap">
        <p class="panel-title">引用证据</p>
        <p class="panel-sub">{{ sources.length }} 条证据 · 专业模式原文核验</p>
      </div>
      <div class="panel-actions">
        <button
          type="button"
          class="nav-btn"
          :disabled="prevNumber === null"
          @click="goTo(prevNumber)"
        >
          上一条
        </button>
        <button
          type="button"
          class="nav-btn"
          :disabled="nextNumber === null"
          @click="goTo(nextNumber)"
        >
          下一条
        </button>
        <button type="button" class="close-btn" aria-label="关闭证据面板" @click="emit('close')">
          <svg width="14" height="14" viewBox="0 0 14 14" fill="none" aria-hidden="true">
            <path
              d="M3 3l8 8M11 3l-8 8"
              stroke="currentColor"
              stroke-width="1.5"
              stroke-linecap="round"
            />
          </svg>
        </button>
      </div>
    </header>

    <div class="panel-body">
      <CitationList
        :sources="sources"
        :citations="citations"
        :active-number="activeNumber"
        @select="emit('select', $event)"
      />

      <section class="reader-pane" aria-label="原文阅读器">
        <template v-if="!activeSource">
          <div class="reader-state">
            <p class="state-title">该引用未对应任何证据</p>
            <p class="state-text">
              引用编号 [{{ activeNumber ?? '-' }}] 超出了当前回答的证据范围，或属于引用校验失败项。
              系统不会为无效引用伪造原文位置，请谨慎采信该结论。
            </p>
          </div>
        </template>

        <template v-else>
          <div class="reader-head">
            <div class="doc-line">
              <span class="doc-tag">{{ formatTag }}</span>
              <div class="doc-info">
                <p class="doc-name" :title="docName">{{ docName }}</p>
                <p class="doc-meta">
                  {{ formatLabel }}
                  <template v-if="versionLabel"> · 版本 {{ versionLabel }}</template>
                </p>
              </div>
            </div>
            <span class="loc-status" :class="`is-${locationTone}`">{{ locationStatusText }}</span>
          </div>

          <div v-if="hasDocument" class="reader-tools">
            <div class="zoom-tools">
              <button
                type="button"
                aria-label="缩小"
                :disabled="zoom <= 0.6"
                @click="changeZoom(-0.15)"
              >
                −
              </button>
              <span class="zoom-value">{{ Math.round(zoom * 100) }}%</span>
              <button
                type="button"
                aria-label="放大"
                :disabled="zoom >= 2.4"
                @click="changeZoom(0.15)"
              >
                ＋
              </button>
            </div>
            <a
              v-if="canDownload"
              class="download-btn"
              :href="downloadUrl"
              :download="docName"
              title="下载生成答案时使用的原始说明书"
            >
              下载原始说明书
            </a>
          </div>

          <div v-if="detailError" class="honest-banner is-danger">{{ detailError }}</div>
          <div v-else-if="locationWarning" class="honest-banner is-warn">{{ locationWarning }}</div>

          <div class="reader-body">
            <div v-if="loading" class="reader-state">
              <p class="state-text">正在校验文档版本并加载原文…</p>
            </div>

            <div v-else-if="!hasDocument" class="reader-state align-left">
              <p class="fallback-title">
                {{ activeSource.section ? `【${activeSource.section}】` : '证据内容' }}
              </p>
              <p class="fallback-text">{{ activeSource.content || activeSource.text }}</p>
              <p class="fallback-note">
                {{
                  activeSource.source_type === 'ddi_database'
                    ? '该证据来自结构化药物相互作用数据库，没有对应的原文说明书文档。'
                    : '该证据未关联可定位的原文文档，以上为生成答案时记录的来源片段，暂无法展示原文。'
                }}
              </p>
            </div>

            <div v-else-if="detailError" class="reader-state align-left">
              <p class="fallback-title">证据片段（原文暂不可用）</p>
              <p class="fallback-text">{{ activeSource.content || activeSource.text }}</p>
              <p class="fallback-note">
                为保证医疗安全，系统不会在原文版本不一致或无法校验时展示高亮定位。
              </p>
            </div>

            <PdfViewer
              v-else-if="docFormat === 'pdf' && detail"
              :key="`pdf-${detail.document.id}`"
              :url="downloadUrl"
              :page-number="detail.location.page_number"
              :boxes="detail.location.bounding_boxes"
              :location-available="detail.location_available"
              :zoom="zoom"
              @error="pdfFailed = true"
            />

            <TextReader
              v-else-if="docFormat === 'txt' && textContent"
              :content="textContent.content"
              :start-offset="detail?.location.start_offset"
              :end-offset="detail?.location.end_offset"
              :zoom="zoom"
              :available="!!detail?.location_available"
            />

            <div v-else class="reader-state">
              <p class="state-text">
                暂不支持该文档格式（{{ docFormat || '未知' }}）的原文预览，请下载原始文档核对。
              </p>
            </div>
          </div>

          <div v-if="detail" class="reader-quote">
            <p class="quote-title">
              {{ detail.section_title || activeSource.section || '证据原文' }}
            </p>
            <p class="quote-text">{{ detail.content || activeSource.content || activeSource.text }}</p>
          </div>
        </template>
      </section>
    </div>
  </aside>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import CitationList from './CitationList.vue'
import PdfViewer from '@/components/document/PdfViewer.vue'
import TextReader from '@/components/document/TextReader.vue'
import { documentFileUrl, getDocumentContent, getEvidence } from '@/api/evidence'
import type { AnswerCitation, DocumentContentPayload, EvidenceDetail } from '@/types/evidence'
import type { Source } from '@/types'

const props = defineProps<{
  sources: Source[]
  citations?: AnswerCitation[]
  activeNumber: number | null
}>()

const emit = defineEmits<{
  (e: 'close'): void
  (e: 'select', number: number): void
}>()

const zoom = ref(1)
const detail = ref<EvidenceDetail | null>(null)
const detailError = ref('')
const pdfFailed = ref(false)
const textContent = ref<DocumentContentPayload | null>(null)
const loading = ref(false)

const docContentCache = new Map<string, DocumentContentPayload>()
let loadSeq = 0

const activeSource = computed<Source | undefined>(() => {
  if (!props.activeNumber || props.activeNumber < 1) return undefined
  return props.sources[props.activeNumber - 1]
})

const prevNumber = computed(() =>
  props.activeNumber && props.activeNumber > 1 ? props.activeNumber - 1 : null,
)
const nextNumber = computed(() =>
  props.activeNumber && props.activeNumber < props.sources.length
    ? props.activeNumber + 1
    : null,
)

const hasDocument = computed(() => {
  const s = activeSource.value
  if (!s) return false
  if (s.source_type === 'ddi_database') return false
  return !!(s.document_id && s.document_format)
})

const docFormat = computed(
  () => detail.value?.document.format || activeSource.value?.document_format || '',
)
const docId = computed(
  () => detail.value?.document.id || activeSource.value?.document_id || '',
)
const docName = computed(() => {
  if (detail.value?.document.name) return detail.value.document.name
  const s = activeSource.value
  if (!s) return ''
  return s.document_name || s.title || `${s.drug || '未知药品'}说明书`
})
const formatTag = computed(() => {
  if (docFormat.value === 'pdf') return 'PDF'
  if (docFormat.value === 'txt') return 'TXT'
  if (activeSource.value?.source_type === 'ddi_database') return 'DDI'
  return 'DOC'
})
const formatLabel = computed(() => {
  if (docFormat.value === 'pdf') return 'PDF 原文阅读器'
  if (docFormat.value === 'txt') return 'TXT 原文阅读器'
  if (activeSource.value?.source_type === 'ddi_database') return '结构化药物相互作用数据库'
  return '证据详情'
})
const versionLabel = computed(() => {
  const v = detail.value?.document.version || activeSource.value?.document_version || ''
  if (!v) return ''
  return String(v).length > 22 ? `${String(v).slice(0, 22)}…` : String(v)
})
const downloadUrl = computed(() => docId.value
  ? documentFileUrl(docId.value, detail.value?.document.hash || activeSource.value?.document_hash)
  : '',
)
const canDownload = computed(
  () => !!downloadUrl.value && hasDocument.value && !detailError.value,
)

const locationTone = computed<'ok' | 'warn' | 'muted'>(() => {
  if (!activeSource.value) return 'muted'
  if (detailError.value || pdfFailed.value) return 'warn'
  if (!hasDocument.value) return 'muted'
  if (loading.value) return 'muted'
  if (detail.value?.location_available) return 'ok'
  return 'warn'
})

const locationStatusText = computed(() => {
  const s = activeSource.value
  if (!s) return ''
  if (s.source_type === 'ddi_database' || (!hasDocument.value && !loading.value && !detail.value)) {
    return s.source_type === 'ddi_database' ? '无原文文档' : '无定位信息'
  }
  if (detailError.value) return '无法定位'
  if (pdfFailed.value) return '原文加载失败'
  if (loading.value) return '校验中…'
  const d = detail.value
  if (!d) return s.location_available ? '已记录位置' : '暂无法精准定位'
  if (!d.location_available) return '暂无法精准定位原文'
  const loc = d.location
  if (d.document.format === 'pdf' && loc.page_number) {
    return `定位成功 · 第 ${loc.page_number} 页`
  }
  if (loc.line_start) {
    const range =
      loc.line_end && loc.line_end !== loc.line_start
        ? `第 ${loc.line_start}–${loc.line_end} 行`
        : `第 ${loc.line_start} 行`
    return `定位成功 · ${range}`
  }
  return '定位成功'
})

const locationWarning = computed(() => {
  const d = detail.value
  if (!d || d.location_available || !hasDocument.value) return ''
  const loc = d.location
  const target = []
  if (loc.page_number) target.push(`请查看第 ${loc.page_number} 页`)
  if (loc.line_start) {
    target.push(
      loc.line_end && loc.line_end !== loc.line_start
        ? `请查看第 ${loc.line_start}–${loc.line_end} 行`
        : `请查看第 ${loc.line_start} 行`,
    )
  }
  const base = '暂无法精准定位原文'
  const tail = target.length ? `，${target.join('或')}` : ''
  return `${base}${tail}。高亮定位不可用，请核对下方原文或下载原始说明书。`
})

function changeZoom(delta: number) {
  zoom.value = Math.min(2.4, Math.max(0.6, Number((zoom.value + delta).toFixed(2))))
}

function goTo(n: number | null) {
  if (n !== null) emit('select', n)
}

function errorText(e: unknown): { status?: number; message: string } {
  const err = e as { status?: number; message?: string } | null
  return { status: err?.status, message: err?.message || '' }
}

async function loadActive() {
  const seq = ++loadSeq
  const source = activeSource.value
  detail.value = null
  detailError.value = ''
  pdfFailed.value = false
  textContent.value = null
  loading.value = false
  zoom.value = 1
  if (!source) return

  if (!hasDocument.value) return
  const evidenceId = source.evidence_id
  if (!evidenceId) {
    detailError.value = '该来源缺少证据标识，暂无法校验原文版本与定位信息。'
    return
  }

  loading.value = true
  try {
    // 携带生成答案时记录的文档哈希，服务端校验版本一致性（避免历史答案指向新版同名文件）
    const res = await getEvidence(evidenceId, source.document_hash || undefined)
    if (seq !== loadSeq) return
    if (source.document_id && res.document.id !== source.document_id) {
      detailError.value = '证据归属文档校验失败，暂无法展示原文。'
      return
    }
    if (source.document_hash && res.document.hash && source.document_hash !== res.document.hash) {
      detailError.value =
        '暂无法精准定位原文：说明书版本已更新，与生成答案时使用的版本不一致。' +
        '系统不会把新版本说明书当作当时引用的原文展示。'
      return
    }
    detail.value = res
    if (res.document.format !== 'pdf') {
      const cached = docContentCache.get(res.document.id)
      if (cached && res.document.hash && cached.document.hash === res.document.hash) {
        textContent.value = cached
      } else {
        const payload = await getDocumentContent(res.document.id, res.document.hash)
        if (seq !== loadSeq) return
        docContentCache.set(res.document.id, payload)
        textContent.value = payload
      }
    }
  } catch (e) {
    if (seq !== loadSeq) return
    const { status, message } = errorText(e)
    if (status === 409) {
      detailError.value =
        `暂无法精准定位原文：${message || '说明书文件已更新或被替换'}。` +
        '请下载或向管理员索取生成答案时使用的说明书版本。'
    } else if (status === 404) {
      detailError.value = '证据或原文文档不存在，暂无法查看原文。'
    } else if (status === 401) {
      detailError.value = '需要有效的访问身份，请刷新页面后重试。'
    } else {
      detailError.value = message || '原文加载失败，请稍后重试。'
    }
  } finally {
    if (seq === loadSeq) loading.value = false
  }
}

const activeKey = computed(() => {
  const s = activeSource.value
  if (!s) return `none:${props.activeNumber}`
  return [
    props.activeNumber,
    s.evidence_id || '',
    s.document_id || '',
    s.document_hash || '',
    s.source_type || '',
    s.section || '',
  ].join('|')
})

watch(activeKey, () => void loadActive(), { immediate: true })
</script>

<style scoped>
.evidence-panel {
  display: flex;
  flex-direction: column;
  height: 100vh;
  width: clamp(480px, 42vw, 720px);
  flex-shrink: 0;
  min-width: 0;
  background: var(--surface);
  border-left: 1px solid var(--line);
  box-shadow: -8px 0 24px rgba(26, 26, 26, 0.04);
}

.panel-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-3);
  height: var(--size-64);
  padding: 0 var(--space-4);
  border-bottom: 1px solid var(--line);
  flex-shrink: 0;
}

.panel-title {
  font-size: var(--text-15);
  font-weight: 600;
  color: var(--ink);
  line-height: 1.3;
}

.panel-sub {
  margin-top: 2px;
  font-size: var(--text-11);
  color: var(--ink-4);
}

.panel-actions {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
}

.nav-btn {
  height: 26px;
  padding: 0 8px;
  border: 1px solid var(--line);
  border-radius: var(--radius-4);
  background: var(--surface);
  color: var(--ink-2);
  font-size: var(--text-11);
  cursor: pointer;
}

.nav-btn:hover:not(:disabled) {
  border-color: var(--line-strong);
  color: var(--ink);
}

.nav-btn:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}

.close-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  padding: 0;
  border: 0;
  border-radius: var(--radius-6);
  background: transparent;
  color: var(--ink-2);
  cursor: pointer;
}

.close-btn:hover {
  background: var(--surface-2);
  color: var(--ink);
}

.panel-body {
  flex: 1;
  min-height: 0;
  display: grid;
  grid-template-columns: 224px minmax(0, 1fr);
}

.reader-pane {
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
  background: var(--surface);
}

.reader-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--space-2);
  padding: 10px 12px;
  border-bottom: 1px solid var(--line);
  flex-shrink: 0;
}

.doc-line {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.doc-tag {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 30px;
  height: 30px;
  flex-shrink: 0;
  border-radius: var(--radius-6);
  background: var(--accent-soft);
  border: 1px solid var(--accent-line);
  color: var(--accent-hover);
  font-family: var(--font-mono);
  font-size: 9px;
  font-weight: 700;
  letter-spacing: 0.02em;
}

.doc-info {
  min-width: 0;
}

.doc-name {
  font-size: var(--text-13);
  font-weight: 600;
  color: var(--ink);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.doc-meta {
  margin-top: 2px;
  font-size: 10px;
  color: var(--ink-4);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.loc-status {
  flex-shrink: 0;
  padding: 1px 7px;
  border-radius: var(--radius-full);
  border: 1px solid var(--line);
  background: var(--surface-2);
  color: var(--ink-3);
  font-size: 10px;
  line-height: 17px;
  white-space: nowrap;
}

.loc-status.is-ok {
  border-color: var(--ok-line);
  background: var(--ok-soft);
  color: var(--ok);
}

.loc-status.is-warn {
  border-color: var(--warn-line);
  background: var(--warn-soft);
  color: var(--warn);
}

.reader-tools {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-2);
  padding: 5px 12px;
  border-bottom: 1px solid var(--line);
  background: var(--canvas-2);
  flex-shrink: 0;
}

.zoom-tools {
  display: flex;
  align-items: center;
  gap: 4px;
}

.zoom-tools button {
  width: 24px;
  height: 24px;
  padding: 0;
  border: 1px solid var(--line);
  border-radius: var(--radius-4);
  background: var(--surface);
  color: var(--ink-2);
  font-size: var(--text-13);
  line-height: 1;
  cursor: pointer;
}

.zoom-tools button:hover:not(:disabled) {
  border-color: var(--line-strong);
  color: var(--ink);
}

.zoom-tools button:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}

.zoom-value {
  min-width: 40px;
  text-align: center;
  font-size: var(--text-11);
  color: var(--ink-2);
  font-variant-numeric: tabular-nums;
}

.download-btn {
  font-size: var(--text-11);
  color: var(--accent-hover);
  text-decoration: none;
  white-space: nowrap;
}

.download-btn:hover {
  text-decoration: underline;
}

.honest-banner {
  flex-shrink: 0;
  padding: 7px 12px;
  font-size: var(--text-12);
  line-height: 1.65;
  border-bottom: 1px solid var(--line);
}

.honest-banner.is-warn {
  background: var(--warn-soft);
  border-color: var(--warn-line);
  color: var(--warn);
}

.honest-banner.is-danger {
  background: var(--danger-soft);
  border-color: var(--danger-line);
  color: var(--danger);
}

.reader-body {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.reader-body > :deep(.pdf-viewer),
.reader-body > :deep(.text-reader-wrap) {
  flex: 1;
  min-height: 0;
}

.reader-state {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
  justify-content: center;
  align-items: center;
  padding: var(--space-6);
  text-align: center;
  overflow: auto;
}

.reader-state.align-left {
  justify-content: flex-start;
  align-items: flex-start;
  text-align: left;
  gap: 8px;
}

.state-title {
  font-size: var(--text-14);
  font-weight: 600;
  color: var(--ink);
}

.state-text {
  max-width: 320px;
  margin-top: 6px;
  font-size: var(--text-12);
  line-height: 1.75;
  color: var(--ink-3);
}

.fallback-title {
  font-size: var(--text-12);
  font-weight: 600;
  color: var(--ink-2);
}

.fallback-text {
  font-size: var(--text-13);
  line-height: 1.85;
  color: var(--ink);
  white-space: pre-wrap;
  word-break: break-word;
}

.fallback-note {
  margin-top: 4px;
  font-size: var(--text-11);
  line-height: 1.7;
  color: var(--ink-4);
}

.reader-quote {
  flex-shrink: 0;
  max-height: 92px;
  overflow-y: auto;
  padding: 8px 12px;
  border-top: 1px solid var(--line);
  background: var(--canvas-2);
}

.quote-title {
  font-size: var(--text-11);
  font-weight: 600;
  color: var(--ink-2);
}

.quote-text {
  margin-top: 2px;
  font-size: var(--text-11);
  line-height: 1.65;
  color: var(--ink-3);
  word-break: break-word;
}

@media (max-width: 1180px) {
  .evidence-panel {
    position: fixed;
    top: 0;
    right: 0;
    bottom: 0;
    z-index: 40;
    width: min(680px, 100vw);
    box-shadow: -16px 0 48px rgba(26, 26, 26, 0.16);
  }
}

@media (max-width: 900px) {
  .panel-body {
    grid-template-columns: minmax(0, 1fr);
    grid-template-rows: auto minmax(0, 1fr);
  }

  .evidence-panel {
    width: 100vw;
  }

  .reader-head {
    flex-direction: column;
    align-items: stretch;
  }

  .loc-status {
    align-self: flex-start;
  }
}
</style>
