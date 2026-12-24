import { api } from './http'

export interface KnowledgeResult {
  id: string
  title: string
  section: string
  content: string
  score?: number | null
  source?: string
  document_id?: string | null
  source_hash?: string | null
  source_type?: string | null
  source_url?: string | null
  document_version_id?: string | null
  page_number?: number | null
}

export interface KnowledgeDocument {
  id: string
  name: string
  description?: string
  category?: string
  status?: string
  current_version_id?: string | null
  created_at?: number
  updated_at?: number
}

export function searchKnowledge(q: string, limit = 10) {
  const params = new URLSearchParams({ q, limit: String(limit) })
  return api.get<{ query: string; results: KnowledgeResult[] }>(
    `/api/knowledge/search?${params.toString()}`,
  )
}

export function listKnowledgeDocuments(status = 'active') {
  return api.get<{ items: KnowledgeDocument[] }>(
    `/api/knowledge/documents?status=${encodeURIComponent(status)}`,
  )
}

export function getKnowledgeDocument(id: string) {
  return api.get<{ item: KnowledgeDocument }>(
    `/api/knowledge/documents/${encodeURIComponent(id)}`,
  )
}

export function listKnowledgeDocumentVersions(id: string) {
  return api.get<{ items: Array<Record<string, unknown>> }>(
    `/api/knowledge/documents/${encodeURIComponent(id)}/versions`,
  )
}
