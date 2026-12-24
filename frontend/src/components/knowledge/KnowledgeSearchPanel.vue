<script setup lang="ts">
import { motion } from 'motion-v'
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import AppIcon from '@/components/AppIcon.vue'
import LeafletDialog from './LeafletDialog.vue'
import { searchKnowledge, type KnowledgeResult } from '@/api/knowledge'

const props = withDefaults(defineProps<{
  title?: string
  description?: string
  sectionFilter?: string
  showCategories?: boolean
  suggestions?: string[]
}>(), {
  title: '知识检索',
  description: '按药品、疾病或症状检索说明书，点击结果查看各章节原文。',
  sectionFilter: '',
  showCategories: false,
  suggestions: () => ['布洛芬', '阿司匹林 相互作用', '孕妇用药', '服药后胸闷'],
})

const router = useRouter()
const keyword = ref('')
const lastQuery = ref('')
const loading = ref(false)
const searched = ref(false)
const error = ref('')
const results = ref<KnowledgeResult[]>([])
const selected = ref<KnowledgeResult | null>(null)
let searchSeq = 0

async function search() {
  const q = keyword.value.trim()
  if (!q) return
  const seq = ++searchSeq
  loading.value = true
  searched.value = true
  error.value = ''
  lastQuery.value = q
  try {
    const data = await searchKnowledge(q, 20)
    if (seq !== searchSeq) return
    results.value = props.sectionFilter
      ? data.results.filter((item) => item.section.includes(props.sectionFilter!))
      : data.results
  } catch (e) {
    if (seq !== searchSeq) return
    results.value = []
    error.value = e instanceof Error ? e.message : '检索失败，请稍后重试'
  } finally {
    if (seq === searchSeq) loading.value = false
  }
}

function runSearch(text: string) {
  keyword.value = text
  void search()
}

function clearKeyword() {
  keyword.value = ''
}

function clearSearch() {
  searchSeq++
  keyword.value = ''
  lastQuery.value = ''
  results.value = []
  error.value = ''
  searched.value = false
  loading.value = false
}
</script>

<template>
  <section class="knowledge-panel" aria-labelledby="knowledge-title">
    <motion.header
      class="page-head"
      :initial="{ opacity: 0, y: 10 }"
      :animate="{ opacity: 1, y: 0 }"
      :transition="{ duration: 0.45, ease: [0.22, 1, 0.36, 1] }"
    >
      <div class="page-copy">
        <p class="eyebrow">药品说明书 · 原文溯源</p>
        <h1 id="knowledge-title">{{ title }}</h1>
        <p class="hero-desc">{{ description }}</p>
      </div>
      <span class="chip chip--accent head-chip">
        <span class="dot" aria-hidden="true"></span>说明书知识库
      </span>
    </motion.header>

    <div class="bento-grid">
      <motion.section
        class="search-card glass-card"
        :class="{ 'is-bento': showCategories && !searched }"
        :initial="{ opacity: 0, y: 14 }"
        :animate="{ opacity: 1, y: 0 }"
        :transition="{ duration: 0.5, delay: 0.06, ease: [0.22, 1, 0.36, 1] }"
      >
        <form class="search-row" role="search" @submit.prevent="search">
          <div class="search-box">
            <svg class="search-icon" width="16" height="16" viewBox="0 0 16 16" fill="none" aria-hidden="true">
              <circle cx="7" cy="7" r="4.6" stroke="currentColor" stroke-width="1.4" />
              <path d="m10.5 10.5 3 3" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" />
            </svg>
            <input
              v-model="keyword"
              class="field search-input"
              type="search"
              placeholder="搜索药品、疾病、症状或章节"
              aria-label="搜索药品、疾病、症状或章节"
              autocomplete="off"
            />
            <button
              v-if="keyword"
              type="button"
              class="search-clear"
              aria-label="清除关键词"
              @click="clearKeyword"
            >
              ×
            </button>
          </div>
          <button
            class="btn-black search-submit"
            type="submit"
            :disabled="loading || !keyword.trim()"
          >
            {{ loading ? '检索中…' : '搜索' }}
          </button>
        </form>

        <div class="search-foot">
          <span class="suggest-label">试试</span>
          <div class="suggestions" aria-label="建议查询">
            <button
              v-for="text in suggestions"
              :key="text"
              type="button"
              class="suggest-chip"
              @click="runSearch(text)"
            >
              {{ text }}
            </button>
          </div>
        </div>

        <p v-if="!searched" class="search-note">
          支持药品名、症状或章节名；结果会保留章节与页码。
        </p>
      </motion.section>

      <motion.aside
        v-if="showCategories && !searched"
        class="scope-card glass-card"
        :initial="{ opacity: 0, y: 14 }"
        :animate="{ opacity: 1, y: 0 }"
        :transition="{ duration: 0.5, delay: 0.12, ease: [0.22, 1, 0.36, 1] }"
      >
        <p class="scope-eyebrow">检索范围</p>
        <ul class="scope-list">
          <li><span class="scope-dot" aria-hidden="true"></span>药品说明书全文分块</li>
          <li><span class="scope-dot" aria-hidden="true"></span>章节与页码可定位</li>
          <li><span class="scope-dot" aria-hidden="true"></span>结果保留原文出处</li>
        </ul>
      </motion.aside>

      <motion.a
        v-if="showCategories && !searched"
        class="category-card glass-card"
        href="/knowledge/medical"
        :initial="{ opacity: 0, y: 14 }"
        :animate="{ opacity: 1, y: 0 }"
        :while-hover="{ y: -2 }"
        :transition="{ duration: 0.45, delay: 0.16, ease: [0.22, 1, 0.36, 1] }"
        @click.prevent="router.push('/knowledge/medical')"
      >
        <span class="category-icon"><AppIcon name="shield" :size="18" /></span>
        <span class="category-body">
          <strong>疾病与症状</strong>
          <span>疾病、症状、检查与专业章节</span>
        </span>
        <span class="category-arrow" aria-hidden="true">→</span>
      </motion.a>

      <motion.a
        v-if="showCategories && !searched"
        class="category-card glass-card"
        href="/knowledge/drugs"
        :initial="{ opacity: 0, y: 14 }"
        :animate="{ opacity: 1, y: 0 }"
        :while-hover="{ y: -2 }"
        :transition="{ duration: 0.45, delay: 0.2, ease: [0.22, 1, 0.36, 1] }"
        @click.prevent="router.push('/knowledge/drugs')"
      >
        <span class="category-icon"><AppIcon name="pill" :size="18" /></span>
        <span class="category-body">
          <strong>药品知识</strong>
          <span>说明书、禁忌与药物相互作用</span>
        </span>
        <span class="category-arrow" aria-hidden="true">→</span>
      </motion.a>

      <section class="results" aria-live="polite" :aria-busy="loading">
        <header v-if="searched" class="results-head">
          <div>
            <h2>检索结果</h2>
            <p v-if="loading">正在检索“{{ lastQuery }}”…</p>
            <p v-else>“{{ lastQuery }}” · {{ results.length }} 条</p>
          </div>
          <button type="button" class="text-btn" @click="clearSearch">清除搜索</button>
        </header>

        <div v-if="loading" class="state-panel glass-card" aria-hidden="true">
          <div v-for="i in 3" :key="i" class="skeleton-row">
            <span class="sk-line" :style="{ width: i === 2 ? '42%' : '58%' }"></span>
            <span class="sk-line short"></span>
            <span class="sk-line"></span>
          </div>
        </div>

        <div v-else-if="error" class="state-panel glass-card is-error">
          <p>{{ error }}</p>
          <button type="button" class="btn-ghost" @click="search">重新检索</button>
        </div>

        <div v-else-if="searched && !results.length" class="state-panel glass-card">
          <span class="state-icon"><AppIcon name="book" :size="20" /></span>
          <p>没有匹配“{{ lastQuery }}”的内容</p>
          <span class="state-sub">可尝试更短的药品名，或清除关键词后重新查询。</span>
          <button type="button" class="btn-ghost" @click="clearSearch">清除搜索</button>
        </div>

        <ul v-else-if="results.length" class="result-list glass-card">
          <li v-for="(item, index) in results" :key="item.id">
            <button
              class="result-row"
              type="button"
              aria-haspopup="dialog"
              :aria-label="`查看${item.title}说明书，${item.section}`"
              @click="selected = item"
            >
              <span class="result-index mono-label">{{ String(index + 1).padStart(2, '0') }}</span>
              <span class="result-main">
                <span class="result-head">
                  <strong>{{ item.title }}</strong>
                  <span v-if="item.section" class="chip">{{ item.section }}</span>
                  <span v-if="item.page_number" class="chip chip--accent">第 {{ item.page_number }} 页</span>
                </span>
                <span class="result-content">{{ item.content }}</span>
                <span v-if="item.source" class="result-source">
                  {{ item.source }}<template v-if="item.source_type === 'third_party_leaflet'"> · 第三方整理，未经医学审核</template>
                </span>
              </span>
              <span class="result-action" aria-hidden="true">
                <span>查看说明书</span>
                <svg width="16" height="16" viewBox="0 0 16 16" fill="none">
                  <path d="m6 3 5 5-5 5" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" />
                </svg>
              </span>
            </button>
          </li>
        </ul>
      </section>
    </div>
    <LeafletDialog v-if="selected" :item="selected" @close="selected = null" />
  </section>
</template>

<style scoped>
.knowledge-panel {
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

.page-copy {
  min-width: 0;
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
  color: var(--ink);
}

.hero-desc {
  max-width: 560px;
  margin-top: var(--space-2);
  font-size: var(--text-13);
  line-height: 1.7;
  color: var(--ink-2);
}

.head-chip {
  flex-shrink: 0;
}

.bento-grid {
  display: grid;
  grid-template-columns: repeat(12, minmax(0, 1fr));
  gap: var(--space-4);
  margin-top: var(--space-6);
}

.search-card {
  grid-column: span 12;
  padding: var(--space-5);
}

.search-card.is-bento {
  grid-column: span 8;
}

.scope-card {
  grid-column: span 4;
  display: flex;
  flex-direction: column;
  justify-content: center;
  gap: var(--space-3);
  padding: var(--space-5);
}

.scope-eyebrow {
  font-family: var(--font-mono);
  font-size: var(--text-11);
  letter-spacing: 0.08em;
  color: var(--ink-4);
}

.scope-list {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
  font-size: var(--text-12);
  line-height: 1.5;
  color: var(--ink-2);
}

.scope-list li {
  display: flex;
  align-items: center;
  gap: var(--space-2);
}

.scope-dot {
  width: 5px;
  height: 5px;
  flex-shrink: 0;
  border-radius: var(--radius-full);
  background: var(--accent);
}

.search-row {
  display: flex;
  align-items: center;
  gap: var(--space-2);
}

.search-box {
  position: relative;
  flex: 1;
  min-width: 0;
}

.search-icon {
  position: absolute;
  top: 50%;
  left: var(--space-3);
  transform: translateY(-50%);
  color: var(--ink-3);
  pointer-events: none;
}

.search-input {
  height: 46px;
  padding-left: 38px;
  padding-right: 38px;
  font-size: var(--text-14);
}

.search-input::-webkit-search-cancel-button {
  display: none;
}

.search-clear {
  position: absolute;
  top: 50%;
  right: 8px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 26px;
  height: 26px;
  padding: 0;
  transform: translateY(-50%);
  border: 0;
  border-radius: var(--radius-4);
  background: transparent;
  color: var(--ink-3);
  font-size: var(--text-16);
  line-height: 1;
  cursor: pointer;
}

.search-clear:hover {
  background: var(--surface-2);
  color: var(--ink);
}

.search-submit {
  height: 46px;
  padding: 0 var(--space-6);
}

.search-foot {
  display: flex;
  align-items: flex-start;
  gap: var(--space-3);
  margin-top: var(--space-4);
  padding-top: var(--space-3);
  border-top: 1px solid var(--line);
}

.suggest-label {
  flex-shrink: 0;
  padding-top: 6px;
  font-size: var(--text-11);
  color: var(--ink-4);
}

.suggestions {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2);
}

.suggest-chip {
  height: 28px;
  padding: 0 10px;
  border: 1px solid var(--line);
  border-radius: var(--radius-full);
  background: var(--canvas-2);
  color: var(--ink-2);
  font-size: var(--text-12);
  line-height: 1;
  cursor: pointer;
  transition: border-color var(--duration-2) var(--ease-out),
    background-color var(--duration-2) var(--ease-out),
    color var(--duration-2) var(--ease-out);
}

.suggest-chip:hover {
  border-color: var(--line-strong);
  background: var(--surface);
  color: var(--ink);
}

.search-note {
  margin-top: var(--space-3);
  font-size: var(--text-11);
  color: var(--ink-4);
}

.category-card {
  grid-column: span 6;
  display: flex;
  align-items: center;
  gap: var(--space-3);
  min-height: 88px;
  padding: 18px 20px;
  text-align: left;
  cursor: pointer;
  transition: border-color var(--duration-2) var(--ease-out),
    background-color var(--duration-2) var(--ease-out);
}

.category-card:hover {
  border-color: var(--line-strong);
  background: var(--surface);
}

.category-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 40px;
  height: 40px;
  flex-shrink: 0;
  border: 1px solid var(--line);
  border-radius: var(--radius-8);
  background: var(--surface-2);
}

.category-body {
  display: flex;
  flex: 1;
  min-width: 0;
  flex-direction: column;
  gap: 3px;
}

.category-body strong {
  font-size: var(--text-14);
  font-weight: 600;
  color: var(--ink);
}

.category-body span {
  font-size: var(--text-12);
  line-height: 1.6;
  color: var(--ink-3);
}

.category-arrow {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  flex-shrink: 0;
  border: 1px solid var(--line);
  border-radius: var(--radius-full);
  color: var(--ink-3);
  font-size: var(--text-12);
  transition: transform var(--duration-2) var(--ease-out),
    border-color var(--duration-2) var(--ease-out);
}

.category-card:hover .category-arrow {
  border-color: var(--line-strong);
  transform: translateX(2px);
}

.results {
  grid-column: span 12;
  margin-top: 0;
}

.results-head {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: var(--space-3);
  margin-bottom: var(--space-3);
}

.results-head h2 {
  font-size: var(--text-15);
  font-weight: 600;
}

.results-head p {
  margin-top: 2px;
  font-size: var(--text-12);
  color: var(--ink-3);
}

.text-btn {
  appearance: none;
  flex-shrink: 0;
  padding: 0;
  border: 0;
  background: none;
  color: var(--ink-2);
  font-size: var(--text-12);
  cursor: pointer;
  text-decoration: underline;
  text-underline-offset: 3px;
}

.text-btn:hover {
  color: var(--ink);
}

.state-panel {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: var(--space-2);
  padding: var(--space-8) var(--space-5);
  text-align: center;
  font-size: var(--text-13);
  color: var(--ink-2);
}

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
  flex-direction: column;
  gap: var(--space-2);
  width: 100%;
  padding: var(--space-4) var(--space-5);
  border-bottom: 1px solid var(--line);
}

.skeleton-row:last-child {
  border-bottom: 0;
}

.sk-line {
  display: block;
  height: 12px;
  border-radius: var(--radius-full);
  background: var(--surface-2);
  animation: pulse 1.4s ease-in-out infinite;
}

.sk-line.short {
  width: 28%;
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

.result-list {
  overflow: hidden;
}

.result-row {
  display: grid;
  width: 100%;
  cursor: pointer;
  background: transparent;
  border: 0;
  text-align: left;
  grid-template-columns: 32px minmax(0, 1fr) auto;
  gap: var(--space-3);
  padding: var(--space-4) 20px;
  border-bottom: 1px solid var(--line);
  transition: background-color var(--duration-2) var(--ease-out);
}

.result-list li:last-child .result-row {
  border-bottom: 0;
}

.result-row:focus-visible {
  outline-offset: -3px;
}

.result-action {
  display: flex;
  align-items: center;
  align-self: center;
  gap: 4px;
  font-size: var(--text-12);
  color: var(--accent);
}

.result-source,
.result-content {
  display: block;
  overflow-wrap: anywhere;
}

.result-row:hover,
.result-row:focus-visible {
  background: var(--canvas-2);
}

.result-index {
  padding-top: 3px;
  color: var(--ink-4);
}

.result-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
  font-size: var(--text-13);
}

.result-head strong {
  font-weight: 600;
  color: var(--ink);
}

.result-content {
  margin-top: var(--space-2);
  font-size: var(--text-13);
  line-height: 1.8;
  color: var(--ink-2);
  white-space: pre-wrap;
  word-break: break-word;
}

.result-source {
  margin-top: var(--space-2);
  font-size: var(--text-11);
  color: var(--ink-4);
}

@media (max-width: 768px) {
  .knowledge-panel {
    padding: var(--space-5) var(--space-4) var(--space-10);
  }
  .page-head h1 {
    font-size: var(--text-20);
  }
  .head-chip {
    display: none;
  }
  .bento-grid {
    gap: var(--space-3);
    margin-top: var(--space-5);
  }
  .search-card,
  .search-card.is-bento,
  .scope-card,
  .category-card {
    grid-column: span 12;
  }
  .search-card {
    padding: var(--space-4);
  }
  .search-row {
    flex-direction: column;
    align-items: stretch;
  }
  .search-submit {
    width: 100%;
  }
  .search-foot {
    flex-direction: column;
    gap: var(--space-2);
  }
  .suggest-label {
    padding-top: 0;
  }
  .scope-card {
    padding: var(--space-4);
  }
  .category-card {
    min-height: 80px;
    padding: var(--space-4);
  }
  .results-head {
    align-items: flex-start;
  }
  .result-action span {
    display: none;
  }
  .result-row {
    grid-template-columns: 26px minmax(0, 1fr) auto;
    gap: var(--space-2);
    padding: var(--space-4) var(--space-3);
  }
}
</style>
