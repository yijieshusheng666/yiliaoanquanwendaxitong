<script setup lang="ts">
import { computed } from 'vue'
import { RouterView, useRoute } from 'vue-router'
import AmbientScene from '@/components/layout/AmbientScene.vue'
import WorkspaceSidebar from '@/components/layout/WorkspaceSidebar.vue'

const route = useRoute()
const isChat = computed(() => route.path === '/chat' || route.path.startsWith('/chat/'))
</script>

<template>
  <div class="user-layout flex h-screen overflow-hidden bg-[var(--canvas)] max-md:flex-col">
    <WorkspaceSidebar />

    <main
      class="relative z-0 min-h-0 min-w-0 flex-1"
      :class="isChat ? 'overflow-hidden' : 'overflow-auto'"
    >
      <AmbientScene />
      <div class="relative z-[1]" :class="isChat ? 'h-full overflow-hidden' : 'min-h-full'">
        <RouterView />
      </div>
    </main>
  </div>
</template>
