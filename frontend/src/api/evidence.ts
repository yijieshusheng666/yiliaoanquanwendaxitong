// 证据详情与原文文档访问（复用统一请求实例，自动携带鉴权与匿名 Cookie）
import { api } from './http'
import type { DocumentContentPayload, EvidenceDetail } from '@/types/evidence'

function versionQuery(expectedHash?: string | null) {
  return expectedHash ? `?expected_hash=${encodeURIComponent(expectedHash)}` : ''
}

export function getEvidence(evidenceId: string, expectedHash?: string | null) {
  return api.get<EvidenceDetail>(
    `/api/evidence/${encodeURIComponent(evidenceId)}${versionQuery(expectedHash)}`,
  )
}

export function getDocumentContent(documentId: string, expectedHash?: string | null) {
  return api.get<DocumentContentPayload>(
    `/api/documents/${encodeURIComponent(documentId)}/content${versionQuery(expectedHash)}`,
  )
}

export function documentFileUrl(documentId: string, expectedHash?: string | null) {
  return `/api/documents/${encodeURIComponent(documentId)}/file${versionQuery(expectedHash)}`
}
