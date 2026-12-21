<script setup lang="ts">
import { motion } from 'motion-v'
import { computed, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import AppIcon from '@/components/AppIcon.vue'
import { useAuthStore } from '@/stores/auth'

const router = useRouter()
const auth = useAuthStore()

const displayName = computed(() => {
  auth.restore()
  return auth.isLoggedIn ? auth.username : '游客用户'
})

const roleLabel = computed(() => (auth.isAdmin ? '管理员' : '普通用户'))
const adminLabel = computed(() => (auth.isAdmin ? '管理后台' : '管理员登录'))
const identityNote = computed(() =>
  auth.isLoggedIn ? '已使用管理员账号登录' : '由浏览器匿名 Cookie 标识',
)

const quickLinks = [
  {
    title: '咨询记录',
    desc: '查看并恢复历史问答上下文',
    icon: 'clipboard',
    path: '/history',
  },
  {
    title: '我的收藏',
    desc: '回看已保存的回答内容',
    icon: 'promotion',
    path: '/favorites',
  },
]

onMounted(() => auth.restore())

function goAdmin() {
  auth.restore()
  router.push(auth.isAdmin ? '/admin' : '/login')
}
</script>

<template>
  <motion.div class="profile-page" :initial="{ opacity: 0, y: 8 }" :animate="{ opacity: 1, y: 0 }" :transition="{ duration: 0.38, ease: [0.22, 1, 0.36, 1] }">
    <header class="page-head">
      <div>
        <p class="eyebrow">个人中心 · 访问身份</p>
        <h1>个人中心</h1>
        <p class="page-desc">查看当前访问身份、数据隔离说明与常用入口。</p>
      </div>
    </header>

    <section class="identity-card glass-card">
      <span class="avatar" aria-hidden="true"><AppIcon name="userfilled" :size="22" /></span>
      <div class="identity-main">
        <strong>{{ displayName }}</strong>
        <span>{{ identityNote }}</span>
      </div>
      <span class="chip" :class="auth.isAdmin ? 'chip--ok' : 'chip--accent'">
        <span class="dot" aria-hidden="true"></span>{{ roleLabel }}
      </span>
    </section>

    <section class="panel glass-card" aria-labelledby="account-title">
      <header class="panel-head">
        <h2 id="account-title">账号与数据</h2>
        <p>游客无需登录，会话与收藏按浏览器匿名身份隔离。</p>
      </header>
      <div class="setting-row">
        <div class="setting-copy">
          <strong>当前身份</strong>
          <span>{{ identityNote }}</span>
        </div>
        <span class="setting-value">{{ auth.isLoggedIn ? auth.username : '匿名访客' }}</span>
      </div>
      <div class="setting-row">
        <div class="setting-copy">
          <strong>后台权限</strong>
          <span>管理后台用于说明书、模型与反馈审核</span>
        </div>
        <span class="chip" :class="auth.isAdmin ? 'chip--ok' : ''">{{ roleLabel }}</span>
      </div>
      <div class="setting-row">
        <div class="setting-copy">
          <strong>数据隔离</strong>
          <span>清理浏览器数据会导致游客身份重置</span>
        </div>
        <span class="chip chip--ok"><span class="dot" aria-hidden="true"></span>已启用</span>
      </div>
    </section>

    <section class="panel glass-card" aria-labelledby="links-title">
      <header class="panel-head">
        <h2 id="links-title">快捷入口</h2>
        <p>继续查看历史内容或进入管理后台。</p>
      </header>
      <button
        v-for="link in quickLinks"
        :key="link.path"
        type="button"
        class="link-row"
        @click="router.push(link.path)"
      >
        <span class="link-icon"><AppIcon :name="link.icon" :size="16" /></span>
        <span class="link-copy">
          <strong>{{ link.title }}</strong>
          <span>{{ link.desc }}</span>
        </span>
        <span class="link-arrow" aria-hidden="true">→</span>
      </button>
      <button type="button" class="link-row" @click="goAdmin">
        <span class="link-icon"><AppIcon name="shield" :size="16" /></span>
        <span class="link-copy">
          <strong>{{ adminLabel }}</strong>
          <span>文档、模型与反馈审核</span>
        </span>
        <span class="link-arrow" aria-hidden="true">→</span>
      </button>
    </section>

    <p class="profile-note">内容仅供参考，不构成医疗建议。</p>
  </motion.div>
</template>

<style scoped>
.profile-page {
  max-width: 880px;
  margin: 0 auto;
  padding: var(--space-8) var(--space-8) var(--space-12);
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

.identity-card {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  margin-top: var(--space-6);
  padding: var(--space-4) var(--space-5);
}

.avatar {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 44px;
  height: 44px;
  flex-shrink: 0;
  border: 1px solid var(--line);
  border-radius: var(--radius-full);
  background: var(--surface-2);
}

.identity-main {
  display: flex;
  flex: 1;
  min-width: 0;
  flex-direction: column;
  gap: 2px;
}

.identity-main strong {
  overflow: hidden;
  font-size: var(--text-14);
  font-weight: 600;
  color: var(--ink);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.identity-main span {
  font-size: var(--text-12);
  color: var(--ink-3);
}

.panel {
  margin-top: var(--space-4);
  overflow: hidden;
}

.panel-head {
  padding: var(--space-4) var(--space-5);
  border-bottom: 1px solid var(--line);
}

.panel-head h2 {
  font-size: var(--text-15);
  font-weight: 600;
}

.panel-head p {
  margin-top: 2px;
  font-size: var(--text-12);
  color: var(--ink-3);
}

.setting-row,
.link-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-4);
  padding: var(--space-4) var(--space-5);
  border-bottom: 1px solid var(--line);
}

.setting-row:last-child,
.link-row:last-child {
  border-bottom: 0;
}

.setting-copy,
.link-copy {
  display: flex;
  min-width: 0;
  flex-direction: column;
  gap: 2px;
  text-align: left;
}

.setting-copy strong,
.link-copy strong {
  font-size: var(--text-13);
  font-weight: 600;
  color: var(--ink);
}

.setting-copy span,
.link-copy span {
  font-size: var(--text-12);
  line-height: 1.6;
  color: var(--ink-3);
}

.setting-value {
  flex-shrink: 0;
  max-width: 45%;
  overflow: hidden;
  font-size: var(--text-12);
  color: var(--ink-2);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.link-row {
  width: 100%;
  border: 0;
  border-bottom: 1px solid var(--line);
  background: transparent;
  cursor: pointer;
  transition: background-color var(--duration-2) var(--ease-out);
}

.link-row:hover {
  background: var(--canvas-2);
}

.link-row:last-child {
  border-bottom: 0;
}

.link-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 34px;
  height: 34px;
  flex-shrink: 0;
  border: 1px solid var(--line);
  border-radius: var(--radius-8);
  background: var(--surface-2);
}

.link-copy {
  flex: 1;
}

.link-arrow {
  flex-shrink: 0;
  color: var(--ink-4);
  font-size: var(--text-13);
  transition: transform var(--duration-2) var(--ease-out);
}

.link-row:hover .link-arrow {
  transform: translateX(2px);
}

.profile-note {
  margin-top: var(--space-5);
  font-size: var(--text-11);
  color: var(--ink-4);
}

@media (max-width: 768px) {
  .profile-page {
    padding: var(--space-5) var(--space-4) var(--space-10);
  }
  .page-head h1 {
    font-size: var(--text-20);
  }
  .identity-card {
    padding: var(--space-4);
  }
  .setting-row,
  .link-row {
    padding: var(--space-4);
  }
  .setting-row {
    align-items: flex-start;
    flex-direction: column;
    gap: var(--space-2);
  }
  .setting-value {
    max-width: 100%;
  }
}
</style>
