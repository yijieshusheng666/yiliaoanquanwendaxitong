<script setup lang="ts">
import { computed, nextTick, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import AppIcon from '@/components/AppIcon.vue'
import BrandMark from '@/components/BrandMark.vue'
import ReasoningPanel from '@/components/reasoning/ReasoningPanel.vue'
import { useAuthStore } from '@/stores/auth'
import { streamChat } from '@/api/chat'
import { getReasoningByMessage } from '@/api/reasoning'
import { listChatModels } from '@/api/models'
import type { ChatModelOption } from '@/api/models'
import { renderDualForm } from '@/utils/dualForm'
import {
  listConversations,
  createConversation,
  deleteConversation,
  getHistory,
  sendFeedback,
} from '@/api/conversation'
import type {
  ChatAttachment,
  ChatMessage,
  Conversation,
  EventPayload,
  MessageAttachment,
  ReasoningEvent,
  ReasoningEvidenceItem,
} from '@/types'

const router = useRouter()
const auth = useAuthStore()

const conversations = ref<Conversation[]>([])
const activeId = ref('')
const messages = ref<ChatMessage[]>([])
const input = ref('')
const sending = ref(false)
const scrollRef = ref<HTMLElement>()

const drawerOpen = ref(false)
const audience = ref<'pro' | 'lay'>('lay')

/* ---------- 模型选择：列出管理后台里自己添加的自定义模型（默认跟随系统） ---------- */
const MODEL_STORAGE_KEY = 'medsafe_selected_model'
const chatModels = ref<ChatModelOption[]>([])
const selectedModelId = ref('')
const modelMenuOpen = ref(false)

const selectedModelLabel = computed(() => {
  const hit = chatModels.value.find((m) => m.id === selectedModelId.value)
  return hit ? hit.model : '默认模型'
})

async function refreshChatModels() {
  try {
    const res = await listChatModels()
    chatModels.value = res.models || []
    const saved = localStorage.getItem(MODEL_STORAGE_KEY) || ''
    if (saved && chatModels.value.some((m) => m.id === saved)) {
      selectedModelId.value = saved
    } else {
      selectedModelId.value = ''
      if (saved) localStorage.removeItem(MODEL_STORAGE_KEY)
    }
  } catch {
    chatModels.value = []
  }
}

function chooseModel(id: string) {
  selectedModelId.value = id
  modelMenuOpen.value = false
  if (id) localStorage.setItem(MODEL_STORAGE_KEY, id)
  else localStorage.removeItem(MODEL_STORAGE_KEY)
}

function msgId() {
  return `m_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`
}

/* ---------- 当前对话临时附件（随本条问题一起提交，不单独上传） ---------- */
const ATTACHMENT_TYPES = ['.pdf', '.docx', '.txt', '.jpg', '.jpeg', '.png']
const MAX_FILES = 5
const MAX_FILE_SIZE = 10 * 1024 * 1024
const MAX_TOTAL_SIZE = 30 * 1024 * 1024
const HISTORY_ATTACHMENT_MARKER = '\n【附件】'

const attachments = ref<ChatAttachment[]>([])
const fileInput = ref<HTMLInputElement>()
const attachmentMenuOpen = ref(false)

function toggleAttachmentMenu() {
  modeMenuOpen.value = false
  modelMenuOpen.value = false
  attachmentMenuOpen.value = !attachmentMenuOpen.value
}

function openFilePicker() {
  attachmentMenuOpen.value = false
  fileInput.value?.click()
}

function onFilesSelected(event: Event) {
  const target = event.target as HTMLInputElement
  const files = Array.from(target.files || [])
  target.value = ''

  for (const file of files) {
    if (attachments.value.length >= MAX_FILES) {
      ElMessage.warning(`最多只能添加 ${MAX_FILES} 个附件`)
      break
    }
    const ext = '.' + (file.name.split('.').pop() || '').toLowerCase()
    if (!ATTACHMENT_TYPES.includes(ext)) {
      ElMessage.warning(`不支持的文件类型：${file.name}`)
      continue
    }
    if (file.size > MAX_FILE_SIZE) {
      ElMessage.warning(`${file.name} 超过 10MB`)
      continue
    }
    const currentTotal = attachments.value.reduce((total, item) => total + item.size, 0)
    if (currentTotal + file.size > MAX_TOTAL_SIZE) {
      ElMessage.warning('附件总大小不能超过 30MB')
      continue
    }
    if (attachments.value.some((item) => item.name === file.name && item.size === file.size)) {
      continue
    }
    attachments.value.push({
      id: `${Date.now()}_${Math.random().toString(36).slice(2, 8)}`,
      name: file.name,
      size: file.size,
      type: file.type,
      file,
      status: 'ready',
    })
  }
}

function removeAttachment(id: string) {
  attachments.value = attachments.value.filter((item) => item.id !== id)
}

function formatFileSize(size: number) {
  if (!size || size <= 0) return ''
  if (size < 1024) return `${size} B`
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`
  return `${(size / 1024 / 1024).toFixed(1)} MB`
}

function fileTypeLabel(file: { name?: string; type?: string }) {
  const ext = ((file.name || '').split('.').pop() || '').toLowerCase()
  if (ext === 'pdf') return 'PDF'
  if (ext === 'docx') return 'Word'
  if (ext === 'txt') return 'TXT'
  if (['jpg', 'jpeg', 'png'].includes(ext)) return '图片'
  if ((file.type || '').startsWith('image/')) return '图片'
  return '文件'
}

function attachmentMeta(item: { name?: string; type?: string; size?: number }) {
  return [fileTypeLabel(item), formatFileSize(item.size || 0)].filter(Boolean).join(' · ')
}

/** 历史记录只保存附件名称：从「问题\n【附件】a、b」还原气泡展示 */
function parseStoredAttachments(raw: string): {
  content: string
  attachments?: MessageAttachment[]
} {
  const idx = raw.lastIndexOf(HISTORY_ATTACHMENT_MARKER)
  if (idx === -1) return { content: raw }
  const names = raw
    .slice(idx + HISTORY_ATTACHMENT_MARKER.length)
    .split('、')
    .map((name) => name.trim())
    .filter(Boolean)
  if (!names.length) return { content: raw }
  return {
    content: raw.slice(0, idx),
    attachments: names.map((name) => ({ name, size: 0, type: '' })),
  }
}

onMounted(async () => {
  auth.restore()
  await Promise.all([refreshConversations(), refreshChatModels()])
})

async function refreshConversations() {
  try {
    const res = await listConversations()
    conversations.value = res.conversations
  } catch {
    conversations.value = []
  }
}

// 会话按时间分组（今天 / 更早）
const groups = computed(() => {
  const startOfToday = new Date().setHours(0, 0, 0, 0)
  const today: Conversation[] = []
  const earlier: Conversation[] = []
  for (const c of conversations.value) {
    if ((c.updated_at || 0) * 1000 >= startOfToday) today.push(c)
    else earlier.push(c)
  }
  return [
    { label: '今天', items: today },
    { label: '更早', items: earlier },
  ].filter((g) => g.items.length > 0)
})

function timeLabel(c: Conversation) {
  const d = new Date((c.updated_at || 0) * 1000)
  if (Number.isNaN(d.getTime())) return ''
  const startOfToday = new Date().setHours(0, 0, 0, 0)
  if (d.getTime() >= startOfToday) {
    return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
  }
  return `${d.getMonth() + 1} 月 ${d.getDate()} 日`
}

const identityName = computed(() => (auth.isAdmin ? auth.username || 'admin' : '访客'))
const identityDesc = computed(() => (auth.isAdmin ? '管理员 · 后台权限' : '未登录 · 体验模式'))
const identityLetter = computed(() => (identityName.value || 'A').slice(0, 1).toUpperCase())

// P2-04：会话切换/新建时取消旧请求，避免竞态导致旧会话消息覆盖新会话
let historyController: AbortController | null = null
let historyRequestSeq = 0
let streamController: AbortController | null = null
let streamRequestSeq = 0

function abortActiveRequests() {
  historyController?.abort()
  streamController?.abort()
  historyRequestSeq += 1
  streamRequestSeq += 1
  sending.value = false
}

async function newSession() {
  abortActiveRequests()
  loadingSession.value = false
  const blank = conversations.value.find((c) => c.msg_count === 0)
  if (blank) {
    activeId.value = blank.id
    messages.value = []
    return
  }
  try {
    const res = await createConversation()
    activeId.value = res.session_id
    messages.value = []
    await refreshConversations()
  } catch {
    ElMessage.warning('会话创建失败，请检查网络后重试')
  }
}

async function newSessionAndClose() {
  await newSession()
  drawerOpen.value = false
}

const loadingSession = ref(false)

async function switchSession(c: Conversation) {
  abortActiveRequests()
  const controller = new AbortController()
  historyController = controller
  const requestSeq = ++historyRequestSeq
  activeId.value = c.id
  drawerOpen.value = false
  loadingSession.value = true
  messages.value = []
  try {
    const res = await getHistory(c.id, 0, controller.signal)
    if (controller.signal.aborted || requestSeq !== historyRequestSeq ||
        activeId.value !== c.id) {
      return
    }
    const list: ChatMessage[] = []
    let lastUserId: string | undefined
    for (const h of res.history) {
      const parsed = h.role === 'user'
        ? parseStoredAttachments(h.content)
        : { content: h.content, attachments: undefined }
      // 助手消息用后端 message_id 作为 id，历史回放时按它读取推理轨迹；
      // 用户消息 / 旧消息没有 message_id，退回本地随机 id。
      const id = h.message_id || msgId()
      if (h.role === 'user') lastUserId = id
      list.push(reactive<ChatMessage>({
        id,
        role: h.role as 'user' | 'assistant',
        content: parsed.content,
        attachments: parsed.attachments,
        messageId: h.message_id || undefined,
        parentUserId: h.role === 'assistant' ? lastUserId : undefined,
      }))
    }
    ensureFormsBatch(list)
    messages.value = list
    await restoreReasoningBatch(list)
    if (controller.signal.aborted || requestSeq !== historyRequestSeq) return
  } catch (e) {
    if (controller.signal.aborted) return
    messages.value = []
    ElMessage.warning('历史会话加载失败，请稍后重试')
  } finally {
    if (requestSeq === historyRequestSeq) {
      loadingSession.value = false
      scrollToBottom()
    }
  }
}

async function removeSession(c: Conversation) {
  try {
    await deleteConversation(c.id)
    if (activeId.value === c.id) {
      abortActiveRequests()
      activeId.value = ''
      messages.value = []
      loadingSession.value = false
    }
    await refreshConversations()
  } catch {
    ElMessage.error('删除失败')
  }
}

function scrollToBottom() {
  nextTick(() => {
    scrollRef.value?.scrollTo({ top: scrollRef.value.scrollHeight, behavior: 'smooth' })
  })
}

const suggestions = [
  { icon: 'pill', text: '布洛芬和阿司匹林能一起吃吗？' },
  { icon: 'pregnant', text: '孕期可以用药用吗？' },
  { icon: 'clipboard', text: '服药后胸闷怎么办？' },
]

function ask(text: string) {
  input.value = text
  send()
}

async function send() {
  const question = input.value.trim()
  if ((!question && !attachments.value.length) || sending.value) return

  const files = attachments.value.map((item) => item.file)
  const attachmentInfo: MessageAttachment[] = attachments.value.map((item) => ({
    name: item.name,
    size: item.size,
    type: item.type,
  }))
  // 允许只上传文件不写文字
  const displayQuestion = question || '请分析我上传的资料。'

  input.value = ''
  modeMenuOpen.value = false
  modelMenuOpen.value = false
  attachmentMenuOpen.value = false
  attachments.value = []
  sending.value = true

  if (!activeId.value) {
    try {
      const res = await createConversation()
      activeId.value = res.session_id
      await refreshConversations()
    } catch {
      /* 建会话失败仍可继续问答 */
    }
  }

  const userMsg: ChatMessage = {
    id: msgId(),
    role: 'user',
    content: displayQuestion,
    attachments: attachmentInfo.length ? attachmentInfo : undefined,
  }
  // 必须是响应式对象：流式回调里直接改它，界面才能实时更新分析阶段与正文
  const assistantMsg = reactive<ChatMessage>({
    id: msgId(),
    role: 'assistant',
    content: '',
    pending: true,
    parentUserId: userMsg.id,
  })
  messages.value.push(userMsg, assistantMsg)
  scrollToBottom()

  const history = messages.value
    .filter((m) => m.id !== assistantMsg.id && !m.pending)
    .slice(-6)
    .map((m) => ({ role: m.role, content: m.content }))

  const controller = new AbortController()
  const requestSeq = ++streamRequestSeq
  streamController = controller
  try {
    await streamChat(
      {
        question: displayQuestion,
        session_id: activeId.value || undefined,
        history,
        files,
        model_id: selectedModelId.value || undefined,
        signal: controller.signal,
      },
      (ev: EventPayload) => handleEvent(ev, assistantMsg),
    )
  } catch (e) {
    if (!controller.signal.aborted) {
      assistantMsg.content = e instanceof Error ? e.message : '请求出错，请稍后重试'
      assistantMsg.error = true
      assistantMsg.pending = false
    }
  } finally {
    // 仅当本次流仍是当前活动请求时才更新全局状态，避免取消后的旧请求覆盖新会话
    if (requestSeq === streamRequestSeq) {
      streamController = null
      sending.value = false
      assistantMsg.pending = false
      if (!controller.signal.aborted) {
        scrollToBottom()
        await refreshConversations()
      }
    }
  }
}

function mergeReasoningEvidence(msg: ChatMessage, items: ReasoningEvidenceItem[]) {
  if (!msg.reasoningEvidence) {
    msg.reasoningEvidence = []
  }
  for (const item of items) {
    if (!msg.reasoningEvidence.some((e) => e.id === item.id)) {
      msg.reasoningEvidence.push(item)
    }
  }
}

function handleEvent(ev: EventPayload, msg: ChatMessage) {
  switch (ev.type) {
    case 'reasoning': {
      if (!msg.reasoning) {
        msg.reasoning = []
      }

      const event = ev as unknown as ReasoningEvent
      const index = msg.reasoning.findIndex(
        item => item.sequence === event.sequence,
      )

      if (index >= 0) {
        msg.reasoning[index] = event
      } else {
        msg.reasoning.push(event)
      }

      msg.reasoning.sort((a, b) => a.sequence - b.sequence)

      if (event.trace_id) {
        msg.traceId = event.trace_id
      }
      if (event.evidence?.length) {
        mergeReasoningEvidence(msg, event.evidence)
      }

      scrollToBottom()
      break
    }
    case 'token':
      msg.content += ev.content || ''
      scrollToBottom()
      break
    case 'emergency':
      msg.content = ev.content || ''
      msg.emergency = true
      msg.pending = false
      break
    case 'sources':
      msg.sources = ev.sources
      msg.citation = ev.citation
      break
    case 'done':
      if (!msg.content && ev.answer) msg.content = ev.answer
      msg.sources = ev.sources || msg.sources
      msg.citation = ev.citation || msg.citation
      msg.noMatch = !!ev.no_match
      if (typeof ev.trace_id === 'string') msg.traceId = ev.trace_id
      if (typeof ev.message_id === 'string') msg.messageId = ev.message_id
      if (typeof ev.reasoning_persisted === 'boolean') {
        msg.reasoningPersisted = ev.reasoning_persisted
      }
      msg.pending = false
      void ensureForms(msg)
      break
    case 'error':
      msg.content = ev.message || '生成回答时发生错误'
      msg.error = true
      msg.pending = false
      break
    case 'safety_block':
      msg.safetyBlock = (ev.reason as string) || ''
      msg.pending = false
      break
  }
}

const modeMenuOpen = ref(false)

function chooseAudience(v: 'pro' | 'lay') {
  audience.value = v
  modeMenuOpen.value = false
  modelMenuOpen.value = false
}

async function ensureForms(msg: ChatMessage) {
  if (msg.forms || !msg.content || msg.role !== 'assistant') return
  msg.forms = renderDualForm(msg.content, msg.sources || [])
}

function ensureFormsBatch(list: ChatMessage[]) {
  for (const m of list) {
    if (m.role === 'assistant' && m.content && !m.forms) {
      m.forms = renderDualForm(m.content, m.sources || [])
    }
  }
}

/** 历史会话恢复：按助手消息的 message_id 读取持久化的推理轨迹回放 */
async function restoreReasoningBatch(list: ChatMessage[]) {
  await Promise.all(
    list.map(async (message) => {
      if (message.role !== 'assistant' || !message.messageId) return
      try {
        const trace = await getReasoningByMessage(message.messageId)
        message.traceId = trace.trace_id
        message.reasoning = trace.events || []
        message.reasoningEvidence = trace.evidence || []
        message.reasoningPersisted = true
      } catch {
        // V1 旧消息没有推理轨迹或接口暂不可用：保持原样，不影响正文展示
      }
    }),
  )
}

/* ---------- 回答卡片取数 ---------- */
function formOf(m: ChatMessage) {
  return m.forms ? m.forms[audience.value] : null
}

/** 结论正文：优先取「结论」段落全文，去掉【结论】前缀 */
function conclusionOf(f: { blocks: Array<{ title: string; text: string }>; headline: string }) {
  const b = f.blocks.find((x) => x.title === '结论')
  return (b?.text || f.headline || '').replace(/^【结论】/, '')
}

/** 结论之外的说明段落（不含就医提示） */
function noteBlocksOf(f: { blocks: Array<{ title: string; text: string }> }) {
  return f.blocks.filter((b) => b.title !== '结论' && !/就医/.test(b.title))
}

/** 就医指征 */
function warningOf(f: { blocks: Array<{ title: string; text: string }> }) {
  return f.blocks.find((b) => /就医/.test(b.title))?.text || ''
}

/** 说明书出处：仅专业模式展示；快速模式只保留结论与安全提示 */
function sourcesOf(m: ChatMessage) {
  return audience.value === 'pro' ? (m.sources || []) : []
}

async function copyForDoctor(msg: ChatMessage) {
  const note = msg.forms?.lay?.doctor_note
  if (!note) return
  try {
    await navigator.clipboard.writeText(note)
    ElMessage.success('已复制给医生看的摘要')
  } catch {
    ElMessage.warning('复制失败，请手动选择文本')
  }
}

async function rate(msg: ChatMessage, rating: number) {
  // 反馈绑定到该回答对应的用户问题，不再用“最后一条用户消息”猜测
  let userMsg = msg.parentUserId
    ? messages.value.find((m) => m.id === msg.parentUserId && m.role === 'user')
    : undefined
  if (!userMsg) {
    const idx = messages.value.findIndex((m) => m.id === msg.id)
    for (let i = idx - 1; i >= 0; i--) {
      if (messages.value[i].role === 'user') {
        userMsg = messages.value[i]
        break
      }
    }
  }
  if (!userMsg) {
    ElMessage.warning('未找到对应的提问，无法提交反馈')
    return
  }
  try {
    await sendFeedback(userMsg.content, msg.content, rating, activeId.value || '')
    ElMessage.success(rating === 1 ? '感谢反馈' : '已记录，我们会改进')
  } catch {
    ElMessage.warning('反馈提交失败')
  }
}

function goAdmin() {
  auth.restore()
  if (auth.isAdmin) router.push('/admin')
  else router.push('/login')
}
</script>

<template>
  <div class="chat" :class="{ 'drawer-open': drawerOpen }">
    <div v-if="drawerOpen" class="scrim" @click="drawerOpen = false" />

    <!-- 侧栏 -->
    <aside class="rail" aria-label="会话列表">
      <div class="rail-head">
        <a class="brand" href="/" @click.prevent="router.push('/')">
          <BrandMark :size="18" />
          <span class="brand-name">医疗安全问答</span>
          <span class="brand-divider" aria-hidden="true"></span>
          <span class="brand-en">MED · SAFETY</span>
        </a>
        <button class="rail-close" aria-label="关闭会话列表" @click="drawerOpen = false">
          <AppIcon name="close" :size="16" />
        </button>
      </div>

      <p class="rail-label">会话</p>
      <button class="new-session" @click="newSessionAndClose">新建会话</button>

      <nav class="sessions scroll-x">
        <template v-for="g in groups" :key="g.label">
          <p class="group-label">{{ g.label }}</p>
          <div
            v-for="c in g.items"
            :key="c.id"
            class="session"
            :class="{ active: c.id === activeId }"
            role="button"
            tabindex="0"
            :title="timeLabel(c)"
            @click="switchSession(c)"
            @keydown.enter="switchSession(c)"
          >
            <AppIcon name="chatlinesquare" :size="14" class="session-icon" />
            <span class="session-title">{{ c.title }}</span>
            <button class="session-del" aria-label="删除会话" @click.stop="removeSession(c)">
              <AppIcon name="delete" :size="14" />
            </button>
          </div>
        </template>
        <div v-if="!conversations.length" class="rail-empty">
          <p>暂无历史会话</p>
          <span>提问后会自动保存在这里</span>
        </div>
      </nav>

      <div class="rail-foot">
        <div class="identity">
          <span class="avatar">{{ identityLetter }}</span>
          <div class="identity-body">
            <span class="identity-name">{{ identityName }}</span>
            <span class="identity-desc">{{ identityDesc }}</span>
          </div>
        </div>
        <button class="rail-admin" @click="goAdmin">
          <AppIcon name="menu" :size="14" />
          <span>管理后台</span>
        </button>
      </div>
    </aside>

    <!-- 主区 -->
    <main class="main">
      <header class="main-head">
        <button class="menu-btn" aria-label="打开会话列表" @click="drawerOpen = true">
          <AppIcon name="menu" :size="16" />
        </button>
        <div class="head-title">
          <span class="crumb">咨询台 /</span>
          <span class="head-name">用药咨询</span>
        </div>
      </header>

      <div class="thread" ref="scrollRef">
        <div class="thread-inner">
          <!-- 加载骨架 -->
          <div v-if="loadingSession" class="skeleton" aria-hidden="true">
            <div v-for="i in 3" :key="i" class="sk-row" :class="{ right: i % 2 === 0 }">
              <div class="sk-block" :style="{ width: i % 2 === 0 ? '46%' : '68%' }">
                <div class="sk-line"></div>
                <div class="sk-line short"></div>
              </div>
            </div>
          </div>

          <!-- 空状态 -->
          <section v-else-if="!messages.length" class="welcome">
            <h1 class="welcome-title">您好，有什么用药问题需要确认？</h1>
            <p class="welcome-sub">支持药品相互作用、禁忌人群、用法用量与急症识别。</p>
            <div class="suggestions">
              <button v-for="s in suggestions" :key="s.text" class="suggest" @click="ask(s.text)">
                <span class="suggest-icon"><AppIcon :name="s.icon" :size="16" /></span>
                <span class="suggest-text">{{ s.text }}</span>
                <span class="suggest-arrow" aria-hidden="true">→</span>
              </button>
            </div>
          </section>

          <!-- 消息 -->
          <div v-else class="messages">
            <template v-for="m in messages" :key="m.id">
              <div v-if="m.role === 'user'" class="row user">
                <div class="bubble">
                  <div v-if="m.attachments?.length" class="message-attachments">
                    <div
                      v-for="(file, index) in m.attachments"
                      :key="index"
                      class="message-attachment"
                    >
                      <AppIcon name="document" :size="13" />
                      <span>{{ file.name }}</span>
                    </div>
                  </div>
                  <span>{{ m.content }}</span>
                </div>
              </div>

              <div v-else class="row ai">
                <div class="gutter">
                  <button
                    v-if="m.forms && m.forms.lay.doctor_note && !m.pending"
                    class="gutter-btn"
                    title="复制给医生看的摘要"
                    aria-label="复制给医生看的摘要"
                    @click="copyForDoctor(m)"
                  >
                    <AppIcon name="document" :size="16" />
                  </button>
                </div>

                <article class="answer-card" :class="{ 'is-error': m.error, 'is-emergency': m.emergency }">
                  <!-- 推理过程：实时展示 / 历史回放（事件 + 工具调用 + 证据快照） -->
                  <ReasoningPanel
                    v-if="m.role === 'assistant' && m.reasoning?.length"
                    :events="m.reasoning"
                    :evidence="m.reasoningEvidence || []"
                    :pending="m.pending"
                    :persisted="m.reasoningPersisted"
                  />

                  <template v-if="m.pending && !m.content">
                    <div v-if="!m.reasoning?.length" class="typing" aria-label="正在生成回答">
                      <span></span><span></span><span></span>
                    </div>
                  </template>

                  <template v-else-if="formOf(m)">
                    <header class="card-head">
                      <span class="card-title">结论</span>
                      <span
                        v-if="formOf(m)!.risk_level"
                        class="chip chip--risk"
                      >
                        <span class="dot" aria-hidden="true"></span>{{ formOf(m)!.risk_level }}
                      </span>
                      <span class="chip">
                        <span class="dot dot--grey" aria-hidden="true"></span>{{ audience === 'lay' ? '快速' : '专业' }}
                      </span>
                    </header>

                    <div class="card-body">
                      <p class="conclusion">{{ conclusionOf(formOf(m)!) }}</p>

                      <div v-for="(b, bi) in noteBlocksOf(formOf(m)!)" :key="bi" class="note-block">
                        <p class="note-title">{{ b.title }}</p>
                        <p class="note-text">{{ b.text }}</p>
                      </div>

                      <div v-if="sourcesOf(m).length" class="sources">
                        <p class="sources-label">
                          <AppIcon name="book" :size="14" />
                          <span>说明书出处</span>
                        </p>
                        <ul>
                          <li v-for="(s, i) in sourcesOf(m)" :key="i">
                            {{ s.drug }}说明书<span v-if="s.section"> ·【{{ s.section }}】</span>
                          </li>
                        </ul>
                      </div>

                      <div v-if="warningOf(formOf(m)!)" class="seek-doctor">
                        <svg width="14" height="14" viewBox="0 0 14 14" fill="none" aria-hidden="true">
                          <path d="M7 1.5 13 12H1L7 1.5Z" stroke="currentColor" stroke-width="1.2" stroke-linejoin="round" />
                          <path d="M7 5.2v3.2M7 10.3v.2" stroke="currentColor" stroke-width="1.2" stroke-linecap="round" />
                        </svg>
                        <p><strong>就医指征：</strong>{{ warningOf(formOf(m)!) }}</p>
                      </div>

                      <p v-if="m.safetyBlock" class="seek-doctor">{{ m.safetyBlock }}</p>

                      <p v-if="audience === 'pro' && m.citation && !m.citation.ok" class="citation-warning">
                        部分引用未通过来源校验，请谨慎采信。
                      </p>
                    </div>

                    <footer class="card-foot">
                      <div class="foot-actions">
                        <button @click="rate(m, 1)">有帮助</button>
                        <button @click="rate(m, -1)">没帮助</button>
                      </div>
                    </footer>
                  </template>

                  <template v-else>
                    <header class="card-head">
                      <span class="card-title">{{ m.error ? '请求失败' : '回答' }}</span>
                    </header>
                    <div class="card-body">
                      <p class="conclusion">{{ m.content }}</p>
                    </div>
                  </template>
                </article>
              </div>
            </template>
          </div>
        </div>
      </div>

      <!-- 输入区：输入框 + 底部工具栏 -->
      <div class="composer">
        <div class="composer-inner">
          <!-- 附件预览（发送前可删除；发送后随本条问题一起提交） -->
          <div v-if="attachments.length" class="attachment-list">
            <div v-for="item in attachments" :key="item.id" class="attachment-card">
              <span class="attachment-icon">
                <AppIcon name="document" :size="16" />
              </span>
              <div class="attachment-info">
                <p class="attachment-name">{{ item.name }}</p>
                <p class="attachment-meta">{{ attachmentMeta(item) }}</p>
              </div>
              <button
                class="attachment-del"
                type="button"
                :disabled="sending"
                :aria-label="`删除附件 ${item.name}`"
                @click="removeAttachment(item.id)"
              >
                <AppIcon name="close" :size="12" />
              </button>
            </div>
          </div>

          <div class="composer-box">
            <input
              ref="fileInput"
              class="hidden-file-input"
              type="file"
              multiple
              accept=".pdf,.docx,.txt,.jpg,.jpeg,.png"
              @change="onFilesSelected"
            />

            <el-input
              v-model="input"
              type="textarea"
              :rows="1"
              resize="none"
              placeholder="描述您的用药问题，例如：布洛芬和阿司匹林能一起吃吗？"
              :disabled="sending"
              aria-label="输入用药问题"
              @keydown.enter.exact.prevent="send"
            />

            <div class="composer-tools">
              <div class="tools-left">
                <!-- 唯一添加入口：点击加号只出现「上传文件或图片」 -->
                <div class="attach-wrap">
                  <button
                    class="tool-btn"
                    :class="{ active: attachmentMenuOpen }"
                    title="上传文件或图片"
                    aria-label="上传文件或图片"
                    aria-haspopup="menu"
                    :aria-expanded="attachmentMenuOpen"
                    :disabled="sending || attachments.length >= MAX_FILES"
                    @click="toggleAttachmentMenu"
                  >
                    <svg width="16" height="16" viewBox="0 0 16 16" fill="none" aria-hidden="true">
                      <path d="M8 3v10M3 8h10" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" />
                    </svg>
                  </button>

                  <div v-if="attachmentMenuOpen" class="attach-pop" role="menu">
                    <button class="attach-option" type="button" role="menuitem" @click="openFilePicker">
                      <span class="attach-option-icon">
                        <AppIcon name="upload" :size="16" />
                      </span>
                      <span class="attach-option-text">
                        <span class="opt-title">上传文件或图片</span>
                        <span class="opt-desc">PDF、DOCX、TXT、JPG、PNG</span>
                      </span>
                    </button>
                  </div>
                </div>
              </div>

              <div class="tools-right">
                <div class="model-menu">
                  <button
                    class="mode-pill model-pill"
                    title="选择本轮问答使用的模型"
                    aria-label="选择模型"
                    aria-haspopup="menu"
                    :aria-expanded="modelMenuOpen"
                    :disabled="sending"
                    @click="attachmentMenuOpen = false; modeMenuOpen = false; modelMenuOpen = !modelMenuOpen"
                  >
                    <span class="model-label">{{ selectedModelLabel }}</span>
                    <svg width="12" height="12" viewBox="0 0 12 12" fill="none" aria-hidden="true">
                      <path d="M3 4.5 6 7.5l3-3" stroke="currentColor" stroke-width="1.2" stroke-linecap="round" stroke-linejoin="round" />
                    </svg>
                  </button>

                  <div v-if="modelMenuOpen" class="mode-pop model-pop" role="menu">
                    <button
                      class="mode-opt"
                      :class="{ on: selectedModelId === '' }"
                      role="menuitem"
                      @click="chooseModel('')"
                    >
                      <span class="opt-title">默认模型</span>
                      <span class="opt-desc">跟随系统当前启用的模型</span>
                    </button>
                    <button
                      v-for="m in chatModels"
                      :key="m.id"
                      class="mode-opt"
                      :class="{ on: selectedModelId === m.id }"
                      role="menuitem"
                      @click="chooseModel(m.id)"
                    >
                      <span class="opt-title">
                        {{ m.model }}
                        <span v-if="m.active" class="model-tag">默认</span>
                      </span>
                      <span class="opt-desc">{{ m.protocol === 'openai' ? 'OpenAI 兼容' : m.protocol }}</span>
                    </button>
                    <p v-if="!chatModels.length" class="model-empty">暂无已添加的模型，请先在管理后台添加</p>
                  </div>
                </div>

                <div class="mode-menu">
                  <button
                    class="mode-pill"
                    aria-haspopup="menu"
                    :aria-expanded="modeMenuOpen"
                    @click="attachmentMenuOpen = false; modelMenuOpen = false; modeMenuOpen = !modeMenuOpen"
                  >
                    {{ audience === 'lay' ? '快速' : '专业' }}
                    <svg width="12" height="12" viewBox="0 0 12 12" fill="none" aria-hidden="true">
                      <path d="M3 4.5 6 7.5l3-3" stroke="currentColor" stroke-width="1.2" stroke-linecap="round" stroke-linejoin="round" />
                    </svg>
                  </button>

                  <div v-if="modeMenuOpen" class="mode-pop" role="menu">
                    <button
                      class="mode-opt"
                      :class="{ on: audience === 'lay' }"
                      role="menuitem"
                      @click="chooseAudience('lay')"
                    >
                      <span class="opt-title">快速</span>
                      <span class="opt-desc">结论优先，附就医指征</span>
                    </button>
                    <button
                      class="mode-opt"
                      :class="{ on: audience === 'pro' }"
                      role="menuitem"
                      @click="chooseAudience('pro')"
                    >
                      <span class="opt-title">专业</span>
                      <span class="opt-desc">信息完整，保留出处</span>
                    </button>
                  </div>
                </div>

                <button
                  class="send-circle"
                  :class="{ active: (input.trim() || attachments.length) && !sending }"
                  :disabled="sending || (!input.trim() && !attachments.length)"
                  aria-label="发送"
                  @click="send"
                >
                  <svg width="16" height="16" viewBox="0 0 16 16" fill="none" aria-hidden="true">
                    <path d="M8 12.5v-9M4.5 7 8 3.5 11.5 7" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" />
                  </svg>
                  <span class="sr-only">{{ sending ? '生成中' : '发送' }}</span>
                </button>
              </div>
            </div>

            <div v-if="modeMenuOpen || modelMenuOpen || attachmentMenuOpen" class="menu-scrim" @click="modeMenuOpen = false; modelMenuOpen = false; attachmentMenuOpen = false" />
          </div>
        </div>
      </div>
    </main>
  </div>
</template>

<style scoped>
.chat {
  display: flex;
  height: 100vh;
  overflow: hidden;
  background: var(--canvas);
}

/* ============================================================
   侧栏 230
   ============================================================ */
.rail {
  width: var(--sidebar);
  min-width: var(--sidebar);
  display: flex;
  flex-direction: column;
  background: var(--canvas-2);
  border-right: 1px solid var(--line);
}

.rail-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-2);
  height: var(--size-64);
  padding: 0 var(--space-3);
  flex-shrink: 0;
}

.rail-head .brand {
  gap: 6px;
}

.rail-head .brand-name {
  font-size: var(--text-13);
}

.rail-head .brand-en {
  font-size: 9px;
  letter-spacing: 0.06em;
}

.rail-close {
  display: none;
  align-items: center;
  justify-content: center;
  width: var(--size-32);
  height: var(--size-32);
  border: 0;
  background: transparent;
  color: var(--ink-2);
  cursor: pointer;
  border-radius: var(--radius-6);
}

.rail-label {
  padding: var(--space-2) var(--space-4) var(--space-2);
  font-size: var(--text-11);
  color: var(--ink-4);
}

.new-session {
  height: 36px;
  margin: var(--space-1) var(--space-4) var(--space-3);
  border: 1px solid var(--black);
  border-radius: var(--radius-6);
  background: var(--black);
  color: var(--ink-inverse);
  font-size: var(--text-13);
  font-weight: 500;
  cursor: pointer;
  transition: background-color var(--duration-2) var(--ease-out);
}

.new-session:hover {
  background: var(--black-hover);
}

.sessions {
  flex: 1;
  overflow-y: auto;
  padding: 0 var(--space-2) var(--space-4);
}

.group-label {
  padding: var(--space-4) var(--space-2) var(--space-1);
  font-size: var(--text-11);
  color: var(--ink-4);
}

.session {
  display: grid;
  grid-template-columns: var(--size-16) minmax(0, 1fr) var(--size-24);
  align-items: center;
  column-gap: var(--space-2);
  height: 34px;
  padding: 0 var(--space-2);
  border-radius: var(--radius-6);
  cursor: pointer;
  transition: background-color var(--duration-1) var(--ease-out);
}

.session:hover {
  background: var(--surface-3);
}

.session.active {
  background: var(--surface);
}

.session-icon {
  opacity: 0.55;
}

.session-title {
  font-size: var(--text-13);
  color: var(--ink);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.session.active .session-title {
  font-weight: 600;
}

.session-del {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: var(--size-24);
  height: var(--size-24);
  padding: 0;
  border: 0;
  background: transparent;
  border-radius: var(--radius-4);
  cursor: pointer;
  opacity: 0;
}

.session:hover .session-del {
  opacity: 0.7;
}

.session-del:hover {
  background: var(--surface-2);
  opacity: 1;
}

.rail-empty {
  padding: var(--space-6) var(--space-2);
  font-size: var(--text-12);
  color: var(--ink-3);
}

.rail-empty span {
  display: block;
  margin-top: var(--space-1);
  font-size: var(--text-11);
  color: var(--ink-4);
}

.rail-foot {
  flex-shrink: 0;
  border-top: 1px solid var(--line);
  padding: var(--space-3) var(--space-4);
}

.identity {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  padding: var(--space-1) 0 var(--space-3);
}

.avatar {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 26px;
  height: 26px;
  border-radius: var(--radius-6);
  /* 外 6 - 内边距 0：内文字无圆角，保持同心 */
  background: var(--surface-3);
  border: 1px solid var(--line);
  font-size: var(--text-12);
  font-weight: 600;
  color: var(--ink-2);
  flex-shrink: 0;
}

.identity-body {
  display: flex;
  flex-direction: column;
  gap: 1px;
  min-width: 0;
}

.identity-name {
  font-size: var(--text-13);
  font-weight: 600;
  line-height: 1.3;
}

.identity-desc {
  font-size: var(--text-11);
  color: var(--ink-3);
  line-height: 1.4;
}

.rail-admin {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  width: 100%;
  height: 32px;
  padding: 0 var(--space-2);
  border: 0;
  border-radius: var(--radius-6);
  background: transparent;
  font-size: var(--text-13);
  color: var(--ink-2);
  cursor: pointer;
  text-align: left;
}

.rail-admin:hover {
  background: var(--surface-3);
  color: var(--ink);
}

/* ============================================================
   主区
   ============================================================ */
.main {
  flex: 1;
  display: flex;
  flex-direction: column;
  min-width: 0;
  background: var(--canvas);
}

.menu-btn {
  display: none;
  align-items: center;
  justify-content: center;
  width: var(--size-32);
  height: var(--size-32);
  border: 0;
  background: transparent;
  color: var(--ink-2);
  cursor: pointer;
}

.main-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-6);
  height: var(--size-64);
  padding: 0 var(--space-8);
  border-bottom: 1px solid var(--line);
  flex-shrink: 0;
}

.head-title {
  display: flex;
  align-items: baseline;
  gap: var(--space-2);
  min-width: 0;
}

.crumb {
  font-size: var(--text-13);
  color: var(--ink-2);
  white-space: nowrap;
}

.head-name {
  font-size: var(--text-15);
  font-weight: 600;
  letter-spacing: -0.01em;
  white-space: nowrap;
}

.thread {
  flex: 1;
  overflow-y: auto;
  min-height: 0;
}

.thread-inner {
  width: 100%;
  max-width: var(--measure-thread);
  margin: 0 auto;
  padding: var(--space-10) var(--space-4) var(--space-6);
}

/* ---------- 空状态 ---------- */
.welcome {
  padding-top: var(--space-10);
}

.welcome-title {
  font-size: 24px;
  line-height: 1.4;
  font-weight: 600;
  letter-spacing: -0.01em;
}

.welcome-sub {
  margin-top: var(--space-3);
  max-width: 580px;
  font-size: var(--text-13);
  line-height: 1.8;
  color: var(--ink-2);
}

.suggestions {
  margin-top: var(--space-8);
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
}

.suggest {
  display: grid;
  grid-template-columns: 32px minmax(0, 1fr) 24px;
  align-items: center;
  gap: var(--space-3);
  width: 100%;
  min-height: 48px;
  padding: var(--space-2) var(--space-3);
  border: 1px solid var(--line);
  border-radius: var(--radius-8);
  background: var(--surface);
  text-align: left;
  cursor: pointer;
  transition: border-color var(--duration-2) var(--ease-out),
    background-color var(--duration-2) var(--ease-out);
}

.suggest:hover {
  border-color: var(--line-strong);
  background: var(--canvas-2);
}

.suggest-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: var(--size-32);
  height: var(--size-32);
  border-radius: var(--radius-6);
  background: var(--surface-2);
  flex-shrink: 0;
}

.suggest-text {
  font-size: var(--text-13);
  color: var(--ink);
}

.suggest-arrow {
  color: var(--ink-4);
  font-size: var(--text-14);
}

/* ---------- 消息 ---------- */
.messages {
  display: flex;
  flex-direction: column;
  gap: var(--space-6);
}

.row.user {
  display: flex;
  justify-content: flex-end;
}

.bubble {
  max-width: 72%;
  padding: 10px 14px;
  border-radius: var(--radius-8);
  background: var(--black);
  color: var(--ink-inverse);
  font-size: var(--text-13);
  line-height: 1.7;
  white-space: pre-wrap;
  word-break: break-word;
}

.row.ai {
  display: grid;
  grid-template-columns: var(--size-32) minmax(0, 1fr);
  gap: var(--space-2);
  align-items: start;
}

.gutter {
  padding-top: 1px;
}

.gutter-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: var(--size-32);
  height: var(--size-32);
  padding: 0;
  border: 1px solid var(--line);
  border-radius: var(--radius-8);
  background: var(--surface);
  cursor: pointer;
  transition: border-color var(--duration-2) var(--ease-out);
}

.gutter-btn:hover {
  border-color: var(--line-strong);
}

.answer-card {
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: var(--radius-12);
  padding: var(--space-6);
}

.answer-card.is-error .card-title {
  color: var(--danger);
}

.card-head {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  padding-bottom: var(--space-4);
  border-bottom: 1px solid var(--line);
}

.card-title {
  font-size: var(--text-15);
  font-weight: 600;
  margin-right: var(--space-1);
}

.dot--grey {
  background: var(--ink-3);
}

.card-body {
  padding-top: var(--space-5);
}

.conclusion {
  font-size: var(--text-14);
  line-height: var(--leading-body);
  color: var(--ink);
  white-space: pre-wrap;
  word-break: break-word;
}

.note-block {
  margin-top: var(--space-4);
}

.note-title {
  font-size: var(--text-12);
  font-weight: 600;
  color: var(--ink-2);
}

.note-text {
  margin-top: var(--space-1);
  font-size: var(--text-13);
  line-height: 1.85;
  color: var(--ink);
  white-space: pre-wrap;
}

/* 说明书出处 */
.sources {
  margin-top: var(--space-5);
}

.sources-label {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  font-size: var(--text-11);
  color: var(--ink-3);
}

.sources ul {
  margin-top: var(--space-2);
  display: flex;
  flex-direction: column;
  gap: var(--space-1);
}

.sources li {
  position: relative;
  padding-left: var(--space-3);
  font-size: var(--text-12);
  line-height: 1.7;
  color: var(--ink-2);
}

.sources li::before {
  content: '·';
  position: absolute;
  left: 0;
  color: var(--ink-4);
}

/* 就医指征 */
.seek-doctor {
  display: flex;
  align-items: flex-start;
  gap: var(--space-2);
  margin-top: var(--space-5);
  padding-left: var(--space-3);
  border-left: 2px solid var(--danger-line);
  color: var(--danger);
  font-size: var(--text-13);
  line-height: 1.75;
}

.seek-doctor svg {
  flex-shrink: 0;
  margin-top: 3px;
}

.seek-doctor strong {
  font-weight: 600;
}

.card-body .citation-warning {
  margin-top: var(--space-4);
}

/* 卡片页脚 */
.card-foot {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: var(--space-4);
  margin-top: var(--space-5);
  padding-top: var(--space-3);
  border-top: 1px solid var(--line);
}

.foot-actions {
  display: flex;
  gap: var(--space-4);
}

.foot-actions button {
  appearance: none;
  border: 0;
  background: none;
  padding: 0;
  font-size: var(--text-12);
  color: var(--ink-2);
  cursor: pointer;
  transition: color var(--duration-2) var(--ease-out);
}

.foot-actions button:hover {
  color: var(--ink);
}

/* typing */
.typing {
  display: flex;
  gap: var(--space-1);
  padding: var(--space-2) 0;
}

.typing span {
  width: 6px;
  height: 6px;
  border-radius: var(--radius-full);
  background: var(--ink-4);
  animation: blink 1.2s infinite;
}

.typing span:nth-child(2) { animation-delay: 0.2s; }
.typing span:nth-child(3) { animation-delay: 0.4s; }

@keyframes blink {
  0%, 80%, 100% { opacity: 0.2; }
  40% { opacity: 1; }
}

/* 骨架 */
.skeleton {
  padding-top: var(--space-4);
}

.sk-row {
  display: flex;
  margin-bottom: var(--space-6);
}

.sk-row.right {
  justify-content: flex-end;
}

.sk-block {
  width: 68%;
  padding: var(--space-4);
  border: 1px solid var(--line);
  border-radius: var(--radius-8);
  background: var(--surface);
}

.sk-line {
  height: 8px;
  border-radius: var(--radius-4);
  background: var(--surface-3);
  animation: pulse 1.6s var(--ease-out) infinite;
}

.sk-line + .sk-line {
  margin-top: var(--space-2);
}

.sk-line.short {
  width: 55%;
}

@keyframes pulse {
  0%, 100% { opacity: 1; }
  50% { opacity: 0.45; }
}

/* ---------- 输入区 ---------- */
.composer {
  flex-shrink: 0;
  padding: 0 var(--space-8) var(--space-4);
}

.composer-inner {
  width: 100%;
  max-width: var(--measure-thread);
  margin: 0 auto;
}

.composer-box {
  position: relative;
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
  padding: var(--space-3);
  border: 1px solid var(--line-strong);
  border-radius: var(--radius-12);
  background: var(--surface);
  transition: border-color var(--duration-2) var(--ease-out);
}

.composer-box:focus-within {
  border-color: var(--ink-3);
}

.composer-box :deep(.el-textarea__inner) {
  border: 0;
  box-shadow: none !important;
  padding: var(--space-1) var(--space-2);
  min-height: 36px !important;
  max-height: 160px;
  font-size: var(--text-13);
  line-height: 1.6;
  background: transparent;
  scrollbar-width: none;
}

.composer-box :deep(.el-textarea__inner::-webkit-scrollbar) {
  display: none;
}

.composer-tools {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-2);
}

.tools-left,
.tools-right {
  display: flex;
  align-items: center;
  gap: var(--space-2);
}

.tool-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  padding: 0;
  border: 0;
  border-radius: var(--radius-6);
  background: transparent;
  color: var(--ink-2);
  cursor: pointer;
  transition: background-color var(--duration-2) var(--ease-out);
}

.tool-btn:hover:not(:disabled) {
  background: var(--surface-2);
}

.tool-btn:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}

.mode-menu,
.model-menu {
  position: relative;
  z-index: 3;
}

.model-pill {
  max-width: 170px;
}

.model-label {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.model-pop {
  width: 220px;
  max-height: 260px;
  overflow-y: auto;
}

.model-tag {
  display: inline-block;
  margin-left: 6px;
  padding: 0 6px;
  border-radius: var(--radius-full);
  background: var(--surface-3);
  color: var(--ink-3);
  font-size: var(--text-11);
  line-height: 18px;
  vertical-align: 1px;
}

.model-empty {
  margin: 0;
  padding: var(--space-2) 10px;
  font-size: var(--text-12);
  line-height: 1.6;
  color: var(--ink-3);
}

.mode-pill {
  display: inline-flex;
  align-items: center;
  gap: var(--space-1);
  height: 30px;
  padding: 0 var(--space-3);
  border: 0;
  border-radius: var(--radius-full);
  background: var(--surface-2);
  font-size: var(--text-12);
  color: var(--ink);
  cursor: pointer;
  transition: background-color var(--duration-2) var(--ease-out);
}

.mode-pill:hover {
  background: var(--surface-3);
}

.mode-pop {
  position: absolute;
  right: 0;
  bottom: 38px;
  width: 260px;
  padding: 6px;
  border: 1px solid var(--line);
  border-radius: var(--radius-12);
  background: var(--surface);
  box-shadow: 0 20px 48px rgba(26, 26, 26, 0.1);
}

.mode-opt {
  display: flex;
  flex-direction: column;
  gap: 2px;
  width: 100%;
  padding: var(--space-2) 10px;
  border: 0;
  border-radius: var(--radius-6);
  background: transparent;
  text-align: left;
  cursor: pointer;
}

.mode-opt:hover {
  background: var(--surface-2);
}

.mode-opt.on {
  background: var(--surface-3);
}

.opt-title {
  font-size: var(--text-13);
  font-weight: 600;
  color: var(--ink);
}

.opt-desc {
  font-size: var(--text-11);
  color: var(--ink-3);
}

.send-circle {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  border: 0;
  border-radius: var(--radius-full);
  background: var(--surface-3);
  color: var(--ink-3);
  cursor: not-allowed;
  transition: background-color var(--duration-2) var(--ease-out);
}

.send-circle.active {
  background: var(--black);
  color: var(--ink-inverse);
  cursor: pointer;
}

.send-circle.active:hover {
  background: var(--black-hover);
}

.menu-scrim {
  position: fixed;
  inset: 0;
  z-index: 2;
}

.sr-only {
  position: absolute;
  width: 1px;
  height: 1px;
  padding: 0;
  margin: -1px;
  overflow: hidden;
  clip: rect(0, 0, 0, 0);
  white-space: nowrap;
  border: 0;
}

/* ---------- 当前对话附件（临时上下文） ---------- */
.attachment-list {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2);
  margin-bottom: var(--space-2);
}

.attachment-card {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  width: 220px;
  max-width: 100%;
  min-width: 0;
  padding: 8px 10px;
  border: 1px solid var(--line);
  border-radius: var(--radius-8);
  background: var(--surface);
}

.attachment-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  flex-shrink: 0;
  border-radius: var(--radius-6);
  background: var(--surface-2);
  color: var(--ink-2);
}

.attachment-info {
  flex: 1;
  min-width: 0;
}

.attachment-name {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: var(--text-12);
  color: var(--ink);
}

.attachment-meta {
  margin-top: 2px;
  font-size: var(--text-11);
  color: var(--ink-4);
}

.attachment-del {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 22px;
  height: 22px;
  flex-shrink: 0;
  padding: 0;
  border: 0;
  border-radius: var(--radius-4);
  background: transparent;
  color: var(--ink-3);
  cursor: pointer;
}

.attachment-del:hover:not(:disabled) {
  background: var(--surface-2);
  color: var(--ink);
}

.attachment-del:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}

.hidden-file-input {
  display: none;
}

.attach-wrap {
  position: relative;
}

.tool-btn.active {
  background: var(--surface-2);
  color: var(--ink);
}

.attach-pop {
  position: absolute;
  left: 0;
  bottom: 36px;
  z-index: 3;
  width: 240px;
  padding: 6px;
  border: 1px solid var(--line);
  border-radius: var(--radius-12);
  background: var(--surface);
  box-shadow: 0 20px 48px rgba(26, 26, 26, 0.1);
}

.attach-option {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  width: 100%;
  padding: 8px 10px;
  border: 0;
  border-radius: var(--radius-6);
  background: transparent;
  text-align: left;
  cursor: pointer;
}

.attach-option:hover {
  background: var(--surface-2);
}

.attach-option-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 30px;
  height: 30px;
  flex-shrink: 0;
  border-radius: var(--radius-6);
  background: var(--surface-2);
  color: var(--ink-2);
}

.attach-option-text {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

/* 用户消息气泡里的附件名 */
.message-attachments {
  display: flex;
  flex-direction: column;
  gap: 4px;
  margin-bottom: 6px;
}

.message-attachment {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: var(--text-12);
  color: var(--ink-inverse);
  opacity: 0.9;
  word-break: break-all;
}

@media (max-width: 600px) {
  .attachment-card {
    width: 100%;
  }
}

/* ============================================================
   窄屏
   ============================================================ */
@media (max-width: 1100px) {
  .main-head {
    padding: 0 var(--space-6);
  }
  .thread-inner,
  .composer-inner {
    max-width: 760px;
  }
}

@media (max-width: 768px) {
  .chat {
    height: 100dvh;
    flex-direction: column;
  }

  .scrim {
    position: fixed;
    inset: 0;
    background: rgba(26, 26, 26, 0.36);
    z-index: 20;
  }

  .rail {
    position: fixed;
    top: 0;
    bottom: 0;
    left: 0;
    z-index: 30;
    width: 280px;
    max-width: 84vw;
    min-width: 0;
    transform: translateX(-100%);
    transition: transform var(--duration-3) var(--ease-out);
  }

  .drawer-open .rail {
    transform: translateX(0);
  }

  .rail-close {
    display: inline-flex;
  }

  .main {
    flex: 1;
    min-height: 0;
  }

  .menu-btn {
    display: inline-flex;
  }

  .main-head {
    height: 56px;
    padding: 0 var(--space-3);
    gap: var(--space-2);
  }

  .crumb {
    display: none;
  }

  .head-name {
    font-size: var(--text-14);
  }

  .thread-inner {
    padding: var(--space-4) var(--space-4) var(--space-4);
  }

  .welcome {
    padding-top: var(--space-6);
  }

  .welcome-title {
    font-size: var(--text-20);
  }

  .welcome-sub {
    font-size: var(--text-12);
  }

  .suggestions {
    margin-top: var(--space-6);
  }

  .messages {
    gap: var(--space-5);
  }

  .bubble {
    max-width: 86%;
  }

  .row.ai {
    grid-template-columns: minmax(0, 1fr);
  }

  .gutter {
    display: none;
  }

  .answer-card {
    padding: var(--space-4);
  }

  .conclusion {
    font-size: var(--text-13);
  }

  .card-foot {
    flex-direction: column;
    align-items: flex-start;
    gap: var(--space-2);
  }

  .composer {
    padding: 0 var(--space-4) var(--space-3);
  }

  .composer-box {
    padding: var(--space-2);
  }

  .composer-box :deep(.el-textarea__inner) {
    font-size: var(--text-16);
    padding: var(--space-1);
  }

  .mode-pill {
    height: 28px;
    padding: 0 var(--space-2);
  }
}
</style>
