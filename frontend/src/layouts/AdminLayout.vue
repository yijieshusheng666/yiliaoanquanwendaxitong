<script setup lang="ts">
import { RouterView, useRoute, useRouter } from 'vue-router'
import AppIcon from '@/components/AppIcon.vue'

const route = useRoute()
const router = useRouter()

const menus = [
  { title: '仪表盘', icon: 'shield', path: '/admin/dashboard' },
  { title: '用户', icon: 'userfilled', path: '/admin/users' },
  { title: '模型', icon: 'zap', path: '/admin/models' },
  { title: '知识库', icon: 'book', path: '/admin/knowledge' },
  { title: '监控', icon: 'refresh', path: '/admin/monitor' },
  { title: '审计', icon: 'clipboard', path: '/admin/audit' },
  { title: '配置', icon: 'document', path: '/admin/settings' },
]
</script>

<template>
  <div class="admin-layout">
    <aside class="admin-sidebar" aria-label="管理后台导航">
      <div class="admin-brand">平台管理</div>
      <nav>
        <button
          v-for="item in menus"
          :key="item.path"
          type="button"
          class="admin-nav"
          :class="{ active: route.path.startsWith(item.path) }"
          @click="router.push(item.path)"
        >
          <AppIcon :name="item.icon" :size="16" />
          <span>{{ item.title }}</span>
        </button>
      </nav>
      <button class="admin-nav back" type="button" @click="router.push('/chat')">
        <AppIcon name="close" :size="16" />
        <span>返回用户端</span>
      </button>
    </aside>

    <main class="admin-main">
      <header class="admin-head">
        <strong>系统管理</strong>
        <button type="button" class="legacy-link" @click="router.push('/admin')">
          旧版管理台
        </button>
      </header>
      <section class="admin-content">
        <RouterView />
      </section>
    </main>
  </div>
</template>

<style scoped>
.admin-layout {
  display: flex;
  height: 100vh;
  overflow: hidden;
  background: var(--canvas);
}

.admin-sidebar {
  width: 200px;
  flex-shrink: 0;
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
  padding: var(--space-4) var(--space-3);
  border-right: 1px solid var(--line);
  background: var(--canvas-2);
}

.admin-brand {
  height: var(--size-40);
  padding: 0 var(--space-3);
  font-size: var(--text-14);
  font-weight: 600;
  line-height: var(--size-40);
}

.admin-sidebar nav {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: var(--space-1);
}

.admin-nav {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  width: 100%;
  height: var(--size-40);
  padding: 0 var(--space-3);
  border: 0;
  border-radius: var(--radius-6);
  background: transparent;
  color: var(--ink-2);
  font-size: var(--text-13);
  text-align: left;
  cursor: pointer;
}

.admin-nav:hover {
  background: var(--surface-3);
  color: var(--ink);
}

.admin-nav.active {
  background: var(--surface);
  color: var(--accent-hover);
  font-weight: 600;
}

.back {
  margin-top: auto;
}

.admin-main {
  display: flex;
  flex: 1;
  min-width: 0;
  flex-direction: column;
}

.admin-head {
  display: flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: space-between;
  height: var(--size-48);
  padding: 0 var(--space-6);
  border-bottom: 1px solid var(--line);
  background: var(--surface);
  font-size: var(--text-13);
}

.legacy-link {
  appearance: none;
  border: 0;
  background: none;
  color: var(--ink-3);
  font-size: var(--text-12);
  cursor: pointer;
}

.legacy-link:hover {
  color: var(--accent-hover);
}

.admin-content {
  flex: 1;
  min-height: 0;
  overflow: auto;
  padding: var(--space-8);
}

@media (max-width: 768px) {
  .admin-sidebar {
    width: 64px;
    padding: var(--space-3) 0;
    align-items: center;
  }
  .admin-brand {
    display: none;
  }
  .admin-nav {
    width: 56px;
    justify-content: center;
    padding: 0;
  }
  .admin-nav span {
    display: none;
  }
  .admin-content {
    padding: var(--space-4);
  }
}
</style>
