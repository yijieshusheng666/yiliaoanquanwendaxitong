<template>
  <div v-if="events.length" class="reasoning-panel">
    <button
      type="button"
      class="reasoning-header"
      :aria-expanded="expanded"
      :aria-controls="timelineId"
      @click="userExpanded = !expanded"
    >
      <svg class="brain-icon" :class="{ thinking: pending }" viewBox="0 0 24 24"
        fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"
        stroke-linejoin="round" aria-hidden="true">
        <path d="M12 5a3 3 0 0 0-6 0v1a4 4 0 0 0-2 6.6A4 4 0 0 0 5 19a4 4 0 0 0 7 1V5Zm0 0a3 3 0 0 1 6 0v1a4 4 0 0 1 2 6.6 4 4 0 0 1-1 6.4 4 4 0 0 1-7 1"/>
        <path d="M6 6a3 3 0 0 0 3 3m9-3a3 3 0 0 1-3 3M4 12.6l2 1.2m14-1.2-2 1.2M8 17a4 4 0 0 1 4-4 4 4 0 0 1 4 4"/>
      </svg>
      <span class="reasoning-label" :class="tone">{{ headerLabel }}</span>
      <span v-if="durationText" class="duration">{{ durationText }}</span>
      <span v-if="pending && !expanded" class="current-step">{{ currentStep }}</span>
      <svg class="chevron" viewBox="0 0 16 16" fill="none" aria-hidden="true">
        <path d="m4 6 4 4 4-4" stroke="currentColor" stroke-width="1.7"
          stroke-linecap="round" stroke-linejoin="round" />
      </svg>
    </button>

    <div :id="timelineId" class="timeline-fold" :class="{ expanded }" :inert="!expanded">
      <div class="timeline-clip">
        <div v-if="hasOpened" class="reasoning-content">
          <ReasoningTimeline :events="events" :evidence="evidence" :pending="pending" />
        </div>
      </div>
    </div>
    <p v-if="!pending && persisted === false" class="persist-warning">本次分析过程未能保存到历史记录。</p>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, useId, watch } from 'vue'
import ReasoningTimeline from './ReasoningTimeline.vue'
import type { ReasoningEvent, ReasoningEvidenceItem } from '@/types'

const props = withDefaults(defineProps<{
  events: ReasoningEvent[]
  evidence?: ReasoningEvidenceItem[]
  pending?: boolean
  persisted?: boolean | null
  durationMs?: number
  status?: string
}>(), { persisted: null })

const timelineId = useId()
const userExpanded = ref<boolean | null>(null)
const expanded = computed(() => userExpanded.value ?? !!props.pending)
const elapsedMs = ref(0)

// 历史轨迹按需挂载，之后保留用户展开的证据和滚动位置。
const hasOpened = ref(expanded.value)
watch(expanded, open => {
  if (open) hasOpened.value = true
})

// 实时从收到首个阶段开始计时，结束和历史回放使用服务端的实际耗时。
watch(() => props.pending, (pending, _, onCleanup) => {
  if (!pending) return
  userExpanded.value = null
  elapsedMs.value = 0
  const start = performance.now()
  const timer = window.setInterval(() => {
    elapsedMs.value = performance.now() - start
  }, 100)
  onCleanup(() => window.clearInterval(timer))
}, { immediate: true })

const durationText = computed(() => {
  const ms = props.pending ? elapsedMs.value : props.durationMs
  if (ms == null || !Number.isFinite(ms) || ms < 0) return ''
  return `用时 ${(ms / 1000).toFixed(1)} 秒`
})

const currentStep = computed(() => {
  const events = [...props.events].sort((a, b) => b.sequence - a.sequence)
  return (events.find(event => event.status === 'running') || events[0])?.title
})

const tone = computed(() => {
  if (props.pending) return 'running'
  if (props.status === 'failed' || props.status === 'interrupted') return props.status
  if (props.events.some(event => event.status === 'running')) return 'interrupted'
  if (props.status === 'warning' || props.events.some(event => event.status === 'warning')) return 'warning'
  return 'completed'
})

const headerLabel = computed(() => ({
  running: '正在思考',
  failed: '分析未完成',
  interrupted: '分析已中断',
  warning: '思考过程 · 有提示',
  completed: '思考过程',
})[tone.value])
</script>

<style scoped>
.reasoning-panel {
  --icon-size: 18px;
  --icon-gap: 10px;
  margin-bottom: var(--space-4);
  font-size: var(--text-14);
  line-height: 1.55;
  color: var(--ink-2);
}

.reasoning-panel:only-child {
  margin-bottom: 0;
}

.reasoning-header {
  width: 100%;
  display: flex;
  align-items: center;
  gap: var(--icon-gap);
  padding: 5px 0;
  border: 0;
  background: transparent;
  font: inherit;
  color: inherit;
  text-align: left;
  cursor: pointer;
}

.brain-icon,
.chevron {
  flex: none;
  width: var(--icon-size);
  height: var(--icon-size);
}

.brain-icon {
  color: var(--accent);
}

.thinking {
  animation: breathe 1.6s ease-in-out infinite;
}

.reasoning-label {
  font-weight: 500;
  flex-shrink: 0;
}

.warning,
.interrupted,
.persist-warning {
  color: var(--warn);
}

.failed {
  color: var(--danger);
}

.duration,
.current-step {
  font-size: var(--text-13);
  color: var(--ink-3);
  white-space: nowrap;
}

.duration {
  font-variant-numeric: tabular-nums;
}

.current-step {
  overflow: hidden;
  text-overflow: ellipsis;
}

.chevron {
  margin-left: auto;
  color: var(--ink-4);
  transition: transform 180ms ease, color 150ms ease;
}

.reasoning-header:hover .chevron,
.reasoning-header:focus-visible .chevron {
  color: var(--ink-2);
}

.reasoning-header[aria-expanded="true"] .chevron {
  transform: rotate(180deg);
}

.timeline-fold {
  display: grid;
  grid-template-rows: 0fr;
  opacity: 0;
  transition: grid-template-rows 200ms ease, opacity 160ms ease;
}

.timeline-fold.expanded {
  grid-template-rows: 1fr;
  opacity: 1;
}

.timeline-clip {
  overflow: hidden;
  min-height: 0;
}

.reasoning-content {
  margin: 7px 0 0 calc(var(--icon-size) / 2 - 1px);
  padding-left: calc(var(--icon-size) / 2 + var(--icon-gap) - 1px);
  border-left: 2px solid var(--line);
}

.persist-warning {
  margin-top: var(--space-1);
  font-size: var(--text-12);
}

@keyframes breathe {
  50% { opacity: 0.48; }
}

@media (max-width: 480px) {
  .reasoning-panel {
    --icon-gap: 9px;
  }

  .reasoning-header {
    min-height: 36px;
  }

  .duration {
    white-space: normal;
    font-size: var(--text-12);
  }
}

@media (prefers-reduced-motion: reduce) {
  .thinking { animation: none; }
  .timeline-fold, .chevron { transition: none; }
}
</style>
