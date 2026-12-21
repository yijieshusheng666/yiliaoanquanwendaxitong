// 证据详情与原文文档访问（复用统一请求实例，自动携带鉴权与匿名 Cookie）
import { api } from './http'
import type { DocumentContentPayload, EvidenceDetail } from '@/types/evidence'

export function getEvidence(evidenceId: string, expectedHash?: string | null) {
  const q = expectedHash ? `?expected_hash=${encodeURIComponent(expectedHash)}` : ''
  return api.get<EvidenceDetail>(
    `/api/evidence/${encodeURIComponent(evidenceId)}${q}`,
  )
}

export function getDocumentContent(documentId: string) {
  return api.get<DocumentContentPayload>(
    `/api/documents/${encodeURIComponent(documentId)}/content`,
  )
}

export function documentFileUrl(documentId: string) {
  return `/api/documents/${encodeURIComponent(documentId)}/file`
}
