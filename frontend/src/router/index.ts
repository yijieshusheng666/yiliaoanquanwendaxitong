import { createRouter, createWebHistory } from 'vue-router'
import UserLayout from '@/layouts/UserLayout.vue'
import AdminLayout from '@/layouts/AdminLayout.vue'
import { useAuthStore } from '@/stores/auth'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    {
      path: '/login',
      name: 'login',
      component: () => import('@/views/LoginView.vue'),
    },
    {
      path: '/',
      component: UserLayout,
      children: [
        {
          path: '',
          redirect: '/chat',
        },
        {
          path: 'chat',
          name: 'chat',
          component: () => import('@/views/ChatView.vue'),
        },
        {
          path: 'knowledge',
          name: 'knowledge',
          component: () => import('@/views/knowledge/KnowledgeHomeView.vue'),
        },
        {
          path: 'knowledge/medical',
          name: 'knowledge-medical',
          component: () => import('@/views/knowledge/MedicalKnowledgeView.vue'),
        },
        {
          path: 'knowledge/drugs',
          name: 'knowledge-drugs',
          component: () => import('@/views/knowledge/DrugKnowledgeView.vue'),
        },
        {
          path: 'knowledge/documents/:id',
          name: 'document-detail',
          component: () => import('@/views/knowledge/DocumentDetailView.vue'),
        },
        {
          path: 'knowledge/documents/:id/read',
          name: 'document-reader',
          component: () => import('@/views/knowledge/DocumentReaderView.vue'),
        },
        {
          path: 'history',
          name: 'history',
          component: () => import('@/views/history/HistoryView.vue'),
        },
        {
          path: 'favorites',
          name: 'favorites',
          component: () => import('@/views/favorites/FavoritesView.vue'),
        },
        {
          path: 'profile',
          name: 'profile',
          component: () => import('@/views/profile/ProfileView.vue'),
        },
      ],
    },
    // 保留现有 /admin 管理台，避免旧入口和既有工作方式被破坏。
    {
      path: '/admin',
      name: 'admin',
      component: () => import('@/views/AdminView.vue'),
      meta: { requiresAdmin: true },
    },
    {
      path: '/admin',
      component: AdminLayout,
      meta: { requiresAdmin: true },
      children: [
        {
          path: 'dashboard',
          name: 'admin-dashboard',
          component: () => import('@/views/admin/DashboardView.vue'),
        },
        {
          path: 'users',
          name: 'admin-users',
          component: () => import('@/views/admin/UsersView.vue'),
        },
        {
          path: 'models',
          name: 'admin-models',
          component: () => import('@/views/admin/ModelsView.vue'),
        },
        {
          path: 'knowledge',
          name: 'admin-knowledge',
          component: () => import('@/views/admin/KnowledgeAdminView.vue'),
        },
        {
          path: 'monitor',
          name: 'admin-monitor',
          component: () => import('@/views/admin/MonitorView.vue'),
        },
        {
          path: 'audit',
          name: 'admin-audit',
          component: () => import('@/views/admin/AuditView.vue'),
        },
        {
          path: 'settings',
          name: 'admin-settings',
          component: () => import('@/views/admin/SettingsView.vue'),
        },
      ],
    },
  ],
})

router.beforeEach(async (to) => {
  if (!to.meta.requiresAdmin) return true
  const auth = useAuthStore()
  const ok = await auth.validate()
  if (!ok) {
    return { path: '/login', query: { redirect: to.fullPath } }
  }
  return true
})

export default router
