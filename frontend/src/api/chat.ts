// SSE 流式问答：POST /api/chat 返回 text/event-stream，逐事件回调。
import { getToken } from './http'
import { api } from './http'
import type { DualForms, EventPayload, Source } from '@/types'

export type ChatMode = 'quick' | 'professional'

export interface ChatRequest {
  question: string
  session_id?: string
  history?: { role: string; content: string }[]
  /** 当前问题的临时附件：随本条问题一起以 multipart 提交 */
  files?: File[]
  /** 当前问答选择的已添加模型 id；为空表示跟随系统默认模型 */
  model_id?: string
  /** 后端执行模式：快速仅降低一般问题检索深度，不影响安全检查 */
  mode: ChatMode
  /** 用于切换会话/新建会话时取消旧的流式请求（P2-04） */
  signal?: AbortSignal
}

type EventHandler = (ev: EventPayload) => void

export async function streamChat(
  req: ChatRequest,
  onEvent: EventHandler,
): Promise<void> {
  const headers: Record<string, string> = {}
  const token = getToken()
  if (token) headers.Authorization = `Bearer ${token}`

  let body: BodyInit
  if (req.files?.length) {
    // multipart 请求：不能手动设置 Content-Type，浏览器会自动生成 boundary
    const form = new FormData()
    form.append('question', req.question)
    form.append('session_id', req.session_id || '')
    form.append('history', JSON.stringify(req.history || []))
    form.append('stream', 'true')
    form.append('model_id', req.model_id || '')
    form.append('mode', req.mode)
    for (const file of req.files) {
      form.append('files', file, file.name)
    }
    body = form
  } else {
    headers['Content-Type'] = 'application/json'
    body = JSON.stringify({
      question: req.question,
      session_id: req.session_id,
      history: req.history,
      stream: true,
      model_id: req.model_id || '',
      mode: req.mode,
    })
  }

  const resp = await fetch('/api/chat', {
    method: 'POST',
    headers,
    body,
    credentials: 'same-origin',
    signal: req.signal,
  })

  if (!resp.ok || !resp.body) {
    let detail = `请求失败 (${resp.status})`
    try {
      const body = await resp.json()
      if (body?.detail) detail = typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail)
    } catch {
      /* ignore */
    }
    throw new Error(detail)
  }

  const reader = resp.body.getReader()
  const decoder = new TextDecoder('utf-8')
  let buffer = ''

  // SSE 帧间以空行分隔，每帧形如 "data: {...}\n\n"；按 \n\n 切分以兼容跨块事件
  const dispatch = (chunk: string): boolean => {
    for (const line of chunk.split('\n')) {
      const s = line.trim()
      if (!s.startsWith('data:')) continue
      const payload = s.slice(5).trim()
      if (!payload) continue
      try {
        onEvent(JSON.parse(payload) as EventPayload)
      } catch {
        /* 忽略无法解析的帧 */
      }
    }
    return true
  }

  while (true) {
    const { done, value } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })

    let idx = buffer.indexOf('\n\n')
    while (idx !== -1) {
      const frame = buffer.slice(0, idx)
      buffer = buffer.slice(idx + 2)
      dispatch(frame)
      idx = buffer.indexOf('\n\n')
    }
  }
  if (buffer.trim()) dispatch(buffer)
}
/**
 * F6 双形态渲染。
 *
 * 只做渲染层变换，**不会触发检索或模型调用**（需求 5.2 F6 明确要求
 * 「切换不触发重新检索，仅改变渲染层」）。因此切换形态零延迟、零成本。
 */
export function renderDualForm(answer: string, sources: Source[] = [], riskLevel = '') {
  return api.post<DualForms>('/api/render', {
    answer,
    sources,
    risk_level: riskLevel,
  })
}
