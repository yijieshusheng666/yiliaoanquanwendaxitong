import { api } from './http'

export interface AuthResponse {
  user: { id: number; username: string; created_at: number; role?: string }
  token: string
}

// 注意：系统不开放注册，这里没有 register。
// 普通用户免登录打开即用，只有管理员需要通过登录进入后台。

export function login(username: string, password: string) {
  return api.post<AuthResponse>('/api/auth/login', { username, password })
}

export function logout() {
  return api.post<{ ok: boolean }>('/api/auth/logout')
}

export function me() {
  return api.get<{ user: { id: number; username: string; role?: string } }>('/api/auth/me')
}

export function changePassword(oldPassword: string, newPassword: string) {
  return api.post<{ ok: boolean; detail: string }>('/api/auth/change-password', {
    old_password: oldPassword,
    new_password: newPassword,
  })
}

export function listAccounts() {
  return api.get<{ accounts: Array<{
    id: number; username: string; created_at: number; is_active: boolean; role: string
  }> }>('/api/auth/accounts')
}