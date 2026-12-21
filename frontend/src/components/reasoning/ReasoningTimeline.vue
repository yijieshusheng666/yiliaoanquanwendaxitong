<template>
  <div class="reasoning-timeline">
    <div
      v-for="(event, index) in orderedEvents"
      :key="event.id || event.sequence"
      class="reasoning-item"
    >
      <div class="timeline-track">
        <div
          class="status-icon"
          :class="event.status"
        >
          <span v-if="event.status === 'completed'">✓</span>
          <span v-else-if="event.status === 'warning'">!</span>
          <span v-else-if="event.status === 'failed'">×</span>
          <span v-else-if="event.status === 'skipped'">—</span>
          <span v-else class="loading">◌</span>
        </div>

        <div
          v-if="index !== orderedEvents.length - 1"
          class="timeline-line"
        ></div>
      </div>

      <div class="event-content">
        <div class="event-header">
          <span class="event-title">
            {{ event.title }}
          </span>

          <span
            v-if="event.status === 'running'"
            class="event-state"
          >
            进行中
          </span>

          <span
            v-else-if="event.status === 'failed'"
            class="event-state failed"
          >
            失败
          </span>

          <span
            v-else-if="event.status === 'warning'"
            class="event-state warning"
          >
            需注意
          </span>
        </div>

        <div
          v-if="event.detail"
          class="event-detail"
        >
          {{ event.detail }}
        </div>

        <div
          v-if="event.tool_name"
          class="tool-name"
        >
          <span>工具调用</span>
          <code>{{ event.tool_name }}</code>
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
import type {
  ReasoningEvidenceItem,
  ReasoningEvent,
} from '@/types'

const props = defineProps<{
  events: ReasoningEvent[]
  evidence?: ReasoningEvidenceItem[]
}>()

const orderedEvents = computed(() =>
  [...props.events].sort((a, b) => a.sequence - b.sequence),
)

const evidenceMap = computed(() => {
  const map = new Map<string, ReasoningEvidenceItem>()
  for (const item of props.evidence || []) {
    map.set(item.id, item)
  }
  return map
})

function evidenceFor(event: ReasoningEvent): ReasoningEvidenceItem[] {
  const items = (event.evidence_ids || [])
    .map((id) => evidenceMap.value.get(id))
    .filter((item): item is ReasoningEvidenceItem => !!item)
  return items.length ? items : event.evidence || []
}
</script>

<style scoped>
.reasoning-timeline {
  display: flex;
  flex-direction: column;
  gap: 0;
}

.reasoning-item {
  display: flex;
  gap: 11px;
  min-height: 48px;
}

.timeline-track {
  display: flex;
  flex-direction: column;
  align-items: center;
  width: 17px;
  flex-shrink: 0;
}

.status-icon {
  width: 17px;
  height: 17px;
  display: flex;
  justify-content: center;
  align-items: center;
  flex-shrink: 0;
  border-radius: 50%;
  background: var(--surface-3);
  color: var(--ink-3);
  font-size: 11px;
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
  color: var(--accent);
  background: var(--accent-soft);
}

.status-icon.skipped {
  color: var(--ink-4);
}

.loading {
  animation: spin 1.2s linear infinite;
}

.timeline-line {
  flex: 1;
  min-height: 22px;
  width: 1px;
  margin: 3px 0;
  background: var(--line);
}

.event-content {
  flex: 1;
  min-width: 0;
  padding: 0 0 16px;
}

.event-header {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.event-title {
  color: var(--ink-2);
  font-weight: 500;
}

.event-state {
  color: var(--accent);
  font-size: var(--text-11);
}

.event-state.failed {
  color: var(--danger);
}

.event-state.warning {
  color: var(--warn);
}

.event-detail {
  margin-top: 5px;
  color: var(--ink-3);
  font-size: var(--text-12);
  line-height: 1.7;
}

.tool-name {
  margin-top: 6px;
  display: flex;
  align-items: center;
  gap: 7px;
  font-size: var(--text-11);
  color: var(--ink-4);
}

.tool-name code {
  color: var(--ink-3);
  font-family: var(--font-mono);
}

@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}

@media (prefers-reduced-motion: reduce) {
  .loading {
    animation: none;
  }
}
</style>
