import { api } from './http'
import type { ReasoningTrace } from '@/types'

export function getReasoningTrace(traceId: string) {
  return api.get<ReasoningTrace>(`/api/reasoning/${encodeURIComponent(traceId)}`)
}

export function getReasoningByMessage(messageId: string) {
  return api.get<ReasoningTrace>(
    `/api/reasoning/message/${encodeURIComponent(messageId)}`,
  )
}
