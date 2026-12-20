<script setup lang="ts">
import { computed, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import AppIcon from '@/components/AppIcon.vue'
import BrandMark from '@/components/BrandMark.vue'
import { useAuthStore } from '@/stores/auth'

const router = useRouter()
const auth = useAuthStore()

const isAdmin = computed(() => auth.isAdmin)

onMounted(() => auth.restore())

function enterChat() {
  router.push('/chat')
}

function enterAdmin() {
  router.push('/admin')
}

const capabilities = [
  {
    title: '急症护栏',
    desc: '识别胸痛、昏迷等急症信号，先引导就医，再谈用药。',
  },
  {
    title: '引用溯源',
    desc: '每个结论标注说明书出处，检索不到就明确说不知道。',
  },
  {
    title: '相互作用检测',
    desc: '多药联用按风险分级提示，给出可执行的观察与就医指征。',
  },
]
</script>

<template>
  <div class="home">
    <header class="topbar">
      <a class="brand" href="/" @click.prevent="router.push('/')">
        <BrandMark :size="20" />
        <span class="brand-name">医疗安全问答</span>
        <span class="brand-divider" aria-hidden="true"></span>
        <span class="brand-en">MED · SAFETY</span>
      </a>
      <nav class="top-actions" aria-label="主导航">
        <button v-if="isAdmin" class="text-link" @click="enterAdmin">管理后台</button>
        <button v-else class="text-link" @click="router.push('/login')">管理员登录</button>
        <button class="btn-black" @click="enterChat">开始咨询</button>
      </nav>
    </header>

    <main class="hero">
      <section class="copy">
        <p class="eyebrow">基于药品说明书 · 结论可溯源</p>
        <h1 class="title">
          把用药风险<br />
          <span class="accent">说清楚，</span><br />
          并且有据可查。
        </h1>
        <p class="lede">
          面向患者与家属的用药安全问答。系统先识别急症信号，再基于药品说明书检索作答，
          每一句结论都能回到原文。
        </p>
        <div class="cta">
          <button class="btn-black cta-main" @click="enterChat">开始咨询</button>
          <button class="btn-ghost" @click="isAdmin ? enterAdmin() : router.push('/login')">
            {{ isAdmin ? '进入管理后台' : '管理员登录' }}
          </button>
        </div>
        <p class="meta">无需登录 · 匿名可用 · 内容仅供参考，不构成医疗建议</p>
      </section>

      <aside class="cap" aria-label="系统能力">
        <header class="cap-head">
          <h2>系统能力</h2>
          <span class="chip chip--accent"><span class="dot" aria-hidden="true"></span>检索 + 急症识别</span>
        </header>
        <ul class="cap-list">
          <li v-for="c in capabilities" :key="c.title" class="cap-item">
            <h3>{{ c.title }}</h3>
            <p>{{ c.desc }}</p>
          </li>
        </ul>
        <div class="sample">
          <p class="sample-label">回答样式示例</p>
          <p class="sample-text">布洛芬与阿司匹林联用可能增加胃肠道出血风险，不建议自行联用。</p>
          <div class="sample-source">
            <AppIcon name="book" :size="14" />
            <span>布洛芬片说明书 ·【药物相互作用】</span>
          </div>
        </div>
      </aside>
    </main>
  </div>
</template>

<style scoped>
.home {
  min-height: 100vh;
  background: var(--canvas);
}

/* ---------- 顶栏 ---------- */
.topbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-6);
  height: var(--size-64);
  padding: 0 var(--space-8);
  border-bottom: 1px solid var(--line);
}

.top-actions {
  display: flex;
  align-items: center;
  gap: var(--space-6);
}

.text-link {
  appearance: none;
  border: 0;
  background: none;
  padding: 0;
  font-size: var(--text-13);
  color: var(--ink-2);
  cursor: pointer;
  transition: color var(--duration-2) var(--ease-out);
}

.text-link:hover {
  color: var(--ink);
}

/* ---------- 首屏 ---------- */
.hero {
  width: 100%;
  max-width: var(--measure-home);
  margin: 0 auto;
  /* 参考稿：内容左缘 100px，与顶栏 32px 的差异由版心自然产生 */
  padding: var(--space-20) 0 var(--space-24);
  display: grid;
  grid-template-columns: minmax(0, 1fr) 490px;
  column-gap: var(--space-24);
  align-items: start;
}

.copy {
  max-width: 620px;
  padding-top: var(--space-1);
}

.eyebrow {
  font-size: var(--text-12);
  color: var(--ink-3);
  line-height: 1.6;
}

.title {
  margin-top: var(--space-6);
  font-size: var(--display);
  line-height: 1.24;
  font-weight: 700;
  letter-spacing: -0.02em;
  color: var(--ink);
}

.accent {
  color: var(--accent);
}

.lede {
  margin-top: var(--space-8);
  max-width: 540px;
  font-size: var(--text-14);
  line-height: 1.9;
  color: var(--ink-2);
}

.cta {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  margin-top: var(--space-10);
}

.cta-main {
  padding: 0 var(--space-5);
}

.meta {
  margin-top: var(--space-10);
  font-size: var(--text-11);
  color: var(--ink-4);
  line-height: 1.6;
}

/* ---------- 系统能力卡 ---------- */
.cap {
  width: 490px;
  overflow: hidden;
  animation: fade var(--duration-3) var(--ease-out) both;
}

@keyframes fade {
  from {
    opacity: 0;
  }
  to {
    opacity: 1;
  }
}

.cap-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-4);
  padding: 18px var(--space-6);
  border-bottom: 1px solid var(--line);
}

.cap-head h2 {
  font-size: var(--text-15);
  font-weight: 600;
  letter-spacing: -0.01em;
}

.cap-item {
  padding: 22px var(--space-6);
  border-bottom: 1px solid var(--line);
}

.cap-item h3 {
  font-size: var(--text-15);
  font-weight: 600;
  line-height: 1.4;
}

.cap-item p {
  margin-top: var(--space-2);
  font-size: var(--text-13);
  line-height: 1.65;
  color: var(--ink-2);
}

/* 回答样式示例 */
.sample {
  padding: var(--space-4) var(--space-6) var(--space-5);
  background: #fafaf7;
}

.sample-label {
  font-size: var(--text-11);
  color: var(--ink-4);
}

.sample-text {
  margin-top: var(--space-3);
  font-size: var(--text-13);
  line-height: 1.7;
  color: var(--ink);
}

.sample-source {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  margin-top: var(--space-3);
  padding-left: var(--space-3);
  border-left: 2px solid var(--line-strong);
  font-size: var(--text-12);
  color: var(--ink-3);
  line-height: 1.6;
}

/* ---------- 响应式 ---------- */
@media (max-width: 1180px) {
  .hero {
    grid-template-columns: minmax(0, 1fr) 440px;
    column-gap: var(--space-12);
  }
  .cap {
    width: 440px;
  }
}

@media (max-width: 960px) {
  .hero {
    grid-template-columns: minmax(0, 1fr);
    row-gap: var(--space-12);
    padding: var(--space-16) var(--space-8) var(--space-16);
  }
  .copy {
    max-width: 620px;
  }
  .copy {
    max-width: 620px;
  }
  .cap {
    width: 100%;
    max-width: 620px;
  }
}

@media (max-width: 600px) {
  .topbar {
    height: 56px;
    padding: 0 var(--space-5);
    gap: var(--space-3);
  }
  .brand-en,
  .brand-divider {
    display: none;
  }
  .top-actions {
    gap: var(--space-4);
  }
  .top-actions .text-link {
    display: none;
  }
  .hero {
    padding: var(--space-10) var(--space-5) var(--space-12);
    row-gap: var(--space-8);
  }
  .eyebrow {
    font-size: var(--text-11);
  }
  .title {
    margin-top: var(--space-4);
    font-size: 40px;
    letter-spacing: -0.02em;
  }
  .lede {
    margin-top: var(--space-5);
    font-size: var(--text-13);
  }
  .cta {
    margin-top: var(--space-6);
    flex-wrap: wrap;
  }
  .meta {
    margin-top: var(--space-6);
  }
  .cap-head {
    padding: var(--space-3) var(--space-4);
  }
  .cap-item {
    padding: var(--space-4);
  }
  .sample {
    padding: var(--space-3) var(--space-4) var(--space-4);
  }
}
</style>
