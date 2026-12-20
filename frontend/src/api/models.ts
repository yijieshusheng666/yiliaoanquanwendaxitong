import { api } from './http'

/** 自定义模型（多协议）：密钥只返回末四位提示。 */
export interface CustomModel {
  id: string
  model: string
  base_url: string
  protocol: string
  api_version: string
  provider: string
  timeout: number
  key_hint: string
  /** 是否已保存 API Key（明文出于安全不回传，编辑弹窗显示掩码提示） */
  key_set?: boolean
  created_at: number
  active: boolean
}

export interface CustomModelList {
  models: CustomModel[]
  active_id: string | null
  path: string
}

export interface CustomModelTestResult {
  ok: boolean
  models: string[]
  base_url: string
  count: number
}

export interface CustomModelPayload {
  base_url: string
  api_key?: string
  model: string
  protocol?: string
  api_version?: string
  provider?: string
  timeout?: number
  activate?: boolean
}

export function listCustomModels() {
  return api.get<CustomModelList>('/api/admin/models')
}

/** 问答页模型选择框可选项（公开只读，仅含模型名等非敏感信息）。 */
export interface ChatModelOption {
  id: string
  model: string
  protocol: string
  active: boolean
}

export interface ChatModelList {
  models: ChatModelOption[]
  active_id: string | null
}

export function listChatModels() {
  return api.get<ChatModelList>('/api/models')
}

export function testCustomModel(body: {
  base_url: string
  api_key?: string
  model_id?: string
  protocol?: string
  model?: string
  api_version?: string
}) {
  return api.post<CustomModelTestResult>('/api/admin/models/test', body)
}

export function createCustomModel(body: CustomModelPayload) {
  return api.post<{ ok: boolean; model: CustomModel }>('/api/admin/models', body)
}

export function updateCustomModel(id: string, body: CustomModelPayload) {
  return api.put<{ ok: boolean; model: CustomModel }>(`/api/admin/models/${id}`, body)
}

export function deleteCustomModel(id: string) {
  return api.del<{ ok: boolean; active_id: string | null }>(`/api/admin/models/${id}`)
}

export function activateCustomModel(id: string) {
  return api.post<{ ok: boolean; active_id: string }>(`/api/admin/models/${id}/activate`)
}
