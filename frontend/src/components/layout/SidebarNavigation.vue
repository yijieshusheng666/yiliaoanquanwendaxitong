<script setup lang="ts">
import { motion } from 'motion-v'
import { useRoute, useRouter } from 'vue-router'
import AppIcon from '@/components/AppIcon.vue'

withDefaults(defineProps<{
  mode?: 'responsive' | 'drawer'
}>(), {
  mode: 'responsive',
})

const route = useRoute()
const router = useRouter()

const navGroups = [
  {
    label: '工作台',
    items: [
      { title: '智能问答', icon: 'chatlinesquare', path: '/chat' },
      { title: '医疗知识', icon: 'book', path: '/knowledge' },
    ],
  },
  {
    label: '个人',
    items: [
      { title: '咨询记录', icon: 'clipboard', path: '/history' },
      { title: '我的收藏', icon: 'promotion', path: '/favorites' },
      { title: '个人中心', icon: 'userfilled', path: '/profile' },
    ],
  },
]

function isActive(path: string) {
  return route.path === path || route.path.startsWith(`${path}/`)
}

function itemDelay(groupIndex: number, itemIndex: number) {
  return 0.04 + groupIndex * 0.06 + itemIndex * 0.035
}
</script>

<template>
  <nav class="side-nav" :class="`mode-${mode}`" aria-label="功能导航">
    <section v-for="(group, gi) in navGroups" :key="group.label" class="nav-group">
      <p class="nav-group-label">{{ group.label }}</p>
      <motion.button
        v-for="(item, ii) in group.items"
        :key="item.path"
        type="button"
        class="nav-item"
        :class="{ active: isActive(item.path) }"
        :aria-current="isActive(item.path) ? 'page' : undefined"
        :title="item.title"
        :initial="{ opacity: 0, y: 6 }"
        :animate="{ opacity: 1, y: 0 }"
        :while-hover="{ x: 2 }"
        :while-tap="{ scale: 0.985 }"
        :transition="{ duration: 0.34, delay: itemDelay(gi, ii), ease: [0.22, 1, 0.36, 1] }"
        @click="router.push(item.path)"
      >
        <span class="nav-icon"><AppIcon :name="item.icon" :size="18" /></span>
        <span class="nav-label">{{ item.title }}</span>
      </motion.button>
    </section>
  </nav>
</template>

<style scoped>
.side-nav {
  display: flex;
  flex: 1;
  min-height: 0;
  flex-direction: column;
  gap: 14px;
  overflow-y: auto;
  padding: 0 8px;
}

.nav-group {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.nav-group-label {
  padding: 8px 10px 4px;
  font-size: 12px;
  font-weight: 500;
  color: #8b8b86;
}

.nav-item {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  height: 40px;
  padding: 0 10px;
  border: 0;
  border-radius: 10px;
  background: transparent;
  color: #3a3a37;
  font-size: 14px;
  font-weight: 500;
  text-align: left;
  cursor: pointer;
  transition: background-color 0.18s ease, color 0.18s ease;
}

.nav-item:hover {
  background: rgba(0, 0, 0, 0.04);
  color: var(--ink);
}

.nav-item.active {
  background: #ececeb;
  color: var(--ink);
  font-weight: 600;
}

.nav-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 20px;
  flex-shrink: 0;
}

.nav-icon :deep(img) {
  filter: grayscale(1) brightness(0.36);
  opacity: 0.82;
}

.nav-label {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.mode-drawer {
  flex: none;
  overflow: visible;
  gap: 12px;
  padding: 0 12px;
}

@media (max-width: 768px) {
  .mode-responsive {
    flex-direction: row;
    flex: 1;
    gap: 0;
    overflow: visible;
    padding: 0;
  }
  .mode-responsive .nav-group {
    display: contents;
  }
  .mode-responsive .nav-group-label {
    display: none;
  }
  .mode-responsive .nav-item {
    flex: 1;
    height: 52px;
    flex-direction: column;
    justify-content: center;
    gap: 2px;
    padding: 0;
    border-radius: 0;
    font-size: 10px;
    text-align: center;
  }
  .mode-responsive .nav-item.active {
    background: transparent;
    color: var(--ink);
    font-weight: 600;
  }
  .mode-responsive .nav-icon {
    width: auto;
  }
}
</style>
