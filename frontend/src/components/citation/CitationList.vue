<template>
  <section class="citation-list" aria-label="引用证据列表">
    <header class="list-head">
      <div>
        <p class="list-title">引用证据</p>
        <p class="list-sub">{{ items.length }} 条证据</p>
      </div>
      <span v-if="citedCount" class="list-cited">{{ citedCount }} 条被引用</span>
    </header>

    <div ref="listBody" class="list-body">
      <CitationCard
        v-for="item in items"
        :key="item.number"
        :source="item.source"
        :number="item.number"
        :citation="item.citation"
        :active="item.active"
        @select="emit('select', item.number)"
      />
      <p v-if="!items.length" class="list-empty">当前回答没有可展示的来源证据。</p>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRevealHighlights } from '@/utils/revealHighlights'
import CitationCard from './CitationCard.vue'
import type { AnswerCitation } from '@/types/evidence'
import type { Source } from '@/types'

const props = defineProps<{
  sources: Source[]
  citations?: AnswerCitation[]
  activeNumber?: number | null
}>()

const emit = defineEmits<{ (e: 'select', number: number): void }>()

const items = computed(() =>
  (props.sources || []).map((source, index) => {
    const number = index + 1
    const matching = (props.citations || []).filter((c) => c.number === number)
    const citation =
      matching.find((c) => c.verified) ||
      matching.find((c) => c.status !== 'invalid') ||
      matching[0]
    return {
      number,
      source,
      citation,
      active: props.activeNumber === number,
    }
  }),
)

const citedCount = computed(
  () => new Set((props.citations || []).map((c) => c.number)).size,
)

const listBody = ref<HTMLElement>()
useRevealHighlights(listBody, '.citation-card.active', [() => props.activeNumber, () => props.sources])
</script>

<style scoped>
.citation-list {
  display: flex;
  flex-direction: column;
  min-height: 0;
  height: 100%;
  border-right: 1px solid var(--line);
  background: var(--canvas-2);
}

.list-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--space-2);
  padding: 12px 12px 10px;
  border-bottom: 1px solid var(--line);
  flex-shrink: 0;
}

.list-title {
  font-size: var(--text-13);
  font-weight: 600;
  color: var(--ink);
}

.list-sub {
  margin-top: 2px;
  font-size: var(--text-11);
  color: var(--ink-4);
}

.list-cited {
  flex-shrink: 0;
  padding: 2px 6px;
  border-radius: var(--radius-full);
  background: var(--accent-soft);
  color: var(--accent-hover);
  font-size: 10px;
  line-height: 16px;
}

.list-body {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 10px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.list-empty {
  padding: var(--space-4) var(--space-2);
  font-size: var(--text-12);
  color: var(--ink-3);
  line-height: 1.6;
}

@media (max-width: 900px) {
  .citation-list {
    height: auto;
    max-height: 210px;
    border-right: 0;
    border-bottom: 1px solid var(--line);
  }

  .list-body {
    flex-direction: row;
    overflow-x: auto;
    overflow-y: hidden;
    padding: 8px 10px;
  }

  .list-body :deep(.citation-card) {
    min-width: 230px;
    max-width: 260px;
  }
}
</style>
