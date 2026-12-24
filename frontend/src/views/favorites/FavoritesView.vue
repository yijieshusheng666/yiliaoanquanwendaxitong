<script setup lang="ts">
import { motion } from 'motion-v'
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import AppIcon from '@/components/AppIcon.vue'
import ActionConfirmDialog from '@/components/ActionConfirmDialog.vue'
import { listFavorites, removeFavorite, type FavoriteItem } from '@/api/product'

const router = useRouter()
const items = ref<FavoriteItem[]>([])
const loading = ref(false)
const error = ref('')
const expanded = ref<Record<string, boolean>>({})

function fmtTime(ts: number) {
  const date = new Date(ts * 1000)
  if (Number.isNaN(date.getTime())) return ''
  return date.toLocaleString('zh-CN', {
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  })
}

function toggle(id: string) {
  expanded.value[id] = !expanded.value[id]
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    items.value = (await listFavorites()).items
  } catch (e) {
    error.value = e instanceof Error ? e.message : '收藏加载失败'
  } finally {
    loading.value = false
  }
}

const pendingItem = ref<FavoriteItem | null>(null)
const removing = ref(false)
const removeError = ref('')

function askRemove(item: FavoriteItem) {
  removeError.value = ''
  pendingItem.value = item
}

async function remove() {
  const item = pendingItem.value
  if (!item || removing.value) return
  removing.value = true
  removeError.value = ''
  try {
    await removeFavorite(item.message_id)
    items.value = items.value.filter((row) => row.message_id !== item.message_id)
    pendingItem.value = null
  } catch {
    removeError.value = '取消收藏失败，请重试。'
  } finally {
    removing.value = false
  }
}

onMounted(load)
</script>

<template>
  <motion.div class="favorites-page" :initial="{ opacity: 0, y: 8 }" :animate="{ opacity: 1, y: 0 }" :transition="{ duration: 0.38, ease: [0.22, 1, 0.36, 1] }">
    <header class="page-head">
      <div>
        <p class="eyebrow">收藏内容 · 随时复核</p>
        <h1>我的收藏</h1>
        <p class="page-desc">保存需要再次核对的回答，保留原文内容以便回看。</p>
      </div>
      <span class="chip chip--accent"><span class="dot" aria-hidden="true"></span>{{ items.length }} 条收藏</span>
    </header>

    <section v-if="loading" class="favorites-card glass-card" aria-hidden="true">
      <div v-for="i in 3" :key="i" class="skeleton-row">
        <span class="sk-icon"></span>
        <div class="sk-copy">
          <span class="sk-line" :style="{ width: i === 2 ? '34%' : '48%' }"></span>
          <span class="sk-line"></span>
          <span class="sk-line short"></span>
        </div>
      </div>
    </section>

    <section v-else-if="error" class="state-panel glass-card is-error">
      <p>{{ error }}</p>
      <button class="btn-ghost" type="button" @click="load">重新加载</button>
    </section>

    <section v-else-if="!items.length" class="state-panel glass-card">
      <span class="state-icon"><AppIcon name="promotion" :size="20" /></span>
      <p>还没有收藏的回答</p>
      <span class="state-sub">在问答页点击回答下方的「收藏」，重要内容会保存在这里。</span>
      <button class="btn-black" type="button" @click="router.push('/chat')">去提问</button>
    </section>

    <ul v-else class="favorites-card glass-card">
      <li v-for="item in items" :key="item.id" class="favorite-row">
        <span class="row-icon"><AppIcon name="promotion" :size="16" /></span>
        <div class="row-main">
          <div class="row-head">
            <strong>{{ item.title || '用药咨询' }}</strong>
            <span class="row-time">{{ fmtTime(item.created_at) }}</span>
          </div>
          <p :id="`favorite-content-${item.id}`" class="row-content" :class="{ expanded: expanded[item.id] }">
            {{ item.content }}
          </p>
          <button
            v-if="item.content.length > 120"
            type="button"
            class="expand-btn"
            :aria-expanded="!!expanded[item.id]"
            :aria-controls="`favorite-content-${item.id}`"
            @click="toggle(item.id)"
          >
            {{ expanded[item.id] ? '收起' : '展开全文' }}
          </button>
        </div>
        <button
          type="button"
          class="row-del"
          :aria-label="`取消收藏：${item.title || '用药咨询'}`"
          aria-haspopup="dialog"
          @click="askRemove(item)"
        >
          取消收藏
        </button>
      </li>
    </ul>
  </motion.div>
  <ActionConfirmDialog
    v-if="pendingItem"
    action="unfavorite"
    :subject="pendingItem.content.replace(/^[#*\s]+/, '').slice(0, 140) || pendingItem.title"
    :busy="removing"
    :error="removeError"
    @cancel="pendingItem = null"
    @confirm="remove"
  />
</template>

<style scoped>
.favorites-page {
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

.favorites-card {
  margin-top: var(--space-6);
  padding: 0;
  overflow: hidden;
  list-style: none;
}

.favorite-row {
  display: grid;
  grid-template-columns: 36px minmax(0, 1fr) auto;
  align-items: start;
  gap: var(--space-3);
  padding: var(--space-4) var(--space-5);
  border-bottom: 1px solid var(--line);
  transition: background-color var(--duration-2) var(--ease-out);
}

.favorite-row:last-child {
  border-bottom: 0;
}

.favorite-row:hover {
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
  min-width: 0;
}

.row-head {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  justify-content: space-between;
  gap: var(--space-2);
}

.row-head strong {
  font-size: var(--text-13);
  font-weight: 600;
  color: var(--ink);
}

.row-time {
  font-size: var(--text-11);
  color: var(--ink-4);
}

.row-content {
  display: -webkit-box;
  margin-top: var(--space-2);
  overflow: hidden;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 3;
  font-size: var(--text-13);
  line-height: 1.8;
  color: var(--ink-2);
  white-space: pre-wrap;
  word-break: break-word;
}

.row-content.expanded {
  display: block;
  overflow: visible;
}

.expand-btn {
  appearance: none;
  margin-top: var(--space-2);
  padding: 0;
  border: 0;
  background: none;
  color: var(--accent-hover);
  font-size: var(--text-12);
  cursor: pointer;
}

.expand-btn:hover {
  text-decoration: underline;
  text-underline-offset: 3px;
}

.row-del {
  appearance: none;
  flex-shrink: 0;
  padding: 6px 10px;
  border: 1px solid var(--line);
  border-radius: var(--radius-6);
  background: var(--surface);
  color: var(--ink-3);
  font-size: var(--text-12);
  cursor: pointer;
  transition: border-color var(--duration-2) var(--ease-out),
    color var(--duration-2) var(--ease-out),
    background-color var(--duration-2) var(--ease-out);
}

.row-del:hover {
  border-color: var(--danger-line);
  background: var(--danger-soft);
  color: var(--danger);
}

.state-panel {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: var(--space-2);
  margin-top: var(--space-6);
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
  border-color: var(--danger-line);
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
  align-items: flex-start;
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
  width: 26%;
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
  .favorites-page {
    padding: var(--space-5) var(--space-4) var(--space-10);
  }
  .page-head h1 {
    font-size: var(--text-20);
  }
  .page-head .chip {
    display: none;
  }
  .favorite-row {
    grid-template-columns: 36px minmax(0, 1fr);
    padding: var(--space-4);
  }
  .row-del {
    grid-column: 2;
    justify-self: start;
  }
}
</style>
