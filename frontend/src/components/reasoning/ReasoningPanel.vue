<template>
  <div v-if="events.length" class="reasoning-panel">
    <div
      class="reasoning-header"
      role="button"
      tabindex="0"
      :aria-expanded="expanded"
      @click="expanded = !expanded"
      @keydown.enter.prevent="expanded = !expanded"
      @keydown.space.prevent="expanded = !expanded"
    >
      <div class="header-left">
        <span class="reasoning-icon" aria-hidden="true">✦</span>
        <span class="reasoning-title">分析过程</span>
        <span class="event-count">{{ completedCount }}/{{ events.length }}</span>
        <span v-if="persisted === false" class="persist-warn">未保存到历史</span>
      </div>
      <span class="header-toggle">{{ expanded ? '收起' : '展开' }}</span>
    </div>

    <ReasoningTimeline
      v-if="expanded"
      :events="events"
      :evidence="evidence"
    />
  </div>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import ReasoningTimeline from './ReasoningTimeline.vue'
import type { ReasoningEvent, ReasoningEvidenceItem } from '@/types'

const props = defineProps<{
  events: ReasoningEvent[]
  evidence?: ReasoningEvidenceItem[]
  pending?: boolean
  persisted?: boolean | null
}>()

// 生成中自动展开，完成后自动收起；用户可随时点击标题展开/折叠
const expanded = ref(!!props.pending)

watch(
  () => props.pending,
  (pending) => {
    expanded.value = !!pending
  },
)

const completedCount = computed(() =>
  props.events.filter((e) =>
    ['completed', 'warning', 'failed', 'skipped'].includes(e.status),
  ).length,
)
</script>

<style scoped>
.reasoning-panel {
  margin-bottom: 14px;
  padding: 12px 14px;
  background: var(--canvas-2);
  border: 1px solid var(--line);
  border-radius: var(--radius-8);
  font-size: var(--text-13);
}

.reasoning-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-2);
  cursor: pointer;
  color: var(--ink-2);
  font-weight: 600;
  user-select: none;
}

.header-left {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  min-width: 0;
  flex-wrap: wrap;
}

.reasoning-icon {
  color: var(--accent);
  font-size: var(--text-16);
  line-height: 1;
}

.event-count {
  color: var(--ink-4);
  font-size: var(--text-12);
  font-weight: normal;
}

.persist-warn {
  padding: 1px 6px;
  border: 1px solid var(--warn-line);
  border-radius: var(--radius-4);
  background: var(--warn-soft);
  color: var(--warn);
  font-size: var(--text-11);
  font-weight: normal;
}

.header-toggle {
  flex-shrink: 0;
  color: var(--ink-3);
  font-size: var(--text-12);
  font-weight: normal;
}
</style>
