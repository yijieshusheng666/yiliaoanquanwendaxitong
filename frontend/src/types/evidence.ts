// 证据级引用与原文定位类型（与后端 app/evidence/schemas.py 对齐）

export interface EvidenceBoundingBox {
  page: number
  /** PDF point 坐标（原点左上角），前端按阅读器缩放比例换算为像素 */
  x: number
  y: number
  width: number
  height: number
  page_width?: number
  page_height?: number
}

export interface EvidenceLocation {
  page_number: number | null
  /** 原文字符范围（左闭右开）；PDF 为规范化全文偏移 */
  start_offset: number | null
  end_offset: number | null
  line_start: number | null
  line_end: number | null
  bounding_boxes: EvidenceBoundingBox[]
  document_format: string
  available: boolean
  message?: string | null
}

export interface EvidenceDocumentInfo {
  id: string
  name: string
  version?: string | null
  hash?: string | null
  format: string
  total_pages?: number | null
  total_lines?: number | null
  drug?: string | null
}

/** GET /api/evidence/{evidence_id} */
export interface EvidenceDetail {
  evidence_id: string
  chunk_id: string
  document: EvidenceDocumentInfo
  source_type: string
  evidence_level?: string | null
  section_title: string
  content: string
  location: EvidenceLocation
  bounding_boxes: EvidenceBoundingBox[]
  location_available: boolean
  location_message?: string | null
  document_url: string
  content_url: string
}

/** GET /api/documents/{document_id}/content */
export interface DocumentContentPayload {
  document: EvidenceDocumentInfo
  format: string
  content: string
  total_lines: number
  total_pages?: number | null
  pages?: { page_number: number; text: string }[]
  document_url: string
}

export type CitationStatus = 'verified' | 'unverified' | 'invalid'

export interface AnswerCitation {
  citation_id: string
  /** 对应答案中的 [n] 编号 */
  number: number
  evidence_ids: string[]
  claim?: string
  verified: boolean
  status?: CitationStatus
  evidence_level?: 'direct' | 'supplementary' | 'indirect' | 'none'
  reason?: string | null
}

/** 历史消息中持久化的证据引用元数据 */
export interface MessageEvidenceMetadata {
  sources?: import('./index').Source[]
  citation?: import('./index').Citation
  citations?: AnswerCitation[]
}
