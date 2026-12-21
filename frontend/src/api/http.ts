// 统一 HTTP 封装：自动附带 Bearer token，统一错误处理。
// 游客匿名身份由服务端通过 HttpOnly Cookie（anonymous_session）维护，
// 前端不再把匿名标识存 localStorage / 手动放在请求头里。

const TOKEN_KEY = 'medsafe_token'
const USER_KEY = 'medsafe_user'

export function getToken(): string {
  return localStorage.getItem(TOKEN_KEY) || ''
}

export function setToken(token: string): void {
  localStorage.setItem(TOKEN_KEY, token)
}

export function clearToken(): void {
  localStorage.removeItem(TOKEN_KEY)
  localStorage.removeItem(USER_KEY)
}

export function getStoredUser(): { username: string; role?: string } | null {
  const raw = localStorage.getItem(USER_KEY)
  return raw ? JSON.parse(raw) : null
}

export function setStoredUser(user: { username: string; role?: string }): void {
  localStorage.setItem(USER_KEY, JSON.stringify(user))
}

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

async function request<T>(url: string, init: RequestInit = {}): Promise<T> {
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    ...(init.headers as Record<string, string>),
  }
  const token = getToken()
  if (token) headers.Authorization = `Bearer ${token}`

  const resp = await fetch(url, { credentials: 'same-origin', ...init, headers })
  if (!resp.ok) {
    let detail = `请求失败 (${resp.status})`
    try {
      const body = await resp.json()
      if (body?.detail) detail = typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail)
    } catch {
      /* 非 JSON 响应 */
    }
    // 管理员接口返回 401：本地登录态已失效，清理并回登录页（403 保持当前页提示）
    if (resp.status === 401 && url.startsWith('/api/admin')
        && typeof window !== 'undefined' && window.location.pathname.startsWith('/admin')) {
      clearToken()
      const back = encodeURIComponent(window.location.pathname + window.location.search)
      window.location.assign(`/login?redirect=${back}`)
    }
    throw new ApiError(resp.status, detail)
  }
  return (await resp.json()) as T
}

export const api = {
  get: <T>(url: string, init?: RequestInit) => request<T>(url, init),
  post: <T>(url: string, body?: unknown, init?: RequestInit) =>
    request<T>(url, {
      ...init,
      method: 'POST',
      body: body === undefined ? undefined : JSON.stringify(body),
    }),
  put: <T>(url: string, body?: unknown, init?: RequestInit) =>
    request<T>(url, {
      ...init,
      method: 'PUT',
      body: body === undefined ? undefined : JSON.stringify(body),
    }),
  del: <T>(url: string, init?: RequestInit) =>
    request<T>(url, { ...init, method: 'DELETE' }),
}