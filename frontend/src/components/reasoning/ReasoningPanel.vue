<template>
  <div v-if="events.length" class="reasoning-panel">
    <!-- ZCode 风格的单行折叠标题 -->
    <button
      type="button"
      class="reasoning-header"
      :aria-expanded="expanded"
      @click="toggle"
    >
      <span class="header-left">
        <span class="brain-icon" aria-hidden="true">
          <svg viewBox="0 0 24 24" fill="none">
            <path
              d="M12 3a4 4 0 0 0-4 4v.3a3.5 3.5 0 0 0-2 6.2A3.5 3.5 0 0 0 9.5 19H12V3Z"
              stroke="currentColor"
              stroke-width="1.6"
              stroke-linejoin="round"
            />
            <path
              d="M12 3a4 4 0 0 1 4 4v.3a3.5 3.5 0 0 1 2 6.2 3.5 3.5 0 0 1-3.5 5.5H12V3Z"
              stroke="currentColor"
              stroke-width="1.6"
              stroke-linejoin="round"
            />
            <path
              d="M8 9h4m-4 4h4m4-4h-4m4 4h-4"
              stroke="currentColor"
              stroke-width="1.3"
            />
          </svg>
        </span>

        <span class="reasoning-label">
          {{ headerLabel }}
        </span>

        <span
          v-if="pending"
          class="streaming-indicator"
          aria-label="正在分析"
        ></span>

        <span v-if="pending" class="event-count">
          {{ completedCount }}/{{ events.length }}
        </span>

        <span v-else-if="durationText" class="duration">
          {{ durationText }}
        </span>
      </span>

      <span
        class="chevron"
        :class="{ open: expanded }"
        aria-hidden="true"
      >
        <svg viewBox="0 0 16 16" fill="none">
          <path
            d="m4 6 4 4 4-4"
            stroke="currentColor"
            stroke-width="1.6"
            stroke-linecap="round"
            stroke-linejoin="round"
          />
        </svg>
      </span>
    </button>

    <!-- 收起时保留当前执行状态 -->
    <div
      v-if="!expanded"
      class="collapsed-summary"
    >
      {{ latestDetail }}
    </div>

    <!-- 展开显示完整分析过程 -->
    <Transition name="reasoning">
      <div v-if="expanded" class="reasoning-content">
        <ReasoningTimeline
          :events="events"
          :evidence="evidence"
        />
      </div>
    </Transition>

    <div
      v-if="persisted === false"
      class="persist-warning"
    >
      本次分析过程未能保存到历史记录。
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import ReasoningTimeline from './ReasoningTimeline.vue'
import type {
  ReasoningEvent,
  ReasoningEvidenceItem,
} from '@/types'

const props = defineProps<{
  events: ReasoningEvent[]
  evidence?: ReasoningEvidenceItem[]
  pending?: boolean
  persisted?: boolean | null
  durationMs?: number
  status?: string
}>()

// null 表示用户尚未手动操作，允许自动展开/收起
const userExpanded = ref<boolean | null>(null)

const expanded = computed(() => {
  return userExpanded.value ?? !!props.pending
})

function toggle() {
  userExpanded.value = !expanded.value
}

// 仅在真正开始生成时恢复自动展开；用户手动操作后，后续事件不会覆盖其选择
watch(
  () => props.pending,
  (pending, previous) => {
    if (pending && !previous) {
      userExpanded.value = null
    }
  },
)

const completedCount = computed(() =>
  props.events.filter((event) =>
    ['completed', 'warning', 'failed', 'skipped']
      .includes(event.status),
  ).length,
)

const latestEvent = computed(() => {
  const ordered = [...props.events]
    .sort((a, b) => b.sequence - a.sequence)
  return ordered.find((event) => event.status === 'running') || ordered[0]
})

const latestDetail = computed(() => {
  const event = latestEvent.value
  if (!event) return '正在准备分析...'
  if (event.status === 'failed') {
    return event.detail || '分析过程出现异常'
  }
  return event.detail || event.title
})

const headerLabel = computed(() => {
  if (props.pending) return '正在思考'
  if (props.status === 'failed') return '分析未完成'
  if (props.status === 'interrupted') return '分析已中断'
  if (props.status === 'warning') return '分析完成，存在提示'
  return '思考过程'
})

const durationText = computed(() => {
  if (
    props.durationMs === undefined ||
    props.durationMs === null
  ) {
    return ''
  }
  return `用时 ${(props.durationMs / 1000).toFixed(1)} 秒`
})
</script>

<style scoped>
.reasoning-panel {
  margin: 8px 0 12px;
  width: 100%;
  font-size: var(--text-13);
}

.reasoning-header {
  width: 100%;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 5px 0;
  border: 0;
  background: transparent;
  color: var(--ink-2);
  cursor: pointer;
  text-align: left;
  font: inherit;
}

.header-left {
  display: flex;
  align-items: center;
  gap: 9px;
  min-width: 0;
}

.brain-icon {
  width: 17px;
  height: 17px;
  display: flex;
  flex-shrink: 0;
  color: var(--accent);
}

.brain-icon svg {
  width: 100%;
  height: 100%;
}

.reasoning-label {
  font-weight: 500;
}

.event-count,
.duration {
  color: var(--ink-4);
  font-size: var(--text-12);
  font-weight: 400;
}

.streaming-indicator {
  width: 7px;
  height: 7px;
  flex-shrink: 0;
  border-radius: 50%;
  background: var(--accent);
  animation: pulse 1.3s ease-in-out infinite;
}

.chevron {
  width: 16px;
  height: 16px;
  flex-shrink: 0;
  color: var(--ink-4);
  transition: transform 0.2s ease;
}

.chevron svg {
  width: 100%;
  height: 100%;
}

.chevron.open {
  transform: rotate(180deg);
}

.collapsed-summary {
  padding: 3px 0 4px 26px;
  color: var(--ink-3);
  font-size: var(--text-12);
  line-height: 1.6;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.reasoning-content {
  margin: 8px 0 8px 8px;
  padding-left: 15px;
  border-left: 2px solid var(--line);
}

.persist-warning {
  margin: 5px 0;
  color: var(--warn);
  font-size: var(--text-11);
}

.reasoning-enter-active,
.reasoning-leave-active {
  transition: opacity 0.18s ease, transform 0.18s ease;
}

.reasoning-enter-from,
.reasoning-leave-to {
  opacity: 0;
  transform: translateY(-4px);
}

@keyframes pulse {
  50% {
    opacity: 0.35;
    transform: scale(0.8);
  }
}

@media (prefers-reduced-motion: reduce) {
  .streaming-indicator {
    animation: none;
  }

  .reasoning-enter-active,
  .reasoning-leave-active {
    transition: none;
  }
}
</style>
