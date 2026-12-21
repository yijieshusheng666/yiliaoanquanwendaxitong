<template>
  <template v-for="(seg, i) in segments" :key="i">
    <button
      v-if="seg.cite !== undefined"
      type="button"
      class="cite-ref"
      :class="[`is-${seg.status}`, { 'is-active': props.activeNumber === seg.cite }]"
      :title="seg.title"
      :aria-label="seg.title"
      @click="emit('open', seg.cite)"
    >
      [{{ seg.cite }}]
    </button>
    <template v-else>{{ seg.text }}</template>
  </template>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import type { AnswerCitation } from '@/types/evidence'
import type { Source } from '@/types'

type CiteStatus = 'verified' | 'unverified' | 'invalid' | 'unknown'

interface Segment {
  text?: string
  cite?: number
  status?: CiteStatus
  title?: string
}

const props = defineProps<{
  text: string
  sources?: Source[]
  citations?: AnswerCitation[]
  activeNumber?: number | null
}>()

const emit = defineEmits<{ (e: 'open', number: number): void }>()

const CITE_RE = /\[(\d+)\]/g

function sourceLabel(source?: Source) {
  if (!source) return '未知来源'
  const title = source.title || `${source.drug || '未知药品'}说明书`
  return source.section ? `${title} ·【${source.section}】` : title
}

function resolveCite(n: number): { status: CiteStatus; title: string } {
  const sources = props.sources || []
  const citations = (props.citations || []).filter((c) => c.number === n)
  const source = n >= 1 && n <= sources.length ? sources[n - 1] : undefined
  const verifiedCit = citations.find((c) => c.verified)
  const invalidCit = citations.find((c) => c.status === 'invalid')
  const unverifiedCit = citations.find((c) => !c.verified)

  if (!source) {
    return {
      status: 'invalid',
      title: invalidCit?.reason || `引用 [${n}] 没有对应的证据，未通过核验`,
    }
  }
  if (verifiedCit) {
    return { status: 'verified', title: `引用 [${n}] · ${sourceLabel(source)} · 已核验，点击查看原文` }
  }
  if (invalidCit) {
    return {
      status: 'invalid',
      title: `引用 [${n}] · ${invalidCit.reason || '未通过核验'}`,
    }
  }
  if (unverifiedCit) {
    return {
      status: 'unverified',
      title: `引用 [${n}] · ${sourceLabel(source)} · ${unverifiedCit.reason || '引用与来源尚未通过核验，请谨慎采信'}`,
    }
  }
  // 旧消息 / 无逐条引用元数据：仍可点击查看证据
  return { status: 'unknown', title: `引用 [${n}] · ${sourceLabel(source)} · 点击查看证据` }
}

const segments = computed<Segment[]>(() => {
  const text = props.text || ''
  const out: Segment[] = []
  let last = 0
  CITE_RE.lastIndex = 0
  let m: RegExpExecArray | null
  while ((m = CITE_RE.exec(text)) !== null) {
    if (m.index > last) out.push({ text: text.slice(last, m.index) })
    const n = Number(m[1])
    const info = resolveCite(n)
    out.push({ cite: n, status: info.status, title: info.title })
    last = m.index + m[0].length
  }
  if (last < text.length) out.push({ text: text.slice(last) })
  return out
})
</script>

<style scoped>
.cite-ref {
  display: inline;
  margin: 0 1px;
  padding: 1px 4px;
  border: 1px solid var(--accent-line);
  border-radius: var(--radius-4);
  background: var(--accent-soft);
  color: var(--accent-hover);
  font-family: inherit;
  font-size: 0.86em;
  font-weight: 600;
  line-height: 1.2;
  vertical-align: 1px;
  cursor: pointer;
  transition: background-color var(--duration-1) var(--ease-out),
    color var(--duration-1) var(--ease-out),
    border-color var(--duration-1) var(--ease-out);
}

.cite-ref:hover,
.cite-ref.is-active {
  background: var(--accent);
  border-color: var(--accent);
  color: #fff;
}

.cite-ref.is-unverified {
  background: var(--warn-soft);
  border-color: var(--warn-line);
  color: var(--warn);
}

.cite-ref.is-unverified:hover,
.cite-ref.is-unverified.is-active {
  background: var(--warn);
  border-color: var(--warn);
  color: #fff;
}

.cite-ref.is-invalid {
  background: var(--danger-soft);
  border-color: var(--danger-line);
  color: var(--danger);
  text-decoration: line-through;
}

.cite-ref.is-invalid:hover,
.cite-ref.is-invalid.is-active {
  background: var(--danger);
  border-color: var(--danger);
  color: #fff;
}
</style>
