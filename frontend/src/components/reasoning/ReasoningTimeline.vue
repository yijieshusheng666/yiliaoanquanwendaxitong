<template>
  <div class="reasoning-timeline">
    <div
      v-for="event in events"
      :key="event.sequence"
      class="reasoning-item"
    >
      <div class="status-icon" :class="event.status">
        <span v-if="event.status === 'completed'">✓</span>
        <span v-else-if="event.status === 'warning'">!</span>
        <span v-else-if="event.status === 'failed'">×</span>
        <span v-else-if="event.status === 'skipped'">—</span>
        <span v-else>···</span>
      </div>

      <div class="event-content">
        <div class="event-title">{{ event.title }}</div>
        <div v-if="event.detail" class="event-detail">{{ event.detail }}</div>
        <div v-if="event.tool_name" class="tool-name">
          工具：{{ event.tool_name }}
        </div>
        <ReasoningEvidence
          v-if="evidenceFor(event).length"
          :items="evidenceFor(event)"
        />
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import ReasoningEvidence from './ReasoningEvidence.vue'
import type { ReasoningEvidenceItem, ReasoningEvent } from '@/types'

const props = defineProps<{
  events: ReasoningEvent[]
  evidence?: ReasoningEvidenceItem[]
}>()

const evidenceMap = computed(() => {
  const map = new Map<string, ReasoningEvidenceItem>()
  for (const item of props.evidence || []) {
    map.set(item.id, item)
  }
  return map
})

function evidenceFor(event: ReasoningEvent): ReasoningEvidenceItem[] {
  const items: ReasoningEvidenceItem[] = []
  for (const id of event.evidence_ids || []) {
    const item = evidenceMap.value.get(id)
    if (item) items.push(item)
  }
  if (!items.length && event.evidence?.length) {
    return event.evidence
  }
  return items
}
</script>

<style scoped>
.reasoning-timeline {
  margin-top: 14px;
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.reasoning-item {
  display: flex;
  align-items: flex-start;
  gap: 10px;
}

.status-icon {
  width: 19px;
  height: 19px;
  flex-shrink: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: var(--radius-full);
  background: var(--surface-3);
  color: var(--ink-3);
  font-size: var(--text-12);
  line-height: 1;
}

.status-icon.completed {
  background: var(--ok-soft);
  color: var(--ok);
}

.status-icon.warning {
  background: var(--warn-soft);
  color: var(--warn);
}

.status-icon.failed {
  background: var(--danger-soft);
  color: var(--danger);
}

.status-icon.running {
  background: var(--accent-soft);
  color: var(--accent);
}

.status-icon.skipped {
  background: var(--surface-2);
  color: var(--ink-4);
}

.event-content {
  flex: 1;
  min-width: 0;
}

.event-title {
  color: var(--ink-2);
  font-weight: 500;
}

.event-detail {
  margin-top: var(--space-1);
  color: var(--ink-3);
  line-height: 1.6;
}

.tool-name {
  margin-top: var(--space-1);
  color: var(--ink-3);
  font-size: var(--text-12);
  font-family: var(--font-mono);
}
</style>
