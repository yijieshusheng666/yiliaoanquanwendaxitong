<script setup lang="ts">
import { motion } from 'motion-v'
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import AppIcon from '@/components/AppIcon.vue'
import ActionConfirmDialog from '@/components/ActionConfirmDialog.vue'
import { listConversations } from '@/api/conversation'
import type { Conversation } from '@/types'

const router = useRouter()
const conversations = ref<Conversation[]>([])
const loading = ref(false)
const error = ref('')
const query = ref('')

const filtered = computed(() => {
  const keyword = query.value.trim().toLowerCase()
  if (!keyword) return conversations.value
  return conversations.value.filter((item) =>
    String(item.title || '').toLowerCase().includes(keyword),
  )
})

function fmtTime(ts: number) {
  const date = new Date(ts * 1000)
  if (Number.isNaN(date.getTime())) return '时间未知'
  return date.toLocaleString('zh-CN', {
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  })
}

const pendingSession = ref<Conversation | null>(null)

function restoreSession() {
  const item = pendingSession.value
  if (!item) return
  pendingSession.value = null
  router.push({ path: '/chat', query: { session_id: item.id } })
}

onMounted(async () => {
  loading.value = true
  try {
    const res = await listConversations()
    conversations.value = res.conversations
  } catch (e) {
    error.value = e instanceof Error ? e.message : '咨询记录加载失败'
  } finally {
    loading.value = false
  }
})
</script>

<template>
  <motion.div class="history-page" :initial="{ opacity: 0, y: 8 }" :animate="{ opacity: 1, y: 0 }" :transition="{ duration: 0.38, ease: [0.22, 1, 0.36, 1] }">
    <header class="page-head">
      <div>
        <p class="eyebrow">历史会话 · 上下文恢复</p>
        <h1>咨询记录</h1>
        <p class="page-desc">选择任意会话，恢复当时的问答上下文与引用来源。</p>
      </div>
      <span class="chip chip--accent"><span class="dot" aria-hidden="true"></span>{{ conversations.length }} 条会话</span>
    </header>

    <section class="history-card glass-card" aria-live="polite">
      <header class="list-head">
        <div>
          <h2>会话列表</h2>
          <p>按最近咨询时间排列</p>
        </div>
        <input
          v-model="query"
          class="field list-search"
          type="search"
          placeholder="搜索会话主题"
          aria-label="搜索会话主题"
        />
      </header>

      <div v-if="loading" class="skeleton-list" aria-hidden="true">
        <div v-for="i in 3" :key="i" class="skeleton-row">
          <span class="sk-icon"></span>
          <div class="sk-copy">
            <span class="sk-line" :style="{ width: i === 2 ? '38%' : '52%' }"></span>
            <span class="sk-line short"></span>
          </div>
        </div>
      </div>

      <div v-else-if="error" class="state-panel is-error">
        <p>{{ error }}</p>
      </div>

      <div v-else-if="!conversations.length" class="state-panel">
        <span class="state-icon"><AppIcon name="clipboard" :size="20" /></span>
        <p>还没有咨询记录</p>
        <span class="state-sub">发起一次用药咨询后，会话会自动保存在这里。</span>
        <button class="btn-black" type="button" @click="router.push('/chat')">开始咨询</button>
      </div>

      <div v-else-if="!filtered.length" class="state-panel">
        <p>没有匹配“{{ query.trim() }}”的会话</p>
        <button class="btn-ghost" type="button" @click="query = ''">清除搜索</button>
      </div>

      <ul v-else class="conversation-list">
        <li v-for="item in filtered" :key="item.id" class="conversation-row">
          <span class="row-icon"><AppIcon name="chatlinesquare" :size="16" /></span>
          <div class="row-main">
            <strong>{{ item.title || '未命名会话' }}</strong>
            <span>{{ fmtTime(item.updated_at) }} · {{ item.msg_count }} 条消息</span>
          </div>
          <button type="button" class="row-action" aria-haspopup="dialog" @click="pendingSession = item">
            恢复会话 <span aria-hidden="true">→</span>
          </button>
        </li>
      </ul>
    </section>
  </motion.div>
  <ActionConfirmDialog
    v-if="pendingSession"
    action="restore"
    :subject="pendingSession.title || '未命名会话'"
    @cancel="pendingSession = null"
    @confirm="restoreSession"
  />
</template>

<style scoped>
.history-page {
  max-width: 1080px;
  margin: 0 auto;
  padding: var(--space-8) var(--space-8) var(--space-12);
}

.page-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--space-5);
}

.eyebrow {
  font-family: var(--font-mono);
  font-size: var(--text-11);
  letter-spacing: var(--tracking-wide);
  color: var(--ink-4);
}

.page-head h1 {
  margin-top: var(--space-2);
  font-size: 24px;
  font-weight: 600;
  line-height: 1.25;
  letter-spacing: -0.02em;
}

.page-desc {
  max-width: 520px;
  margin-top: var(--space-2);
  font-size: var(--text-13);
  line-height: 1.7;
  color: var(--ink-2);
}

.page-head .chip {
  flex-shrink: 0;
}

.history-card {
  margin-top: var(--space-6);
  overflow: hidden;
}

.list-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-4);
  padding: var(--space-4) var(--space-5);
  border-bottom: 1px solid var(--line);
}

.list-head h2 {
  font-size: var(--text-15);
  font-weight: 600;
}

.list-head p {
  margin-top: 2px;
  font-size: var(--text-11);
  color: var(--ink-4);
}

.list-search {
  width: 240px;
  height: 36px;
  font-size: var(--text-12);
}

.conversation-row {
  display: grid;
  grid-template-columns: 36px minmax(0, 1fr) auto;
  align-items: center;
  gap: var(--space-3);
  padding: var(--space-4) var(--space-5);
  border-bottom: 1px solid var(--line);
  transition: background-color var(--duration-2) var(--ease-out);
}

.conversation-row:last-child {
  border-bottom: 0;
}

.conversation-row:hover {
  background: var(--canvas-2);
}

.row-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 36px;
  height: 36px;
  border: 1px solid var(--line);
  border-radius: var(--radius-8);
  background: var(--surface-2);
}

.row-main {
  display: flex;
  min-width: 0;
  flex-direction: column;
  gap: 3px;
}

.row-main strong {
  overflow: hidden;
  font-size: var(--text-13);
  font-weight: 600;
  color: var(--ink);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.row-main span {
  font-size: var(--text-12);
  color: var(--ink-3);
}

.row-action {
  appearance: none;
  flex-shrink: 0;
  padding: 6px 10px;
  border: 1px solid var(--line);
  border-radius: var(--radius-6);
  background: var(--surface);
  color: var(--ink-2);
  font-size: var(--text-12);
  cursor: pointer;
  transition: border-color var(--duration-2) var(--ease-out),
    color var(--duration-2) var(--ease-out),
    background-color var(--duration-2) var(--ease-out);
}

.row-action:hover {
  border-color: var(--line-strong);
  background: var(--canvas-2);
  color: var(--ink);
}

.state-panel {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: var(--space-2);
  padding: var(--space-10) var(--space-5);
  text-align: center;
  font-size: var(--text-13);
  color: var(--ink-2);
}

.state-panel .btn-black,
.state-panel .btn-ghost {
  margin-top: var(--space-3);
}

.state-panel.is-error {
  background: var(--danger-soft);
  color: var(--danger);
}

.state-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 44px;
  height: 44px;
  border: 1px solid var(--line);
  border-radius: var(--radius-full);
  background: var(--surface-2);
}

.state-sub {
  max-width: 420px;
  font-size: var(--text-12);
  line-height: 1.7;
  color: var(--ink-3);
}

.skeleton-row {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  padding: var(--space-4) var(--space-5);
  border-bottom: 1px solid var(--line);
}

.skeleton-row:last-child {
  border-bottom: 0;
}

.sk-icon {
  width: 36px;
  height: 36px;
  flex-shrink: 0;
  border-radius: var(--radius-8);
  background: var(--surface-2);
  animation: pulse 1.4s ease-in-out infinite;
}

.sk-copy {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: var(--space-2);
}

.sk-line {
  display: block;
  height: 12px;
  border-radius: var(--radius-full);
  background: var(--surface-2);
  animation: pulse 1.4s ease-in-out infinite;
}

.sk-line.short {
  width: 24%;
}

@keyframes pulse {
  0%,
  100% {
    opacity: 1;
  }
  50% {
    opacity: 0.45;
  }
}

@media (max-width: 768px) {
  .history-page {
    padding: var(--space-5) var(--space-4) var(--space-10);
  }
  .page-head h1 {
    font-size: var(--text-20);
  }
  .page-head .chip {
    display: none;
  }
  .list-head {
    flex-direction: column;
    align-items: stretch;
    gap: var(--space-3);
    padding: var(--space-4);
  }
  .list-search {
    width: 100%;
  }
  .conversation-row {
    grid-template-columns: 36px minmax(0, 1fr);
    padding: var(--space-4);
  }
  .row-action {
    grid-column: 2;
    justify-self: start;
  }
}
</style>
