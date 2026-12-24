<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from 'vue'
import { getDocumentContent } from '@/api/evidence'
import type { KnowledgeResult } from '@/api/knowledge'
import { findLeafletMatch, parseLeaflet, type LeafletSection } from '@/utils/leaflet'
import AppIcon from '@/components/AppIcon.vue'

const props = defineProps<{ item: KnowledgeResult }>()
defineEmits<{ close: [] }>()
const dialog = ref<HTMLDialogElement>()
const reader = ref<HTMLElement>()
const sections = ref<LeafletSection[]>([])
const loading = ref(false)
const failed = ref(false)
const format = ref('')
const selected = ref(0)
const match = computed(() => findLeafletMatch(sections.value, props.item.section, props.item.content))

function jump(index: number) {
  selected.value = index
  const block = reader.value?.querySelectorAll('article')[index]
  if (block && reader.value) reader.value.scrollTop = block.offsetTop
}

async function load() {
  const { document_id, source_hash, title } = props.item
  if (!document_id) return
  loading.value = true
  failed.value = false
  try {
    const data = await getDocumentContent(document_id, source_hash)
    if (data.document.id !== document_id || (data.document.drug && data.document.drug !== title)) {
      throw new Error('原文与检索药品不一致')
    }
    sections.value = parseLeaflet(data.content)
    if (!sections.value.length) throw new Error('原文为空')
    format.value = data.format.toUpperCase()
  } catch {
    failed.value = true
  } finally {
    loading.value = false
  }
  await nextTick()
  if (match.value >= 0) {
    jump(match.value)
    await nextTick()
    dialog.value?.querySelector('nav [aria-current]')?.scrollIntoView({
      block: 'nearest', inline: 'center',
    })
  }
}

onMounted(() => {
  dialog.value?.showModal()
  void load()
})
</script>

<template>
  <Teleport to="body">
    <dialog ref="dialog" aria-labelledby="leaflet-title" @close="$emit('close')" @click.self="dialog?.close()">
      <div class="leaflet">
        <header>
          <div>
            <span class="label"><AppIcon name="book" :size="15" />药品说明书 {{ format }}</span>
            <h2 id="leaflet-title">{{ item.title }}</h2>
            <p v-if="item.source_type === 'third_party_leaflet'" class="origin">
              第三方整理，未经医学审核。风险标签由规则生成，请核对正式说明书。
              <a v-if="item.source_url?.startsWith('https://')" :href="item.source_url" target="_blank" rel="noopener noreferrer">来源网页 ↗</a>
            </p>
          </div>
          <button type="button" class="close" aria-label="关闭说明书" autofocus @click="dialog?.close()">
            <AppIcon name="close" :size="18" />
          </button>
        </header>
        <div class="layout">
          <nav v-if="sections.length > 1" aria-label="说明书章节">
            <button
              v-for="(section, index) in sections" :key="index" type="button"
              :aria-current="selected === index ? 'location' : undefined"
              @click="jump(index)"
            >
              {{ section.title }}
              <span v-if="match === index" class="dot" aria-label="检索命中"></span>
            </button>
          </nav>
          <div ref="reader" class="reader" tabindex="0" aria-label="说明书正文" :aria-busy="loading">
            <div v-if="match < 0" class="excerpt">
              <h3>{{ item.section || '检索结果' }} <span class="tag">检索摘录</span></h3>
              <p>{{ item.content }}</p>
              <p v-if="loading" role="status">正在加载说明书原文…</p>
              <p v-else-if="failed" role="alert">
                原文暂时无法加载或版本已更新。
                <button type="button" class="retry" @click="load">重试</button>
              </p>
              <p v-else-if="!item.document_id">该条目暂未关联原文，仅展示检索摘录。</p>
              <p v-else role="status">当前原文未包含这段完整摘录，可能存在缺页或版本差异。请以实际药品说明书为准。</p>
            </div>
            <article v-for="(section, index) in sections" :key="index" :class="{ hit: match === index }">
              <h3>{{ section.title }} <span v-if="match === index" class="tag">检索命中</span></h3>
              <p :class="{ 'pdf-text': format === 'PDF' }">{{ section.text }}</p>
            </article>
          </div>
        </div>
      </div>
    </dialog>
  </Teleport>
</template>

<style scoped>
dialog {
  width: min(820px, calc(100vw - 32px));
  max-width: none;
  max-height: none;
  margin: auto;
  padding: 0;
  border: 1px solid var(--line);
  border-radius: 16px;
  background: var(--surface);
  color: var(--ink);
  box-shadow: 0 24px 80px rgb(0 0 0 / 18%);
  overflow: hidden;
}
dialog::backdrop { background: rgb(23 23 27 / 38%); }
.leaflet {
  display: flex;
  flex-direction: column;
  height: min(680px, 84dvh);
}
header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  padding: 20px 24px;
  border-bottom: 1px solid var(--line);
}
.label {
  display: flex;
  align-items: center;
  gap: 6px;
  color: var(--ink-2);
  font-size: 12px;
}
h2 { margin-top: 6px; font-size: 20px; overflow-wrap: anywhere; }
button {
  border: 0;
  background: transparent;
  color: var(--ink-2);
  cursor: pointer;
  padding: 0;
}
.close {
  display: grid;
  place-items: center;
  flex: 0 0 36px;
  height: 36px;
  border-radius: 8px;
}
.close:hover, nav button:hover { background: var(--surface-2); }
.layout {
  display: flex;
  flex: 1;
  min-height: 0;
}
nav, .reader { overflow: auto; overscroll-behavior: contain; }
nav {
  flex: 0 0 162px;
  background: var(--canvas-2);
  border-right: 1px solid var(--line);
  padding: 14px 10px;
}
nav button {
  display: flex;
  align-items: center;
  justify-content: space-between;
  width: 100%;
  padding: 11px 12px;
  border-radius: 8px;
  font-size: 13px;
  text-align: left;
}
nav button[aria-current], .tag {
  color: var(--accent);
  background: var(--accent-soft);
  font-weight: 600;
}
.dot { width: 6px; height: 6px; border-radius: 50%; background: var(--accent); }
.reader {
  position: relative;
  flex: 1;
  min-width: 0;
  padding: 0 24px 18px;
  outline-offset: -3px;
  overflow-wrap: anywhere;
}
article, .excerpt { padding: 18px 0; }
article + article, .excerpt + article { border-top: 1px solid var(--line); }
h3 { display: flex; align-items: center; gap: 10px; font-size: 15px; }
.hit h3, .retry { color: var(--accent); }
.tag { padding: 3px 7px; border-radius: 5px; font-size: 11px; }
p { margin-top: 8px; font-size: 14px; line-height: 1.85; white-space: pre-wrap; }
.origin { color: var(--ink-2); font-size: 12px; line-height: 1.5; white-space: normal; }
.origin a { color: var(--accent); white-space: nowrap; }
.pdf-text { white-space: normal; }
.excerpt p + p { font-size: 13px; color: var(--ink-2); }
@media (max-width: 640px) {
  .leaflet { height: 90dvh; }
  header { padding: 16px; }
  .layout { flex-direction: column; }
  nav {
    display: flex;
    flex: 0 0 auto;
    border-right: 0;
    border-bottom: 1px solid var(--line);
    padding: 8px;
  }
  nav button { flex: none; width: auto; gap: 6px; white-space: nowrap; }
  .reader { padding-inline: 16px; }
}
</style>
