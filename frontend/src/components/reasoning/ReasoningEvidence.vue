<template>
  <details class="evidence">
    <summary class="evidence-summary">
      <span>关联证据：{{ items.length }} 条</span>
      <svg viewBox="0 0 16 16" fill="none" aria-hidden="true">
        <path d="m4 6 4 4 4-4" stroke="currentColor" stroke-width="1.5"
          stroke-linecap="round" stroke-linejoin="round" />
      </svg>
    </summary>
    <ul class="evidence-list">
      <li v-for="item in items" :key="item.id" class="evidence-item">
        <p class="evidence-source">{{ sourceLabel(item) }}</p>
        <p class="evidence-text">{{ snippet(item) }}</p>
        <p v-if="item.version" class="evidence-meta">索引版本：{{ item.version }}</p>
      </li>
    </ul>
  </details>
</template>

<script setup lang="ts">
import type { ReasoningEvidenceItem } from '@/types'

defineProps<{
  items: ReasoningEvidenceItem[]
}>()

const MAX_LEN = 140

function sourceLabel(item: ReasoningEvidenceItem) {
  const snap = item.snapshot || {}
  const drug = snap.drug || item.source_id || '未知来源'
  if (item.evidence_type === 'drug_interaction') {
    return `药物相互作用 · ${drug}`
  }
  const section = snap.section ? ` ·【${snap.section}】` : ''
  return `${drug}说明书${section}`
}

function snippet(item: ReasoningEvidenceItem) {
  const text = String(item.snapshot?.text || '').replace(/\s+/g, ' ').trim()
  if (text.length <= MAX_LEN) return text
  return `${text.slice(0, MAX_LEN)}…`
}
</script>

<style scoped>
.evidence {
  margin-top: var(--space-2);
  border: 1px solid var(--line);
  border-radius: var(--radius-6);
  overflow-wrap: anywhere;
}

.evidence-summary {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-2);
  padding: 6px 10px;
  cursor: pointer;
  font-size: var(--text-13);
  color: var(--ink-3);
  list-style: none;
  border-radius: inherit;
  outline-offset: -2px;
}

.evidence-summary svg {
  width: 14px;
  height: 14px;
  color: var(--ink-4);
}

.evidence-summary:hover,
.evidence-summary:focus-visible,
.evidence[open] .evidence-summary {
  color: var(--ink-2);
  background: var(--canvas-2);
}

.evidence[open] .evidence-summary svg {
  transform: rotate(180deg);
}

.evidence-summary::-webkit-details-marker {
  display: none;
}

.evidence-list {
  padding: 0 10px 8px;
  max-height: min(40vh, 320px);
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
}

.evidence-item {
  padding-top: var(--space-2);
  border-top: 1px solid var(--line);
}

.evidence-source {
  font-size: var(--text-12);
  font-weight: 500;
  color: var(--ink-2);
}

.evidence-text {
  margin-top: 2px;
  font-size: var(--text-12);
  line-height: 1.65;
  color: var(--ink-2);
  word-break: break-word;
}

.evidence-meta {
  margin-top: 2px;
  font-size: var(--text-11);
  color: var(--ink-4);
}

@media (max-width: 480px) {
  .evidence-summary {
    min-height: 34px;
  }
}
</style>
