<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import {
  getKnowledgeDocument,
  listKnowledgeDocumentVersions,
  type KnowledgeDocument,
} from '@/api/knowledge'

const route = useRoute()
const documentItem = ref<KnowledgeDocument | null>(null)
const versions = ref<Array<Record<string, unknown>>>([])
const error = ref('')

onMounted(async () => {
  const id = String(route.params.id || '')
  try {
    const [detail, versionList] = await Promise.all([
      getKnowledgeDocument(id),
      listKnowledgeDocumentVersions(id),
    ])
    documentItem.value = detail.item
    versions.value = versionList.items
  } catch (e) {
    error.value = e instanceof Error ? e.message : '文档加载失败'
  }
})
</script>

<template>
  <div class="detail-page">
    <p v-if="error" class="detail-state error">{{ error }}</p>
    <template v-else-if="documentItem">
      <h1>{{ documentItem.name }}</h1>
      <p class="detail-desc">{{ documentItem.description || '暂无描述' }}</p>
      <section class="detail-card card">
        <h2>版本记录</h2>
        <p v-if="!versions.length" class="detail-state">暂无版本记录</p>
        <ul v-else>
          <li v-for="version in versions" :key="String(version.id)">
            版本 {{ String(version.version_number) }} · {{ String(version.created_at || '') }}
          </li>
        </ul>
      </section>
    </template>
  </div>
</template>

<style scoped>
.detail-page {
  max-width: 812px;
  margin: 0 auto;
  padding: var(--space-8) var(--space-6);
}

.detail-page h1 {
  font-size: var(--text-20);
  font-weight: 600;
}

.detail-desc {
  margin-top: var(--space-2);
  font-size: var(--text-13);
  color: var(--ink-2);
}

.detail-card {
  margin-top: var(--space-6);
  padding: var(--space-6);
}

.detail-card h2 {
  font-size: var(--text-15);
  font-weight: 600;
}

.detail-card ul {
  margin-top: var(--space-4);
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
  font-size: var(--text-13);
}

.detail-state {
  margin-top: var(--space-4);
  font-size: var(--text-13);
  color: var(--ink-3);
}

.detail-state.error {
  color: var(--danger);
}
</style>
