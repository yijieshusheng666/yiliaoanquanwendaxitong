<script setup lang="ts">
import { useRouter } from 'vue-router'
import AdminPageStub from '@/components/admin/AdminPageStub.vue'

const router = useRouter()
</script>

<template>
  <AdminPageStub
    title="知识库管理"
    description="说明书录入、批量导入、索引重建与版本回滚继续使用现有管理台。"
    action-label="打开旧版管理台"
    @action="router.push('/admin')"
  />
</template>
