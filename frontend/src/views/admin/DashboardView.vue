<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { getStats, type SystemStats } from '@/api/stats'

const stats = ref<SystemStats | null>(null)
const loading = ref(false)
const error = ref('')

onMounted(async () => {
  loading.value = true
  try {
    stats.value = await getStats()
  } catch (e) {
    error.value = e instanceof Error ? e.message : '统计接口不可用'
  } finally {
    loading.value = false
  }
})
</script>

<template>
  <div class="dashboard">
    <h1>运营仪表盘</h1>
    <p v-if="loading" class="state">正在加载统计…</p>
    <p v-else-if="error" class="state error">{{ error }}</p>
    <template v-else-if="stats">
      <div class="stat-grid">
        <section class="stat-card card">
          <span>知识库分块</span>
          <strong>{{ stats.vector_docs }}</strong>
        </section>
        <section class="stat-card card">
          <span>相互作用数据</span>
          <strong>{{ stats.interaction_pairs }}</strong>
        </section>
        <section class="stat-card card">
          <span>待审核反馈</span>
          <strong>{{ stats.review.pending }}</strong>
        </section>
        <section class="stat-card card">
          <span>运行模式</span>
          <strong>{{ stats.mode }}</strong>
        </section>
      </div>
      <p class="state">注册用户、日活与模型调用次数需要后端真实统计接口，当前不做前端造数。</p>
    </template>
  </div>
</template>

<style scoped>
.dashboard h1 {
  font-size: var(--text-20);
  font-weight: 600;
}

.stat-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: var(--space-4);
  margin-top: var(--space-6);
}

.stat-card {
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
  padding: var(--space-5);
}

.stat-card span {
  font-size: var(--text-12);
  color: var(--ink-3);
}

.stat-card strong {
  font-size: var(--text-30);
  font-weight: 600;
}

.state {
  margin-top: var(--space-6);
  font-size: var(--text-13);
  color: var(--ink-3);
}

.state.error {
  color: var(--danger);
}

@media (max-width: 900px) {
  .stat-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
</style>
