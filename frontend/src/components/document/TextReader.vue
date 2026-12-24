<template>
  <div class="text-reader-wrap">
    <p v-if="clipped" class="window-note">
      <template v-if="activeLineNo">已定位到第 {{ activeLineNo }} 行，</template>仅显示第 {{ windowStart + 1 }}–{{ windowEnd }} 行（共 {{ totalLines }} 行）
    </p>
    <div ref="scrollEl" class="text-reader" :style="{ fontSize: `${(13 * zoom).toFixed(1)}px` }">
      <div
        v-for="line in visibleLines"
        :key="line.no"
        class="txt-line"
        :class="{ active: line.active }"
      >
        <span class="line-no" aria-hidden="true">{{ line.no }}</span>
        <span class="line-text"
          ><template v-if="line.mark"
            ><span class="pre">{{ line.before }}</span
            ><mark class="txt-mark">{{ line.mark }}</mark
            ><span class="post">{{ line.after }}</span></template
          ><template v-else>{{ line.before }}</template></span
        >
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { textLines } from './textLines'
import { useRevealHighlights } from '@/utils/revealHighlights'

const props = withDefaults(
  defineProps<{
    content: string
    startOffset?: number | null
    endOffset?: number | null
    zoom?: number
    available?: boolean
  }>(),
  { startOffset: null, endOffset: null, zoom: 1, available: true },
)

const scrollEl = ref<HTMLElement>()

const allLines = computed(() => textLines(
  props.content,
  props.available ? props.startOffset : null,
  props.available ? props.endOffset : null,
))

const totalLines = computed(() => allLines.value.length)

const activeIndex = computed(() => allLines.value.findIndex((l) => l.active))

const activeLineNo = computed(() =>
  activeIndex.value >= 0 ? allLines.value[activeIndex.value].no : 0,
)

const windowBounds = computed(() => {
  const total = totalLines.value
  const idx = activeIndex.value
  if (idx < 0) return { start: 0, end: Math.min(total, 80) }
  const start = Math.max(0, idx - 25)
  // 限制上下文行数，但不能截断引用本身。
  let end = Math.min(total, idx + 45)
  for (let i = total - 1; i >= end; i--) {
    if (allLines.value[i].active) {
      end = i + 1
      break
    }
  }
  return { start, end }
})

const windowStart = computed(() => windowBounds.value.start)
const windowEnd = computed(() => windowBounds.value.end)
const clipped = computed(() => totalLines.value > windowEnd.value - windowStart.value)

const visibleLines = computed(() => allLines.value.slice(windowStart.value, windowEnd.value))

useRevealHighlights(scrollEl, '.txt-mark', [allLines, () => props.zoom])
</script>

<style scoped>
.text-reader-wrap {
  display: flex;
  flex-direction: column;
  min-height: 0;
  height: 100%;
  background: var(--surface);
}

.window-note {
  flex-shrink: 0;
  padding: 5px 12px;
  border-bottom: 1px solid var(--line);
  background: var(--canvas-2);
  font-size: var(--text-11);
  color: var(--ink-3);
}

.text-reader {
  position: relative;
  flex: 1;
  min-height: 0;
  overflow: auto;
  padding: 10px 0 24px;
  line-height: 1.9;
  color: var(--ink);
}

.txt-line {
  display: grid;
  grid-template-columns: 44px minmax(0, 1fr);
  gap: 8px;
  padding: 1px 14px 1px 0;
  border-left: 2px solid transparent;
}

.txt-line.active {
  background: #fbfaff;
  border-left-color: var(--accent);
}

.line-no {
  padding-top: 1px;
  text-align: right;
  font-family: var(--font-mono);
  font-size: 10px;
  color: var(--ink-4);
  user-select: none;
}

.txt-line.active .line-no {
  color: var(--accent-hover);
  font-weight: 600;
}

.line-text {
  white-space: pre-wrap;
  word-break: break-word;
  font-size: inherit;
}

.txt-mark {
  padding: 1px 0;
  border-radius: 2px;
  background: #fdeaa8;
  color: var(--ink);
  box-shadow: 0 0 0 1px #f3d97a;
  font-weight: 500;
}
</style>
