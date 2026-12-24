<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import AppIcon from '@/components/AppIcon.vue'
import ActionConfirmDialog from '@/components/ActionConfirmDialog.vue'
import BrandMark from '@/components/BrandMark.vue'
import SidebarNavigation from '@/components/layout/SidebarNavigation.vue'
import { useAuthStore } from '@/stores/auth'
import { useConversationStore } from '@/stores/conversations'
import type { Conversation } from '@/types'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const conv = useConversationStore()

const displayName = computed(() => (auth.isAdmin ? auth.username || 'admin' : '访客'))
const displayDesc = computed(() => (auth.isAdmin ? '后台权限' : '体验模式'))
const avatarLetter = computed(() => displayName.value.slice(0, 1).toUpperCase())
const adminLabel = computed(() => (auth.isAdmin ? '管理后台' : '管理员登录'))

function timeLabel(c: Conversation) {
  const d = new Date((c.updated_at || 0) * 1000)
  if (Number.isNaN(d.getTime())) return ''
  const startOfToday = new Date().setHours(0, 0, 0, 0)
  if (d.getTime() >= startOfToday) {
    return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
  }
  return `${d.getMonth() + 1} 月 ${d.getDate()} 日`
}

async function startNewSession() {
  try {
    const id = await conv.newSession()
    if (route.path !== '/chat' || String(route.query.session_id || '') !== id) {
      await router.push({ path: '/chat', query: { session_id: id } })
    }
  } catch {
    ElMessage.warning('会话创建失败，请检查网络后重试')
  }
}

const pendingSession = ref<Conversation | null>(null)

function restoreSession() {
  const item = pendingSession.value
  if (!item) return
  pendingSession.value = null
  router.push({ path: '/chat', query: { session_id: item.id } })
}

function switchSession(item: Conversation) {
  if (route.path === '/chat' && route.query.session_id === item.id) return
  pendingSession.value = item
}

async function removeSession(c: Conversation) {
  try {
    await conv.remove(c.id)
    if (route.path === '/chat' && String(route.query.session_id || '') === c.id) {
      await router.replace('/chat')
    }
  } catch {
    ElMessage.error('删除失败')
  }
}

function goAdmin() {
  auth.restore()
  router.push(auth.isAdmin ? '/admin' : '/login')
}

onMounted(async () => {
  auth.restore()
  await conv.fetch()
})
</script>

<template>
  <!-- 桌面端：所有模块共用同一条固定侧栏 -->
  <aside class="ws-sidebar hidden md:flex" aria-label="导航与会话">
    <div class="ws-brand">
      <a class="ws-brand-link" href="/chat" aria-label="返回智能问答" @click.prevent="router.push('/chat')">
        <BrandMark :size="24" />
        <span class="ws-brand-text">
          <strong>医疗安全问答</strong>
          <span>用药咨询工作台</span>
        </span>
      </a>
      <span class="ws-pill">说明书库</span>
    </div>

    <div class="ws-top">
      <button class="ws-new-session" type="button" @click="startNewSession">
        <svg width="18" height="18" viewBox="0 0 18 18" fill="none" aria-hidden="true">
          <circle cx="9" cy="9" r="7" stroke="currentColor" stroke-width="1.4" />
          <path d="M9 6v6M6 9h6" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" />
        </svg>
        <span>新建会话</span>
      </button>
    </div>

    <SidebarNavigation mode="drawer" />

    <div class="ws-search-wrap">
      <input
        v-model="conv.query"
        class="field ws-search"
        type="search"
        placeholder="搜索会话"
        aria-label="搜索会话"
      />
      <button
        v-if="conv.query"
        class="ws-search-clear"
        type="button"
        aria-label="清除搜索"
        @click="conv.query = ''"
      >
        ×
      </button>
    </div>

    <p class="ws-label">会话记录</p>

    <nav class="ws-sessions" aria-label="会话记录">
      <template v-for="group in conv.groups" :key="group.label">
        <p class="ws-group-label">{{ group.label }}</p>
        <div
          v-for="c in group.items"
          :key="c.id"
          class="ws-session"
          :class="{ active: c.id === conv.activeId }"
          role="button"
          tabindex="0"
          :title="timeLabel(c)"
          @click="switchSession(c)"
          aria-haspopup="dialog"
          @keydown.enter.self="switchSession(c)"
          @keydown.space.self.prevent="switchSession(c)"
        >
          <span class="ws-session-title">{{ c.title }}</span>
          <span class="ws-session-time">{{ timeLabel(c) }}</span>
          <button
            class="ws-session-del"
            type="button"
            aria-label="删除会话"
            @click.stop="removeSession(c)"
          >
            <AppIcon name="delete" :size="14" />
          </button>
        </div>
      </template>
      <div v-if="!conv.conversations.length" class="ws-empty">
        <p>暂无历史会话</p>
        <span>提问后会自动保存在这里</span>
      </div>
      <div v-else-if="!conv.groups.length" class="ws-empty">
        <p>没有匹配的会话</p>
        <button class="ws-clear" type="button" @click="conv.query = ''">清除搜索</button>
      </div>
    </nav>

    <div class="ws-foot">
      <div class="ws-foot-row">
        <span class="ws-avatar">{{ avatarLetter }}</span>
        <div class="ws-identity">
          <span class="ws-name">{{ displayName }}</span>
          <span class="ws-desc">{{ displayDesc }}</span>
        </div>
        <button
          class="ws-admin"
          type="button"
          :aria-label="adminLabel"
          :title="adminLabel"
          @click="goAdmin"
        >
          <AppIcon name="shield" :size="15" />
        </button>
      </div>
    </div>
  </aside>

  <!-- 移动端：固定底部导航 -->
  <div class="order-2 flex h-[58px] w-full shrink-0 items-center border-t border-[#e7e7e4] bg-[#f7f7f5] md:hidden">
    <SidebarNavigation mode="responsive" />
  </div>
  <ActionConfirmDialog
    v-if="pendingSession"
    action="restore"
    :subject="pendingSession.title || '未命名会话'"
    @cancel="pendingSession = null"
    @confirm="restoreSession"
  />
</template>

<style scoped>
.ws-sidebar {
  width: 240px;
  height: 100%;
  min-height: 0;
  flex-shrink: 0;
  flex-direction: column;
  overflow: hidden;
  border-right: 1px solid #e7e7e4;
  background: #f7f7f5;
}

.ws-brand {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
  margin: 0 12px 8px;
  padding: 12px 4px 8px;
}

.ws-brand-link {
  display: flex;
  flex: 1;
  align-items: center;
  gap: 10px;
  min-width: 0;
}

.ws-brand-text {
  display: flex;
  min-width: 0;
  flex-direction: column;
  gap: 2px;
}

.ws-brand-text strong {
  font-size: 16px;
  font-weight: 700;
  line-height: 1.2;
  letter-spacing: -0.02em;
  color: var(--ink);
}

.ws-brand-text span {
  font-size: var(--text-11);
  color: #8b8b86;
}

.ws-pill {
  display: inline-flex;
  flex-shrink: 0;
  align-items: center;
  height: 22px;
  padding: 0 8px;
  border-radius: var(--radius-full);
  background: #ececeb;
  color: #5f5f5a;
  font-size: 10px;
  font-weight: 500;
  white-space: nowrap;
}

.ws-top {
  flex-shrink: 0;
  padding: 0 12px 8px;
}

.ws-new-session {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  height: 40px;
  padding: 0 10px;
  border: 0;
  border-radius: 10px;
  background: #efefed;
  color: var(--ink);
  font-size: 14px;
  font-weight: 600;
  text-align: left;
  cursor: pointer;
  transition: background-color 0.18s ease;
}

.ws-new-session:hover {
  background: #e8e8e5;
}

.ws-search-wrap {
  position: relative;
  flex-shrink: 0;
  margin-top: 4px;
  padding: 0 12px 8px;
}

.ws-search {
  height: 34px;
  padding-right: 28px;
  border-color: #e3e3df;
  border-radius: 10px;
  background: #fff;
  font-size: var(--text-12);
}

.ws-search::-webkit-search-cancel-button {
  display: none;
}

.ws-search-clear {
  position: absolute;
  top: 7px;
  right: 18px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 20px;
  height: 20px;
  padding: 0;
  border: 0;
  border-radius: 4px;
  background: transparent;
  color: var(--ink-3);
  cursor: pointer;
}

.ws-search-clear:hover {
  background: #f0f0ed;
  color: var(--ink);
}

.ws-label {
  flex-shrink: 0;
  padding: 8px 22px 4px;
  font-size: 12px;
  font-weight: 500;
  color: #8b8b86;
}

.ws-sessions {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  overscroll-behavior: contain;
  padding: 0 8px 8px;
}

.ws-group-label {
  padding: 10px 10px 2px;
  font-size: var(--text-11);
  color: #8b8b86;
}

.ws-session {
  position: relative;
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: center;
  column-gap: 8px;
  height: 36px;
  padding: 0 10px;
  border-radius: 8px;
  cursor: pointer;
  transition: background-color 0.18s ease;
}

.ws-session:hover {
  background: rgba(0, 0, 0, 0.04);
}

.ws-session.active {
  background: #ebebe9;
}

.ws-session-title {
  overflow: hidden;
  font-size: var(--text-13);
  color: #3a3a37;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.ws-session.active .ws-session-title {
  color: var(--ink);
  font-weight: 600;
}

.ws-session-time {
  flex-shrink: 0;
  font-size: 10px;
  color: var(--ink-4);
  transition: opacity 0.16s ease;
}

.ws-session-del {
  position: absolute;
  top: 50%;
  right: 6px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  padding: 0;
  border: 0;
  border-radius: 6px;
  background: transparent;
  cursor: pointer;
  opacity: 0;
  transform: translateY(-50%);
  transition: opacity 0.16s ease, background-color 0.16s ease;
}

.ws-session-del :deep(img) {
  filter: grayscale(1) brightness(0.4);
}

.ws-session:hover .ws-session-time {
  opacity: 0;
}

.ws-session:hover .ws-session-del {
  opacity: 0.7;
}

.ws-session-del:hover {
  background: rgba(0, 0, 0, 0.06);
  opacity: 1;
}

.ws-empty {
  padding: 16px 10px;
  font-size: var(--text-12);
  color: #8b8b86;
}

.ws-empty p {
  margin: 0;
}

.ws-empty span {
  display: block;
  margin-top: 4px;
  font-size: var(--text-11);
  color: var(--ink-4);
}

.ws-clear {
  appearance: none;
  margin-top: 8px;
  padding: 0;
  border: 0;
  background: none;
  color: var(--ink-2);
  font-size: var(--text-12);
  cursor: pointer;
  text-decoration: underline;
  text-underline-offset: 3px;
}

.ws-foot {
  flex-shrink: 0;
  border-top: 1px solid #e7e7e4;
  padding: 12px;
}

.ws-foot-row {
  display: flex;
  align-items: center;
  gap: 10px;
}

.ws-avatar {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  flex-shrink: 0;
  border-radius: var(--radius-full);
  background: #1fa36b;
  color: #fff;
  font-size: var(--text-12);
  font-weight: 600;
}

.ws-identity {
  display: flex;
  flex: 1;
  min-width: 0;
  flex-direction: column;
  gap: 2px;
}

.ws-name {
  overflow: hidden;
  font-size: var(--text-13);
  font-weight: 600;
  line-height: 1.3;
  color: var(--ink);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.ws-desc {
  overflow: hidden;
  font-size: var(--text-11);
  color: #8b8b86;
  line-height: 1.4;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.ws-admin {
  display: inline-flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  padding: 0;
  border: 0;
  border-radius: 8px;
  background: transparent;
  color: #5f5f5a;
  cursor: pointer;
  transition: background-color 0.18s ease, color 0.18s ease;
}

.ws-admin :deep(img) {
  filter: grayscale(1) brightness(0.4);
}

.ws-admin:hover {
  background: #ececeb;
  color: var(--ink);
}
</style>
