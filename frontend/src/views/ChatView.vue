<script setup lang="ts">
import { computed, nextTick, onMounted, reactive, ref, watch } from 'vue'
import { storeToRefs } from 'pinia'
import { useRoute } from 'vue-router'
import { ElMessage } from 'element-plus'
import AppIcon from '@/components/AppIcon.vue'
import ReasoningPanel from '@/components/reasoning/ReasoningPanel.vue'
import CitationText from '@/components/citation/CitationText.vue'
import EvidencePanel from '@/components/citation/EvidencePanel.vue'
import { useConversationStore } from '@/stores/conversations'
import { addFavorite } from '@/api/product'
import { streamChat } from '@/api/chat'
import { getReasoningByMessage } from '@/api/reasoning'
import { listChatModels } from '@/api/models'
import type { ChatModelOption } from '@/api/models'
import { renderDualForm } from '@/utils/dualForm'
import {
  createConversation,
  getHistory,
  sendFeedback,
} from '@/api/conversation'
import type {
  ChatAttachment,
  ChatMessage,
  EventPayload,
  MessageAttachment,
  ReasoningEvent,
  ReasoningEvidenceItem,
} from '@/types'

const route = useRoute()
const convStore = useConversationStore()
const { activeId } = storeToRefs(convStore)

const messages = ref<ChatMessage[]>([])
const input = ref('')
const sending = ref(false)
const scrollRef = ref<HTMLElement>()
const expandedNotes = reactive<Record<string, boolean>>({})
const feedbackRatings = reactive<Record<string, number>>({})

const audience = ref<'pro' | 'lay'>('lay')

/* ---------- 专业模式证据面板（全局复用，不嵌入每条消息） ---------- */
const evidenceOpen = ref(false)
const evidenceMessageId = ref('')
const activeEvidenceNumber = ref<number | null>(null)
const evidenceMessage = computed(
  () => messages.value.find((m) => m.id === evidenceMessageId.value) || null,
)
const evidenceSources = computed(() => evidenceMessage.value?.sources || [])
const evidenceCitations = computed(() => evidenceMessage.value?.citations || [])

function openMessageCitation(msg: ChatMessage, number: number) {
  if (audience.value !== 'pro' || msg.role !== 'assistant') return
  if (!msg.sources?.length) return
  evidenceMessageId.value = msg.id
  activeEvidenceNumber.value = number
  evidenceOpen.value = true
}

function closeEvidencePanel() {
  evidenceOpen.value = false
  evidenceMessageId.value = ''
  activeEvidenceNumber.value = null
}

/* ---------- 模型选择：列出管理后台里自己添加的自定义模型（默认跟随系统） ---------- */
const MODEL_STORAGE_KEY = 'medsafe_selected_model'
const chatModels = ref<ChatModelOption[]>([])
const selectedModelId = ref('')
const modelMenuOpen = ref(false)
const modelTrigger = ref<HTMLButtonElement>()
const modelPopup = ref<HTMLElement>()

// 手机软键盘和横屏会改变可见高度。弹层脱离输入框的滤镜与裁剪区域后按可见视口定位。
function placeModelMenu() {
  const trigger = modelTrigger.value
  const popup = modelPopup.value
  if (!trigger || !popup) return
  const rect = trigger.getBoundingClientRect()
  const viewport = window.visualViewport
  const left = (viewport?.offsetLeft ?? 0) + 12
  const top = (viewport?.offsetTop ?? 0) + 12
  const right = left + (viewport?.width ?? window.innerWidth) - 24
  const bottom = top + (viewport?.height ?? window.innerHeight) - 24
  const width = Math.min(280, right - left)
  const above = Math.min(bottom, rect.top - 8) - top
  const below = bottom - Math.max(top, rect.bottom + 8)
  const openAbove = above >= 260 || above >= below
  popup.style.width = width + 'px'
  popup.style.left = Math.max(left, Math.min(rect.right - width, right - width)) + 'px'
  popup.style.maxHeight = Math.min(260, Math.max(above, below)) + 'px'
  popup.style.top = (openAbove ? top + above - popup.offsetHeight : bottom - below) + 'px'
}

function closeModelMenu() {
  modelMenuOpen.value = false
  modelTrigger.value?.focus({ preventScroll: true })
}

watch(modelMenuOpen, (open, _, onCleanup) => {
  if (!open || !modelPopup.value || !modelTrigger.value) return
  placeModelMenu()
  const observer = new ResizeObserver(placeModelMenu)
  observer.observe(modelTrigger.value)
  observer.observe(modelPopup.value)
  const viewport = window.visualViewport
  viewport?.addEventListener('resize', placeModelMenu)
  viewport?.addEventListener('scroll', placeModelMenu)
  window.addEventListener('resize', placeModelMenu)
  modelPopup.value.querySelector<HTMLButtonElement>('.on')?.focus()
  onCleanup(() => {
    observer.disconnect()
    viewport?.removeEventListener('resize', placeModelMenu)
    viewport?.removeEventListener('scroll', placeModelMenu)
    window.removeEventListener('resize', placeModelMenu)
  })
}, { flush: 'post' })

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
  closeModelMenu()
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

const loadingSession = ref(false)

async function refreshConversations() {
  await convStore.refresh()
}

async function loadConversation(sessionId: string) {
  abortActiveRequests()
  closeEvidencePanel()
  const controller = new AbortController()
  historyController = controller
  const requestSeq = ++historyRequestSeq
  activeId.value = sessionId
  loadingSession.value = !!sessionId
  messages.value = []
  if (!sessionId) return
  try {
    const res = await getHistory(sessionId, 0, controller.signal)
    if (controller.signal.aborted || requestSeq !== historyRequestSeq ||
        activeId.value !== sessionId) {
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
      const meta = h.role === 'assistant' ? h.metadata || undefined : undefined
      list.push(reactive<ChatMessage>({
        id,
        role: h.role as 'user' | 'assistant',
        content: parsed.content,
        attachments: parsed.attachments,
        messageId: h.message_id || undefined,
        parentUserId: h.role === 'assistant' ? lastUserId : undefined,
        // 历史消息恢复证据与引用关系（旧消息 metadata 为空 → 不展示证据入口）
        sources: meta?.sources,
        citation: meta?.citation,
        citations: meta?.citations,
        citationComplete: h.role === 'assistant' && !!meta?.citation,
      }))
    }
    ensureFormsBatch(list)
    messages.value = list
    await restoreReasoningBatch(list)
    if (controller.signal.aborted || requestSeq !== historyRequestSeq) return
  } catch {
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

onMounted(async () => {
  await Promise.all([convStore.fetch(), refreshChatModels()])
  await loadConversation(String(route.query.session_id || ''))
})

watch(
  () => route.query.session_id,
  (sessionId) => {
    void loadConversation(String(sessionId || ''))
  },
)

function noteKey(id: string, index: number) {
  return `${id}:${index}`
}

function isNoteOpen(id: string, index: number) {
  return expandedNotes[noteKey(id, index)] === true
}

function toggleNote(id: string, index: number) {
  const key = noteKey(id, index)
  expandedNotes[key] = !expandedNotes[key]
}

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
        mode: audience.value === 'pro' ? 'professional' : 'quick',
        signal: controller.signal,
      },
      (ev: EventPayload) => handleEvent(ev, assistantMsg),
    )
  } catch (e) {
    if (!controller.signal.aborted) {
      assistantMsg.content = e instanceof Error ? e.message : '请求出错，请稍后重试'
      assistantMsg.error = true
      assistantMsg.pending = false
      assistantMsg.citationComplete = false
      if (assistantMsg.reasoning?.length) {
        assistantMsg.reasoningStatus = 'failed'
      }
    }
  } finally {
    if (controller.signal.aborted) {
      assistantMsg.pending = false
      // 中断的对话不能标记为引用完整
      assistantMsg.citationComplete = false
      if (assistantMsg.reasoning?.length) {
        assistantMsg.reasoningStatus = 'interrupted'
      }
    }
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
      msg.sources = ev.sources || []
      msg.citation = ev.citation
      msg.citations = ev.citations || []
      break
    case 'done':
      if (!msg.content && ev.answer) msg.content = ev.answer
      msg.sources = ev.sources || msg.sources
      msg.citation = ev.citation || msg.citation
      msg.citations = ev.citations || msg.citations
      // 只有收到 done 事件才视为引用核验流程完整结束
      msg.citationComplete = !!(ev.citation || (ev.sources && ev.sources.length))
      msg.noMatch = !!ev.no_match
      if (typeof ev.trace_id === 'string') msg.traceId = ev.trace_id
      if (typeof ev.message_id === 'string') msg.messageId = ev.message_id
      if (typeof ev.reasoning_persisted === 'boolean') {
        msg.reasoningPersisted = ev.reasoning_persisted
      }
      if (typeof ev.reasoning_duration_ms === 'number') {
        msg.reasoningDurationMs = ev.reasoning_duration_ms
      }
      if (ev.reasoning_status) {
        msg.reasoningStatus = ev.reasoning_status
      }
      msg.pending = false
      void ensureForms(msg)
      break
    case 'error':
      msg.content = ev.message || '生成回答时发生错误'
      msg.error = true
      msg.pending = false
      msg.citationComplete = false
      if (msg.reasoning?.length) {
        msg.reasoningStatus = 'failed'
      }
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
  // 快速模式不强制展示原文阅读器：切到快速时收起证据面板
  if (v === 'lay') closeEvidencePanel()
}

// 服务端统一追加的声明独立展示，避免被编入最后一个折叠章节。
const disclaimerPattern = /\n+---\s*\n\*(免责声明：[^\n]+)\*\s*$/

function answerForms(msg: ChatMessage) {
  return renderDualForm(msg.content.replace(disclaimerPattern, ''), msg.sources || [])
}

async function ensureForms(msg: ChatMessage) {
  if (msg.forms || !msg.content || msg.role !== 'assistant') return
  msg.forms = answerForms(msg)
}

function ensureFormsBatch(list: ChatMessage[]) {
  for (const m of list) {
    if (m.role === 'assistant' && m.content && !m.forms) {
      m.forms = answerForms(m)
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
        message.reasoning = [...(trace.events || [])]
          .sort((a, b) => a.sequence - b.sequence)
        message.reasoningEvidence = trace.evidence || []
        message.reasoningPersisted = true
        // 历史消息不处于生成状态
        message.pending = false
        if (trace.status === 'failed') {
          message.reasoningStatus = 'failed'
        } else if (trace.status === 'warning') {
          message.reasoningStatus = 'warning'
        }
        // 优先采用服务端记录的耗时；旧轨迹没有 duration_ms 时按起止时间兜底计算
        let durationMs: number | undefined
        if (typeof trace.duration_ms === 'number') {
          durationMs = trace.duration_ms
        } else {
          const start = Date.parse(trace.started_at || '')
          const end = Date.parse(trace.completed_at || '')
          if (
            Number.isFinite(start) &&
            Number.isFinite(end) &&
            end >= start
          ) {
            durationMs = end - start
          }
        }
        if (durationMs !== undefined) {
          message.reasoningDurationMs = durationMs
        }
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

function displayText(text: string) {
  const plain = text.replace(/\*\*(.+?)\*\*/g, '$1').replace(/^#{1,6}\s+/gm, '')
  return audience.value === 'lay' ? plain.replace(/[ \t]*\[\d+(?:[,， ]+\d+)*\]/g, '') : plain
}

// 首段已经按结论优先排好序。展示全文，避免摘要截断条件或引用。
function conclusionOf(f: { blocks: Array<{ title: string; text: string }>; headline: string }) {
  const first = f.blocks[0]
  return displayText(first?.text || f.headline || '').replace(/^【[^】]*结论[^】]*】/, '')
}

function noteBlocksOf(f: { blocks: Array<{ title: string; text: string }> }) {
  const end = audience.value === 'lay' ? -1 : undefined
  return f.blocks.slice(1, end).map(({ title, text }) => ({
    title,
    text: displayText(text.startsWith(`【${title}】`) ? text.slice(title.length + 2) : text),
  }))
}

/** 只单独展示系统追加的就医提示，保留原文中的所有就医章节与引用。 */
function warningOf(f: { blocks: Array<{ title: string; text: string }> }) {
  return audience.value === 'lay' ? f.blocks.at(-1)?.text : ''
}

/** 说明书出处：仅专业模式展示；快速模式只保留结论与安全提示 */
function sourcesOf(m: ChatMessage) {
  return audience.value === 'pro' ? (m.sources || []) : []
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
    feedbackRatings[msg.id] = rating
    ElMessage.success(rating === 1 ? '感谢反馈' : '已记录，我们会改进')
  } catch {
    ElMessage.warning('反馈提交失败')
  }
}

async function favoriteAnswer(msg: ChatMessage) {
  if (!msg.id) {
    ElMessage.warning('该回答暂无可收藏标识')
    return
  }
  try {
    await addFavorite({
      message_id: msg.id,
      title: '用药咨询',
      content: msg.content.slice(0, 20000),
    })
    ElMessage.success('已收藏')
  } catch (e) {
    ElMessage.error(e instanceof Error ? e.message : '收藏失败')
  }
}

</script>

<template>
  <div class="chat">

    <!-- 主区 -->
    <main class="main">
      <header class="main-head">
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
                <article class="answer-card" :class="{ 'is-error': m.error, 'is-emergency': m.emergency }">
                  <!-- 推理过程：实时展示 / 历史回放（事件 + 工具调用 + 证据快照） -->
                  <ReasoningPanel
                    v-if="m.role === 'assistant' && m.reasoning?.length"
                    :events="m.reasoning"
                    :evidence="m.reasoningEvidence || []"
                    :pending="m.pending"
                    :persisted="m.reasoningPersisted"
                    :duration-ms="m.reasoningDurationMs"
                    :status="m.reasoningStatus"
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
                      <span
                        v-if="audience === 'pro' && m.citationComplete && m.citation && (m.citation.cited?.length || !m.citation.ok)"
                        class="chip"
                        :class="m.citation.ok ? 'chip--ok' : 'chip--risk'"
                        :title="m.citation.ok ? '回答中的引用已通过来源校验' : '部分引用未通过来源校验，请点击引用核对原文'"
                      >
                        <span class="dot" aria-hidden="true"></span>{{ m.citation.ok ? '证据已核验' : '引用待核验' }}
                      </span>
                    </header>

                    <div class="card-body">
                      <p class="conclusion">
                        <CitationText
                          v-if="audience === 'pro' && m.sources?.length"
                          :text="conclusionOf(formOf(m)!)"
                          :sources="m.sources"
                          :citations="m.citations"
                          :active-number="evidenceMessageId === m.id ? activeEvidenceNumber : null"
                          @open="openMessageCitation(m, $event)"
                        />
                        <template v-else>{{ conclusionOf(formOf(m)!) }}</template>
                      </p>

                      <div v-for="(b, bi) in noteBlocksOf(formOf(m)!)" :key="bi" class="note-block">
                        <button
                          type="button"
                          class="note-toggle"
                          :aria-expanded="isNoteOpen(m.id, bi)"
                          :aria-controls="`note-${m.id}-${bi}`"
                          @click="toggleNote(m.id, bi)"
                        >
                          <span class="note-title">{{ b.title }}</span>
                          <svg
                            class="note-chevron"
                            :class="{ open: isNoteOpen(m.id, bi) }"
                            width="12"
                            height="12"
                            viewBox="0 0 12 12"
                            fill="none"
                            aria-hidden="true"
                          >
                            <path d="m3 4.5 3 3 3-3" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round" />
                          </svg>
                        </button>
                        <div v-if="isNoteOpen(m.id, bi)" :id="`note-${m.id}-${bi}`" class="note-body">
                          <p class="note-text">
                            <CitationText
                              v-if="audience === 'pro' && m.sources?.length"
                              :text="b.text"
                              :sources="m.sources"
                              :citations="m.citations"
                              :active-number="evidenceMessageId === m.id ? activeEvidenceNumber : null"
                              @open="openMessageCitation(m, $event)"
                            />
                            <template v-else>{{ b.text }}</template>
                          </p>
                        </div>
                      </div>

                      <div v-if="sourcesOf(m).length" class="sources">
                        <p class="sources-label">
                          <AppIcon name="book" :size="14" />
                          <span>引用来源</span>
                          <span class="sources-count">{{ sourcesOf(m).length }} 条证据</span>
                        </p>
                        <ul class="source-list">
                          <li v-for="(s, i) in sourcesOf(m)" :key="s.evidence_id || `${m.id}-${i}`">
                            <button
                              type="button"
                              class="source-item"
                              :class="{
                                active: evidenceMessageId === m.id && activeEvidenceNumber === i + 1,
                              }"
                              @click="openMessageCitation(m, i + 1)"
                            >
                              <span class="source-num">[{{ i + 1 }}]</span>
                              <span class="source-name">
                                {{ s.title || `${s.drug}说明书` }}
                                <span v-if="s.section" class="source-section">·【{{ s.section }}】</span>
                              </span>
                              <span v-if="s.location_available" class="source-loc">
                                {{
                                  s.document_format === 'pdf' && s.page_number
                                    ? `第 ${s.page_number} 页`
                                    : s.line_start
                                      ? `第 ${s.line_start} 行`
                                      : '已定位'
                                }}
                              </span>
                              <span v-else-if="s.source_type === 'ddi_database'" class="source-loc">
                                数据库证据
                              </span>
                              <span class="source-open">查看原文 →</span>
                            </button>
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

                      <p v-if="m.sources?.some(s => s.source_type === 'third_party_leaflet') && !m.content.includes('未经医学审核')" class="answer-disclaimer">
                        部分资料由第三方整理，未经医学审核。风险标签由规则生成，请核对正式说明书。
                      </p>
                      <p v-if="disclaimerPattern.test(m.content)" class="answer-disclaimer">
                        {{ m.content.match(disclaimerPattern)?.[1] }}
                      </p>
                      <p v-if="m.safetyBlock" class="seek-doctor">{{ m.safetyBlock }}</p>

                      <p v-if="audience === 'pro' && m.citation && !m.citation.ok" class="citation-warning">
                        部分引用未通过来源校验，请谨慎采信。
                      </p>
                    </div>

                    <footer class="card-foot">
                      <div class="foot-actions">
                        <button
                          :class="{ on: feedbackRatings[m.id] === 1 }"
                          :disabled="!!feedbackRatings[m.id]"
                          @click="rate(m, 1)"
                        >有帮助</button>
                        <button
                          :class="{ on: feedbackRatings[m.id] === -1 }"
                          :disabled="!!feedbackRatings[m.id]"
                          @click="rate(m, -1)"
                        >没帮助</button>
                        <button type="button" @click="favoriteAnswer(m)">收藏</button>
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
                    ref="modelTrigger"
                    class="mode-pill model-pill"
                    aria-controls="chat-model-options"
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

                  <Teleport to="body">
                    <div v-if="modelMenuOpen" class="model-overlay" @click.self="closeModelMenu" @keydown.esc.prevent="closeModelMenu">
                      <div id="chat-model-options" ref="modelPopup" class="mode-pop model-pop" role="menu" aria-label="选择模型">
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
                  </Teleport>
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
                    <path d="M2.5 7.2 13.5 2.5 8.8 13.5 7.2 8.8 2.5 7.2Z M7.2 8.8 13.5 2.5" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" />
                  </svg>
                  <span class="sr-only">{{ sending ? '生成中' : '发送' }}</span>
                </button>
              </div>
            </div>

            <div v-if="modeMenuOpen || attachmentMenuOpen" class="menu-scrim" @click="modeMenuOpen = false; modelMenuOpen = false; attachmentMenuOpen = false" />
          </div>
        </div>
      </div>
    </main>

    <!-- 专业模式：全局复用的右侧证据侧边栏（答案 [n] 引用 → 证据卡片 + 原文定位高亮） -->
    <div
      v-if="evidenceOpen && evidenceMessage"
      class="evidence-scrim"
      aria-hidden="true"
      @click="closeEvidencePanel"
    ></div>
    <EvidencePanel
      v-if="evidenceOpen && evidenceMessage"
      :sources="evidenceSources"
      :citations="evidenceCitations"
      :active-number="activeEvidenceNumber"
      @select="activeEvidenceNumber = $event"
      @close="closeEvidencePanel"
    />
  </div>
</template>

<style scoped>
.chat {
  display: flex;
  height: 100%;
  min-height: 0;
  overflow: hidden;
  background: transparent;
}

/* ============================================================
   侧栏 230
   ============================================================ */
.rail {
  position: relative;
  z-index: 10;
  width: var(--sidebar);
  min-width: var(--sidebar);
  height: 100%;
  min-height: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  background: #f7f7f5;
  border-right: 1px solid #e7e7e4;
}

.rail-brand {
  display: flex;
  align-items: center;
  gap: 8px;
  margin: 0 12px 8px;
  padding: 12px 4px 8px;
  flex-shrink: 0;
}

.rail-brand-link {
  display: flex;
  flex: 1;
  align-items: center;
  gap: 10px;
  min-width: 0;
}

.rail-brand-text {
  display: flex;
  min-width: 0;
  flex-direction: column;
  gap: 2px;
}

.rail-brand-text strong {
  font-size: 16px;
  font-weight: 700;
  line-height: 1.2;
  letter-spacing: -0.02em;
  color: var(--ink);
}

.rail-brand-text span {
  font-size: var(--text-11);
  color: #8b8b86;
}

.rail-pill {
  display: inline-flex;
  flex-shrink: 0;
  align-items: center;
  height: 22px;
  margin-left: auto;
  padding: 0 8px;
  border-radius: var(--radius-full);
  background: #ececeb;
  color: #5f5f5a;
  font-size: 10px;
  font-weight: 500;
  white-space: nowrap;
}

.rail-top {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  padding: 0 12px 8px;
  flex-shrink: 0;
}

.rail-close {
  display: none;
  align-items: center;
  justify-content: center;
  width: var(--size-32);
  height: var(--size-32);
  flex-shrink: 0;
  border: 1px solid var(--line);
  background: var(--surface);
  color: var(--ink-2);
  cursor: pointer;
  border-radius: var(--radius-6);
}

.rail-search-wrap {
  position: relative;
  margin-top: 4px;
  padding: 0 12px 8px;
  flex-shrink: 0;
}

.rail-search {
  height: 34px;
  padding-right: var(--space-6);
  border-color: #e3e3df;
  border-radius: 10px;
  background: #fff;
  font-size: var(--text-12);
}

.rail-search-clear {
  position: absolute;
  top: 50%;
  right: calc(var(--space-3) + var(--space-2));
  transform: translateY(-50%);
  width: 20px;
  height: 20px;
  padding: 0;
  border: 0;
  border-radius: var(--radius-4);
  background: transparent;
  color: var(--ink-3);
  font-size: var(--text-14);
  line-height: 1;
  cursor: pointer;
}

.rail-search-clear:hover {
  background: var(--surface-2);
  color: var(--ink);
}

.rail-label {
  flex-shrink: 0;
  padding: 8px 22px 4px;
  font-size: 12px;
  font-weight: 500;
  letter-spacing: 0;
  color: #8b8b86;
}

.new-session {
  display: flex;
  flex: 1;
  align-items: center;
  gap: 10px;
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

.new-session:hover {
  background: #e8e8e5;
}

.new-session-icon {
  flex-shrink: 0;
  color: var(--ink);
}

.sessions {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  overscroll-behavior: contain;
  padding: 0 8px 8px;
}

.group-label {
  padding: 10px 10px 2px;
  font-size: var(--text-11);
  color: #8b8b86;
}

.session {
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

.session:hover {
  background: rgba(0, 0, 0, 0.04);
}

.session.active {
  background: #ebebe9;
}

.session-title {
  overflow: hidden;
  font-size: var(--text-13);
  color: #3a3a37;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.session.active .session-title {
  color: var(--ink);
  font-weight: 600;
}

.session-time {
  flex-shrink: 0;
  font-size: 10px;
  color: var(--ink-4);
  transition: opacity 0.16s ease;
}

.session-del {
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
  background: transparent;
  border-radius: 6px;
  cursor: pointer;
  opacity: 0;
  transform: translateY(-50%);
  transition: opacity 0.16s ease, background-color 0.16s ease;
}

.session-del :deep(img) {
  filter: grayscale(1) brightness(0.4);
}

.session:hover .session-time {
  opacity: 0;
}

.session:hover .session-del {
  opacity: 0.7;
}

.session-del:hover {
  background: rgba(0, 0, 0, 0.06);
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

.rail-clear {
  appearance: none;
  margin-top: var(--space-2);
  padding: 0;
  border: 0;
  background: none;
  font-size: var(--text-12);
  color: var(--ink-2);
  cursor: pointer;
  text-decoration: underline;
  text-underline-offset: 3px;
}

.rail-clear:hover {
  color: var(--ink);
}

.rail-foot {
  flex-shrink: 0;
  border-top: 1px solid #e7e7e4;
  padding: 12px;
  background: transparent;
}

.rail-foot-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-2);
}

.identity {
  display: flex;
  flex: 1;
  min-width: 0;
  align-items: center;
  gap: var(--space-2);
}

.avatar {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  flex-shrink: 0;
  border: 0;
  border-radius: var(--radius-full);
  background: #1fa36b;
  color: #fff;
  font-size: var(--text-12);
  font-weight: 600;
}

.identity-body {
  display: flex;
  flex-direction: column;
  gap: 1px;
  min-width: 0;
}

.identity-name {
  overflow: hidden;
  font-size: var(--text-13);
  font-weight: 600;
  line-height: 1.3;
  color: var(--ink);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.identity-desc {
  overflow: hidden;
  font-size: var(--text-11);
  color: #8b8b86;
  line-height: 1.4;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.rail-admin {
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

.rail-admin :deep(img) {
  filter: grayscale(1) brightness(0.4);
}

.rail-admin:hover {
  background: #ececeb;
  color: var(--ink);
}

/* ============================================================
   主区
   ============================================================ */
.main {
  flex: 1;
  min-height: 0;
  min-width: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  background: transparent;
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
  border-bottom: 1px solid var(--line-glass);
  background: rgba(255, 255, 255, 0.36);
  -webkit-backdrop-filter: blur(18px) saturate(140%);
  backdrop-filter: blur(18px) saturate(140%);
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
  min-height: 0;
  overflow-y: auto;
  overscroll-behavior: contain;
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
  border: 1px solid var(--line-glass);
  border-radius: var(--radius-8);
  background: var(--surface-glass);
  box-shadow: var(--shadow-card);
  -webkit-backdrop-filter: blur(16px) saturate(140%);
  backdrop-filter: blur(16px) saturate(140%);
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

.answer-card {
  background: var(--surface-glass-strong);
  border: 1px solid var(--line-glass);
  border-radius: var(--radius-12);
  box-shadow: var(--shadow-soft);
  -webkit-backdrop-filter: blur(20px) saturate(150%);
  backdrop-filter: blur(20px) saturate(150%);
  padding: var(--space-6);
}

.answer-card.is-error .card-title {
  color: var(--danger);
}

.answer-card.is-emergency {
  border-left: 3px solid var(--danger);
  background: var(--danger-soft);
}

.answer-card.is-emergency .card-title {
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
  margin-top: var(--space-2);
  border-top: 1px solid var(--line);
}

.note-toggle {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-2);
  width: 100%;
  min-height: 44px;
  padding: var(--space-2) 0;
  border: 0;
  background: transparent;
  text-align: left;
  cursor: pointer;
}

.note-title {
  font-size: var(--text-12);
  font-weight: 600;
  color: var(--ink-2);
}

.note-toggle:hover .note-title {
  color: var(--ink);
}

.note-chevron {
  flex-shrink: 0;
  color: var(--ink-4);
  transition: transform var(--duration-2) var(--ease-out);
}

.note-chevron.open {
  transform: rotate(180deg);
}

.note-body {
  padding-bottom: var(--space-2);
}

.note-text {
  margin-top: var(--space-1);
  font-size: var(--text-13);
  line-height: 1.85;
  color: var(--ink);
  white-space: pre-wrap;
}

/* 引用来源（专业模式：可点击打开证据面板） */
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

.sources-count {
  padding: 1px 6px;
  border-radius: var(--radius-full);
  background: var(--surface-2);
  color: var(--ink-3);
  font-size: 10px;
  line-height: 16px;
}

.source-list {
  margin-top: var(--space-2);
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.source-item {
  display: flex;
  align-items: center;
  gap: 6px;
  width: 100%;
  min-width: 0;
  padding: 6px 8px;
  border: 1px solid transparent;
  border-radius: var(--radius-6);
  background: transparent;
  text-align: left;
  cursor: pointer;
  font: inherit;
  transition: background-color var(--duration-2) var(--ease-out),
    border-color var(--duration-2) var(--ease-out);
}

.source-item:hover {
  background: var(--surface-2);
}

.source-item.active {
  background: var(--accent-soft);
  border-color: var(--accent-line);
}

.source-num {
  flex-shrink: 0;
  font-size: var(--text-12);
  font-weight: 600;
  color: var(--accent-hover);
}

.source-name {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: var(--text-12);
  color: var(--ink-2);
}

.source-section {
  color: var(--ink-3);
}

.source-loc {
  flex-shrink: 0;
  font-size: 10px;
  color: var(--ink-3);
  white-space: nowrap;
}

.source-open {
  flex-shrink: 0;
  font-size: var(--text-11);
  color: var(--accent-hover);
  white-space: nowrap;
}

.evidence-scrim {
  display: none;
}

@media (max-width: 1180px) {
  .evidence-scrim {
    display: block;
    position: fixed;
    inset: 0;
    z-index: 35;
    background: rgba(26, 26, 26, 0.32);
  }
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

.answer-disclaimer {
  margin: 12px 0 0;
  font-size: 12px;
  line-height: 1.6;
  color: var(--text-secondary, #666);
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

.foot-actions button.on {
  color: var(--ink);
  font-weight: 600;
  text-decoration: underline;
  text-underline-offset: 3px;
}

.foot-actions button:disabled {
  cursor: default;
}

.foot-actions button:disabled:not(.on) {
  color: var(--ink-4);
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
  position: relative;
  z-index: 2;
  flex-shrink: 0;
  padding: 0 var(--space-8) var(--space-4);
  background: linear-gradient(to top, rgba(247, 247, 243, 0.92), rgba(247, 247, 243, 0));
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
  border: 1px solid var(--line-glass);
  border-radius: var(--radius-12);
  background: var(--surface-glass-strong);
  box-shadow: var(--shadow-soft);
  -webkit-backdrop-filter: blur(22px) saturate(150%);
  backdrop-filter: blur(22px) saturate(150%);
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

.model-overlay {
  position: fixed;
  inset: 0;
  z-index: 2000;
}

.mode-pop.model-pop {
  position: fixed;
  inset: auto;
  box-sizing: border-box;
  overflow-y: auto;
  overscroll-behavior: contain;
  overflow-wrap: anywhere;
}

.model-pop .mode-opt:focus-visible {
  outline-offset: -2px;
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
    height: 100%;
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
  .rail-pill {
    display: none;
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

  .tools-right, .model-menu {
    min-width: 0;
  }

  .mode-menu, .send-circle, .model-pill svg {
    flex-shrink: 0;
  }

  .model-pill {
    max-width: min(170px, 100%);
  }

  .mode-pill {
    height: 28px;
    padding: 0 var(--space-2);
  }
}
</style>
