<script setup lang="ts">
import { useRouter } from 'vue-router'
import AdminPageStub from '@/components/admin/AdminPageStub.vue'

const router = useRouter()
</script>

<template>
  <AdminPageStub
    title="用户管理"
    description="当前只有管理员账号与游客匿名身份两类主体，尚未提供独立的用户列表接口。"
    action-label="打开旧版管理台"
    @action="router.push('/admin')"
  />
</template>
