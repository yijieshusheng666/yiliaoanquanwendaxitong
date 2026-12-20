<script setup lang="ts">
withDefaults(defineProps<{ size?: number }>(), { size: 20 })
</script>

<template>
  <!-- 品牌标记：紫色 C 形开口环 + 右上黑色圆点（按参考稿绘制） -->
  <svg
    :width="size"
    :height="size"
    viewBox="0 0 24 24"
    fill="none"
    aria-hidden="true"
    class="brand-mark"
  >
    <path
      d="M17.5 16.8a7.4 7.4 0 1 1 .1-9.6"
      stroke="#5B4BE8"
      stroke-width="4.6"
      stroke-linecap="round"
    />
    <circle cx="18.4" cy="5.2" r="3.2" fill="#FFFFFF" stroke="#17171B" stroke-width="2.6" />
  </svg>
</template>

<style scoped>
.brand-mark {
  flex-shrink: 0;
  display: block;
}
</style>
