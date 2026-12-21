<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { documentFileUrl, getEvidence } from '@/api/evidence'
import PdfViewer from '@/components/document/PdfViewer.vue'
import type { EvidenceDetail } from '@/types/evidence'

const route = useRoute()
const router = useRouter()

const loading = ref(true)
const error = ref('')
const detail = ref<EvidenceDetail | null>(null)

const evidenceId = computed(() => String(route.query.evidence || ''))
const expectedHash = computed(() => String(route.query.hash || ''))
const documentId = computed(() => String(route.params.id || ''))
const fileUrl = computed(() =>
  detail.value ? documentFileUrl(detail.value.document.id) : '',
)
const ready = computed(() => !!detail.value && detail.value.document.format === 'pdf')

onMounted(async () => {
  if (!evidenceId.value) {
    error.value = '缺少证据编号，无法定位原文。'
    loading.value = false
    return
  }
  try {
    detail.value = await getEvidence(evidenceId.value, expectedHash.value)
    if (detail.value.document.id !== documentId.value) {
      error.value = '证据与文档不匹配，请从回答中的引用重新打开。'
      detail.value = null
    }
  } catch (e) {
    error.value = e instanceof Error ? e.message : '证据加载失败'
  } finally {
    loading.value = false
  }
})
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
      v-else-if="ready"
      :url="fileUrl"
      :page-number="detail!.location.page_number"
      :boxes="detail!.bounding_boxes"
      :location-available="detail!.location.available"
    />

    <section v-else-if="detail" class="reader-text">
      <p class="reader-note">该说明书为文本版，以下为核验后的原文片段。</p>
      <pre>{{ detail.content }}</pre>
    </section>
  </div>
</template>

<style scoped>
.reader-page {
  min-height: 100%;
  padding: var(--space-6);
}

.reader-head {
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
