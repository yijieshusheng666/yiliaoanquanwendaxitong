<template>
  <div class="text-reader-wrap">
    <p v-if="clipped" class="window-note">
      已定位到第 {{ activeLineNo }} 行，仅显示第 {{ windowStart + 1 }}–{{ windowEnd }} 行（共 {{ totalLines }} 行）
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
import { computed, nextTick, ref, watch } from 'vue'

interface TextLine {
  no: number
  before: string
  mark: string
  after: string
  active: boolean
}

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

const allLines = computed(() => {
  const raw = props.content || ''
  const result: Array<{ no: number; start: number; before: string; mark: string; after: string; active: boolean }> = []
  const start = props.available ? props.startOffset : null
  const end = props.available ? props.endOffset : null
  const validRange =
    start !== null && end !== null && start !== undefined && end !== undefined &&
    start >= 0 && end > start && end <= raw.length

  let offset = 0
  let lineNo = 1
  const pieces = raw.split('\n')
  for (let i = 0; i < pieces.length; i++) {
    const rawLine = pieces[i]
    const lineStartOffset = offset
    const displayText = rawLine.endsWith('\r') ? rawLine.slice(0, -1) : rawLine
    const lineEndOffset = lineStartOffset + displayText.length
    offset += rawLine.length + 1
    if (validRange && start !== null && end !== null) {
      const is = Math.max(lineStartOffset, start)
      const ie = Math.min(lineEndOffset, end)
      if (is < ie) {
        result.push({
          no: lineNo,
          start: lineStartOffset,
          before: raw.slice(lineStartOffset, is),
          mark: raw.slice(is, ie),
          after: raw.slice(ie, lineEndOffset),
          active: true,
        })
        lineNo += 1
        continue
      }
    }
    result.push({
      no: lineNo,
      start: lineStartOffset,
      before: displayText,
      mark: '',
      after: '',
      active: false,
    })
    lineNo += 1
  }
  return result
})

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
  const end = Math.min(total, idx + 45)
  return { start, end }
})

const windowStart = computed(() => windowBounds.value.start)
const windowEnd = computed(() => windowBounds.value.end)
const clipped = computed(() => totalLines.value > windowEnd.value - windowStart.value)

const visibleLines = computed<TextLine[]>(() =>
  allLines.value
    .slice(windowStart.value, windowEnd.value)
    .map((l) => ({ no: l.no, before: l.before, mark: l.mark, after: l.after, active: l.active })),
)

function scrollToActive() {
  const container = scrollEl.value
  if (!container) return
  const active = container.querySelector('.txt-line.active') as HTMLElement | null
  if (active) {
    container.scrollTop = Math.max(0, active.offsetTop - container.clientHeight / 3)
  } else {
    container.scrollTop = 0
  }
}

watch(
  () => [props.content, props.startOffset, props.endOffset, props.available, windowStart.value],
  () => nextTick(scrollToActive),
  { immediate: true },
)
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
