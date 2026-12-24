<script setup lang="ts">
import KnowledgeSearchPanel from '@/components/knowledge/KnowledgeSearchPanel.vue'
</script>

<template>
  <KnowledgeSearchPanel
    title="知识检索"
    description="按疾病、症状、检查与专业章节检索说明书资料。"
    :suggestions="['高血压', '糖尿病', '发热', '肝功能不全']"
  />
</template>
