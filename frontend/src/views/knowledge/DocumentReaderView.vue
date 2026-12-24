<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { documentFileUrl, getDocumentContent, getEvidence } from '@/api/evidence'
import PdfViewer from '@/components/document/PdfViewer.vue'
import TextReader from '@/components/document/TextReader.vue'
import type { EvidenceDetail } from '@/types/evidence'

const route = useRoute()
const router = useRouter()

const loading = ref(true)
const error = ref('')
const detail = ref<EvidenceDetail | null>(null)

const evidenceId = computed(() => String(route.query.evidence || ''))
const expectedHash = computed(() => String(route.query.hash || ''))
const documentId = computed(() => String(route.params.id || ''))
const textContent = ref('')

watch([evidenceId, expectedHash, documentId], async ([id, hash, docId], _, onCleanup) => {
  let current = true
  onCleanup(() => { current = false })
  loading.value = true
  error.value = ''
  detail.value = null
  textContent.value = ''
  try {
    if (!id) throw new Error('缺少证据编号，无法定位原文。')
    const evidence = await getEvidence(id, hash)
    if (!current) return
    if (evidence.document.id !== docId) {
      throw new Error('证据与文档不匹配，请从回答中的引用重新打开。')
    }
    if (evidence.document.format === 'txt' && evidence.location_available) {
      const payload = await getDocumentContent(docId, evidence.document.hash)
      if (!current) return
      textContent.value = payload.content
    }
    detail.value = evidence
  } catch (e) {
    if (current) error.value = e instanceof Error ? e.message : '证据加载失败'
  } finally {
    if (current) loading.value = false
  }
}, { immediate: true })
</script>

<template>
  <div class="reader-page">
    <header class="reader-head">
      <button class="btn-ghost" type="button" @click="router.back()">返回</button>
      <div>
        <h1>原文定位</h1>
        <p v-if="detail">{{ detail.document.name }} · {{ detail.section_title }}</p>
      </div>
    </header>

    <p v-if="loading" class="reader-state">正在加载证据…</p>
    <p v-else-if="error" class="reader-state error">{{ error }}</p>

    <PdfViewer
      v-else-if="detail?.document.format === 'pdf'"
      :url="documentFileUrl(detail.document.id, detail.document.hash)"
      :page-number="detail.location.page_number"
      :boxes="detail.location.bounding_boxes"
      :location-available="detail.location_available"
    />

    <TextReader
      v-else-if="detail && textContent"
      :content="textContent"
      :start-offset="detail.location.start_offset"
      :end-offset="detail.location.end_offset"
      :available="detail.location_available"
    />

    <section v-else-if="detail" class="reader-text">
      <p class="reader-note">暂无法精准定位，以下为核验后的原文片段。</p>
      <pre>{{ detail.content }}</pre>
    </section>
  </div>
</template>

<style scoped>
.reader-page {
  display: flex;
  flex-direction: column;
  height: 100dvh;
  padding: var(--space-6);
}

.reader-head {
  flex-shrink: 0;
  display: flex;
  align-items: center;
  gap: var(--space-4);
  margin-bottom: var(--space-5);
}

.reader-head h1 {
  font-size: var(--text-20);
  font-weight: 600;
}

.reader-head p {
  margin-top: var(--space-1);
  font-size: var(--text-12);
  color: var(--ink-3);
}

.reader-state {
  padding: var(--space-10) 0;
  text-align: center;
  font-size: var(--text-13);
  color: var(--ink-3);
}

.reader-state.error {
  color: var(--danger);
}

.reader-text {
  max-width: 812px;
  padding: var(--space-6);
  border: 1px solid var(--line);
  border-radius: var(--radius-12);
  background: var(--surface);
}

.reader-note {
  margin-bottom: var(--space-4);
  font-size: var(--text-12);
  color: var(--ink-3);
}

.reader-text pre {
  margin: 0;
  font-family: inherit;
  font-size: var(--text-13);
  line-height: 1.9;
  white-space: pre-wrap;
  word-break: break-word;
}

@media (max-width: 600px) {
  .reader-page {
    padding: var(--space-4);
  }
  .reader-head {
    flex-direction: column;
    align-items: flex-start;
  }
}
</style>
