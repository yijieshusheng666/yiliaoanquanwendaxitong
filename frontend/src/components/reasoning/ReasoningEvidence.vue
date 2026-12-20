<template>
  <details class="evidence">
    <summary class="evidence-summary">关联证据：{{ items.length }} 条</summary>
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
  background: var(--surface);
}

.evidence-summary {
  padding: 6px 10px;
  cursor: pointer;
  font-size: var(--text-12);
  color: var(--ink-3);
  list-style: none;
}

.evidence-summary::-webkit-details-marker {
  display: none;
}

.evidence-list {
  padding: 0 10px 8px;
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
  color: var(--ink-3);
  word-break: break-word;
}

.evidence-meta {
  margin-top: 2px;
  font-size: var(--text-11);
  color: var(--ink-4);
}
</style>
