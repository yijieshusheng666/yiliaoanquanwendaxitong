<script setup lang="ts">
import { useRouter } from 'vue-router'
import AdminPageStub from '@/components/admin/AdminPageStub.vue'

const router = useRouter()
</script>

<template>
  <AdminPageStub
    title="系统配置"
    description="模型协议、密钥与后台口令仍在现有管理台配置，避免两套表单同时写同一份数据。"
    action-label="打开旧版管理台"
    @action="router.push('/admin')"
  />
</template>
