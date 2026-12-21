<script setup lang="ts">
defineProps<{
  title: string
  description: string
  actionLabel?: string
}>()

const emit = defineEmits<{ (e: 'action'): void }>()
</script>

<template>
  <section class="stub-page">
    <h1>{{ title }}</h1>
    <p>{{ description }}</p>
    <p class="stub-note">
      该模块尚未接入独立的真实数据接口，暂不展示占位数字。继续复用现有管理台完成实际操作。
    </p>
    <button v-if="actionLabel" class="btn-ghost" type="button" @click="emit('action')">
      {{ actionLabel }}
    </button>
  </section>
</template>

<style scoped>
.stub-page {
  max-width: 720px;
  padding: var(--space-6);
  border: 1px solid var(--line);
  border-radius: var(--radius-12);
  background: var(--surface);
}

.stub-page h1 {
  font-size: var(--text-20);
  font-weight: 600;
}

.stub-page p {
  margin-top: var(--space-2);
  font-size: var(--text-13);
  line-height: 1.8;
  color: var(--ink-2);
}

.stub-note {
  color: var(--ink-3) !important;
}

.stub-page button {
  margin-top: var(--space-5);
}
</style>
