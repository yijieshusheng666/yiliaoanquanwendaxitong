// 与后端 SSE 事件协议、REST 返回结构对应的类型定义

import type { AnswerCitation, EvidenceBoundingBox } from './evidence'

export type {
  AnswerCitation,
  CitationStatus,
  DocumentContentPayload,
  EvidenceBoundingBox,
  EvidenceDetail,
  EvidenceDocumentInfo,
  EvidenceLocation,
  MessageEvidenceMetadata,
} from './evidence'

export interface Source {
  drug: string
  section: string
  text: string
  /* ---------- 证据级引用字段（后端按 SQLite 定位库补全） ---------- */
  source_id?: string
  title?: string
  source_type?: string
  organization?: string
  version?: string | null
  evidence_level?: string
  verified?: boolean
  evidence_id?: string
  chunk_id?: string
  document_id?: string
  document_name?: string | null
  document_version?: string | null
  document_hash?: string | null
  document_format?: string | null
  section_title?: string
  page_number?: number | null
  start_offset?: number | null
  end_offset?: number | null
  line_start?: number | null
  line_end?: number | null
  bounding_boxes?: EvidenceBoundingBox[]
  location_available?: boolean
  document_url?: string | null
  content_url?: string | null
  snippet?: string
  content?: string
  [key: string]: unknown
}

export interface Citation {
  ok: boolean
  cited: number[]
  out_of_range: number[]
  missing_anchor: number[]
  sources_empty: boolean
  unsupported?: number[]
  warnings?: string[]
}

/* ---------- V2 可追溯推理 ---------- */
export type ReasoningStatus =
  | 'running'
  | 'completed'
  | 'warning'
  | 'failed'
  | 'skipped'

/** 证据快照：保存当时实际使用的资料内容、版本与哈希 */
export interface ReasoningEvidenceItem {
  id: string
  trace_id?: string
  event_id?: string | null
  source_id?: string
  chunk_id?: string | null
  page?: number | null
  evidence_type: string
  snapshot: Record<string, any>
  content_hash?: string
  version?: string | null
  created_at?: string
}

/** 可用于原文定位的证据对象（扩展现有推理证据，不另建一套体系）。 */
export interface EvidenceItem extends ReasoningEvidenceItem {
  source_name?: string
  section?: string
  text?: string
  document_id?: string
  document_version_id?: string
  page_number?: number
  start_offset?: number
  end_offset?: number
  source_hash?: string
}

/** 单条推理事件（实时 SSE 与历史回放使用同一结构） */
export interface ReasoningEvent {
  id: string
  trace_id: string
  message_id?: string
  sequence: number
  event_type: string
  stage: string
  status: ReasoningStatus
  title: string
  detail?: string
  tool_name?: string | null
  evidence_ids?: string[]
  /** 仅实时 SSE 事件携带：方便未刷新时直接展示证据摘要 */
  evidence?: ReasoningEvidenceItem[]
  payload?: Record<string, any>
  created_at?: string
}

/** 历史推理轨迹（GET /api/reasoning/{trace_id} 或 /message/{message_id}） */
export interface ReasoningTrace {
  trace_id: string
  conversation_id: string
  message_id: string
  question: string
  status: string
  protocol_version: string
  started_at: string
  completed_at?: string | null
  /** 后端 Recorder 记录的真实推理耗时（毫秒） */
  duration_ms?: number | null
  events: ReasoningEvent[]
  evidence?: ReasoningEvidenceItem[]
}

/** 输入区待发送的临时附件（随本条问题一起提交，不单独上传） */
export interface ChatAttachment {
  id: string
  name: string
  size: number
  type: string
  file: File
  status: 'ready' | 'uploading' | 'error'
}

/** 消息气泡中展示的附件信息（历史只保留名称） */
export interface MessageAttachment {
  name: string
  size: number
  type: string
}

export interface ChatMessage {
  id: string
  role: 'user' | 'assistant'
  content: string
  /** 用户消息随附的文件（仅展示；历史恢复时只有名称） */
  attachments?: MessageAttachment[]
  sources?: Source[]
  citation?: Citation
  /** 证据级引用：答案 [n] 与 evidence_id 的绑定及逐条核验状态 */
  citations?: AnswerCitation[]
  /** 仅 done 事件 / 历史已完成消息置 true；中断或失败不标记引用完整 */
  citationComplete?: boolean
  emergency?: boolean
  noMatch?: boolean
  pending?: boolean
  error?: boolean
  // F7：被「把未知说成已知」规则拦截时追加的警示
  safetyBlock?: string
  // F6：双形态渲染结果（专业 / 通俗）
  forms?: DualForms
  /** 用户当前选择的形态：pro=专业（医生） lay=通俗（个人） */
  audience?: 'pro' | 'lay'
  /** 推理过程（实时事件或历史回放恢复的事件列表） */
  reasoning?: ReasoningEvent[]
  /** 推理过程关联的证据快照 */
  reasoningEvidence?: ReasoningEvidenceItem[]
  /** 推理轨迹 ID（实时 done 事件或历史恢复得到） */
  traceId?: string
  /** 助手消息 ID：历史回放时按它查询推理轨迹 */
  messageId?: string
  /** 助手回答对应的用户提问消息 ID（反馈绑定明确的问题，不靠“最后一条用户消息”） */
  parentUserId?: string
  /** 推理记录是否已真正持久化（false 时前端提示未保存到历史） */
  reasoningPersisted?: boolean | null
  /** 推理耗时（毫秒）：done 事件下发或历史轨迹恢复得到 */
  reasoningDurationMs?: number
  /** 推理状态：failed / interrupted 用于区分异常与主动取消 */
  reasoningStatus?: ReasoningStatus | 'interrupted'
}

/** F6 双形态（后端 /api/render 返回） */
export interface FormBlock {
  title: string
  text: string
}

export interface DualForm {
  audience: 'pro' | 'lay'
  label: string
  headline: string
  risk_level: string
  blocks: FormBlock[]
  citation: Source[]
  need_doctor: boolean
  /** 仅通俗模式：可给医生查看的摘要 */
  doctor_note?: string
}

export interface DualForms {
  pro: DualForm
  lay: DualForm
}

export interface Conversation {
  id: string
  title: string
  created_at: number
  updated_at: number
  msg_count: number
}

export interface User {
  id: number
  username: string
  created_at: number
  role?: string
}

export interface EventPayload {
  type: string
  content?: string
  sources?: Source[]
  citation?: Citation
  citations?: AnswerCitation[]
  keyword?: string
  path?: string
  mode?: string
  answer?: string
  message?: string
  interaction?: boolean
  no_match?: boolean
  needs_drug_name?: boolean
  /** F7 出口校验事件：reason 为拦截原因，answer 为追加警示后的完整答案 */
  safety_block?: boolean
  reason?: string
  /** done 事件返回的推理关联信息 */
  trace_id?: string
  message_id?: string
  reasoning_persisted?: boolean
  reasoning_duration_ms?: number
  reasoning_status?: ReasoningStatus | 'interrupted'
  /** 推理事件字段（type=reasoning） */
  id?: string
  sequence?: number
  event_type?: string
  stage?: string
  status?: ReasoningStatus
  title?: string
  detail?: string
  tool_name?: string | null
  evidence_ids?: string[]
  evidence?: ReasoningEvidenceItem[]
  payload?: Record<string, any>
  created_at?: string
  [key: string]: unknown
}
