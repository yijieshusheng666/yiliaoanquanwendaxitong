<template>
  <ol class="reasoning-timeline">
    <li
      v-for="{ event, items, state } in steps"
      :key="event.id || event.sequence"
      class="reasoning-item"
    >
      <span class="status-icon" :class="state" aria-hidden="true">
        <svg v-if="state === 'completed'" viewBox="0 0 16 16" fill="none">
          <path d="m3.4 8.2 3 3.3 6.2-7" stroke="currentColor" stroke-width="1.6"
            stroke-linecap="round" stroke-linejoin="round" />
        </svg>
        <span v-else-if="state === 'running'" class="spinner"></span>
        <template v-else-if="state === 'warning'">!</template>
        <template v-else-if="state === 'failed'">×</template>
        <template v-else>–</template>
      </span>

      <div class="event-content">
        <div class="event-header">
          <span class="event-title">{{ event.title }}</span>
          <span class="event-state" :class="state">{{ stateLabels[state] }}</span>
        </div>
        <p v-if="event.detail && state !== 'interrupted'" class="event-detail">{{ event.detail }}</p>
        <p v-if="event.tool_name" class="tool-name">
          工具调用 <code>{{ event.tool_name }}</code>
        </p>
        <ReasoningEvidence v-if="items.length" :items="items" />
      </div>
    </li>
  </ol>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import ReasoningEvidence from './ReasoningEvidence.vue'
import type { ReasoningEvidenceItem, ReasoningEvent } from '@/types'

const props = defineProps<{
  events: ReasoningEvent[]
  evidence?: ReasoningEvidenceItem[]
  pending?: boolean
}>()

const stateLabels = {
  running: '进行中',
  completed: '已完成',
  warning: '需注意',
  failed: '失败',
  skipped: '已跳过',
  interrupted: '未完成',
}

const steps = computed(() => {
  const evidence = new Map(props.evidence?.map(item => [item.id, item]))
  return [...props.events].sort((a, b) => a.sequence - b.sequence).map(event => {
    // 关联快照可能分批抵达，以 ID 去重并保留实时事件自带的证据。
    const items = new Map<string, ReasoningEvidenceItem>()
    for (const id of event.evidence_ids || []) {
      const item = evidence.get(id)
      if (item) items.set(id, item)
    }
    for (const item of event.evidence || []) {
      if (!items.has(item.id)) items.set(item.id, item)
    }
    const state: keyof typeof stateLabels = !props.pending && event.status === 'running'
      ? 'interrupted'
      : event.status
    return { event, items: [...items.values()], state }
  })
})
</script>

<style scoped>
.reasoning-item {
  display: grid;
  grid-template-columns: var(--icon-size) minmax(0, 1fr);
  gap: var(--icon-gap);
  position: relative;
  padding-bottom: 14px;
}

.reasoning-item:last-child {
  padding-bottom: var(--space-1);
}

.reasoning-item:not(:last-child)::before {
  content: '';
  position: absolute;
  top: calc(var(--icon-size) + 5px);
  bottom: 2px;
  left: calc(var(--icon-size) / 2);
  width: 1px;
  background: var(--line);
}

.status-icon {
  margin-top: 2px;
  width: var(--icon-size);
  height: var(--icon-size);
  display: grid;
  place-items: center;
  border-radius: 50%;
  font-size: var(--text-12);
  line-height: 1;
  background: var(--surface-3);
  color: var(--ink-3);
}

.status-icon.completed {
  background: var(--ok-soft);
  color: var(--ok);
}

.status-icon svg {
  width: 13px;
  height: 13px;
}

.status-icon.warning,
.status-icon.interrupted {
  background: var(--warn-soft);
}

.status-icon.failed {
  background: var(--danger-soft);
}

.status-icon.running {
  background: var(--accent-soft);
}

.running { color: var(--accent); }
.warning, .interrupted { color: var(--warn); }
.failed { color: var(--danger); }

.spinner {
  width: 11px;
  height: 11px;
  border: 1.5px solid var(--accent-line);
  border-top-color: currentColor;
  border-right-color: currentColor;
  border-radius: 50%;
  animation: spin 850ms linear infinite;
}

.event-content {
  overflow-wrap: anywhere;
}

.event-header {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 0 var(--space-2);
}

.event-title {
  font-weight: 500;
}

.event-state {
  font-size: var(--text-12);
}

.event-state.completed {
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  clip-path: inset(50%);
}

.event-detail {
  margin-top: 5px;
  color: var(--ink-3);
}

.tool-name {
  margin-top: var(--space-1);
  font-size: var(--text-12);
  color: var(--ink-3);
}

.tool-name code {
  margin-left: var(--space-1);
  font-family: var(--font-mono);
}

@keyframes spin {
  to { transform: rotate(360deg); }
}

@media (prefers-reduced-motion: reduce) {
  .spinner { animation: none; }
}
</style>
