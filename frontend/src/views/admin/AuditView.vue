<script setup lang="ts">
import { useRouter } from 'vue-router'
import AdminPageStub from '@/components/admin/AdminPageStub.vue'

const router = useRouter()
</script>

<template>
  <AdminPageStub
    title="安全审计"
    description="审计记录由后端落盘；请先通过现有管理台的反馈审核处理争议回答。"
    action-label="打开反馈审核"
    @action="router.push('/admin')"
  />
</template>
