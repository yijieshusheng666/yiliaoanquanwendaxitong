<script setup lang="ts">
import KnowledgeSearchPanel from '@/components/knowledge/KnowledgeSearchPanel.vue'
</script>

<template>
  <KnowledgeSearchPanel
    title="药品知识"
    description="按药品名称检索说明书、禁忌与药物相互作用章节。"
    :suggestions="['布洛芬', '阿司匹林', '对乙酰氨基酚', '药物相互作用']"
  />
</template>
