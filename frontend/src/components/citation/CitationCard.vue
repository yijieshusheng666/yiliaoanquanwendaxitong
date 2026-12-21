<template>
  <button
    type="button"
    class="citation-card"
    :class="{ active }"
    :aria-pressed="active"
    @click="emit('select')"
  >
    <span class="card-top">
      <span class="card-index">[{{ number }}]</span>
      <span class="card-title">{{ title }}</span>
      <span class="card-level" :class="`level-${level.key}`">{{ level.label }}</span>
    </span>

    <span v-if="locationText" class="card-loc">
      <span v-if="source.section" class="loc-section">{{ source.section }}</span>
      <span v-if="locationText" class="loc-detail">{{ locationText }}</span>
    </span>

    <span class="card-snippet">{{ snippet }}</span>

    <span class="card-foot">
      <span v-if="versionText" class="card-version">{{ versionText }}</span>
      <span v-if="citation && !citation.verified && citation.reason" class="card-reason">
        {{ citation.reason }}
      </span>
      <span class="card-action">{{ actionLabel }}</span>
    </span>

    <span v-if="citation && !citation.verified" class="card-warn">
      该引用未通过核验，请核对原文后再采信。
    </span>
  </button>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import type { AnswerCitation } from '@/types/evidence'
import type { Source } from '@/types'

const props = defineProps<{
  source: Source
  number: number
  citation?: AnswerCitation
  active?: boolean
}>()

const emit = defineEmits<{ (e: 'select'): void }>()

const title = computed(() => {
  if (props.source.source_type === 'ddi_database') return '药物相互作用数据库'
  return props.source.title || `${props.source.drug || '未知药品'}说明书`
})

const level = computed<{ key: 'direct' | 'supplementary' | 'indirect' | 'none'; label: string }>(() => {
  const cit = props.citation
  if (cit) {
    if (cit.verified) return { key: 'direct', label: '直接证据' }
    if (cit.status === 'invalid' || cit.evidence_level === 'none') {
      return { key: 'none', label: '无可靠证据' }
    }
    return { key: 'indirect', label: '间接证据' }
  }
  return { key: 'supplementary', label: '补充证据' }
})

const locationText = computed(() => {
  const s = props.source
  if (s.source_type === 'ddi_database') return ''
  if (s.document_format === 'pdf' && s.page_number) return `第 ${s.page_number} 页`
  if (s.line_start) {
    return s.line_end && s.line_end !== s.line_start
      ? `第 ${s.line_start}–${s.line_end} 行`
      : `第 ${s.line_start} 行`
  }
  if (s.document_format === 'txt' && s.location_available === false) return '暂无法定位'
  return ''
})

const snippet = computed(() => {
  const text = String(props.source.content || props.source.text || props.source.snippet || '')
    .replace(/\s+/g, ' ')
    .trim()
  return text.length > 150 ? `${text.slice(0, 150)}…` : text
})

const versionText = computed(() => {
  const v = props.source.document_version || props.source.version || ''
  if (!v) return ''
  return String(v).length > 18 ? `${String(v).slice(0, 18)}…` : String(v)
})

const actionLabel = computed(() => {
  const s = props.source
  if (s.source_type === 'ddi_database') return '查看证据'
  if (s.document_id && s.document_format) return s.location_available === false ? '查看证据' : '定位原文'
  return '查看证据'
})
</script>

<style scoped>
.citation-card {
  display: flex;
  flex-direction: column;
  align-items: stretch;
  gap: 5px;
  width: 100%;
  padding: 10px 11px;
  border: 1px solid var(--line);
  border-radius: var(--radius-8);
  background: var(--surface);
  text-align: left;
  cursor: pointer;
  font: inherit;
  color: inherit;
  transition: border-color var(--duration-2) var(--ease-out),
    background-color var(--duration-2) var(--ease-out);
}

.citation-card:hover {
  border-color: var(--line-strong);
  background: var(--canvas-2);
}

.citation-card.active {
  border-color: var(--accent);
  background: #fbfaff;
  box-shadow: 0 0 0 1px var(--accent-line);
}

.card-top {
  display: flex;
  align-items: flex-start;
  gap: 6px;
  min-width: 0;
}

.card-index {
  flex-shrink: 0;
  font-size: var(--text-12);
  font-weight: 600;
  color: var(--accent-hover);
}

.card-title {
  flex: 1;
  min-width: 0;
  font-size: var(--text-13);
  font-weight: 600;
  line-height: 1.4;
  color: var(--ink);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.card-level {
  flex-shrink: 0;
  padding: 1px 6px;
  border-radius: var(--radius-full);
  border: 1px solid var(--line);
  font-size: 10px;
  line-height: 16px;
  color: var(--ink-3);
  background: var(--surface-2);
}

.level-direct {
  color: var(--ok);
  border-color: var(--ok-line);
  background: var(--ok-soft);
}

.level-indirect {
  color: var(--warn);
  border-color: var(--warn-line);
  background: var(--warn-soft);
}

.level-none {
  color: var(--danger);
  border-color: var(--danger-line);
  background: var(--danger-soft);
}

.card-loc {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: var(--text-11);
  color: var(--ink-3);
}

.loc-section {
  max-width: 55%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--ink-2);
}

.loc-detail {
  flex-shrink: 0;
}

.card-snippet {
  font-size: var(--text-12);
  line-height: 1.65;
  color: var(--ink-2);
  display: -webkit-box;
  -webkit-line-clamp: 3;
  -webkit-box-orient: vertical;
  overflow: hidden;
  word-break: break-word;
}

.card-foot {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
  margin-top: 1px;
  font-size: 10px;
  color: var(--ink-4);
}

.card-version {
  flex-shrink: 0;
  font-family: var(--font-mono);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  max-width: 46%;
}

.card-reason {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--warn);
}

.card-action {
  margin-left: auto;
  flex-shrink: 0;
  color: var(--accent-hover);
  font-size: var(--text-11);
}

.card-warn {
  font-size: 10px;
  line-height: 1.5;
  color: var(--warn);
}
</style>
