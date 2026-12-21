<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { listCustomModels, type CustomModel } from '@/api/models'

const router = useRouter()
const models = ref<CustomModel[]>([])
const loading = ref(false)
const error = ref('')

onMounted(async () => {
  loading.value = true
  try {
    models.value = (await listCustomModels()).models
  } catch (e) {
    error.value = e instanceof Error ? e.message : '模型列表加载失败'
  } finally {
    loading.value = false
  }
})
</script>

<template>
  <div class="models-page">
    <header class="page-head">
      <h1>模型管理</h1>
      <button class="btn-ghost" type="button" @click="router.push('/admin')">
        打开旧版管理台
      </button>
    </header>
    <p v-if="error" class="state error">{{ error }}</p>
    <el-table v-else v-loading="loading" :data="models">
      <el-table-column prop="model" label="模型" min-width="220" />
      <el-table-column prop="protocol" label="协议" width="120" />
      <el-table-column prop="base_url" label="Base URL" min-width="240" />
      <el-table-column label="状态" width="100">
        <template #default="{ row }">{{ row.active ? '使用中' : '备用' }}</template>
      </el-table-column>
    </el-table>
  </div>
</template>

<style scoped>
.page-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.page-head h1 {
  font-size: var(--text-20);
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
</style>
