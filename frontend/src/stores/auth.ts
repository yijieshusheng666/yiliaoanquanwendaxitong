import { defineStore } from 'pinia'
import * as authApi from '@/api/auth'
import { ApiError, setToken, clearToken, setStoredUser, getStoredUser, getToken } from '@/api/http'

interface AuthState {
  user: { id: number; username: string; role?: string } | null
  initialized: boolean
}

export const useAuthStore = defineStore('auth', {
  state: (): AuthState => ({
    user: null,
    initialized: false,
  }),
  getters: {
    // 普通用户无需登录，因此「未登录」不代表不能使用——只是没有后台权限。
    isLoggedIn: (s) => s.user !== null,
    isAdmin: (s) => s.user?.role === 'admin',
    username: (s) => s.user?.username || '',
  },
  actions: {
    restore() {
      if (!this.initialized) {
        const token = getToken()
        const stored = getStoredUser()
        if (!token) {
          // 旧版本/清理不完整时可能残留 medsafe_user 但没有 token；
          // 这种情况不能把用户当成已登录管理员。
          clearToken()
          this.user = null
        } else {
          this.user = stored ? { username: stored.username, id: 0, role: stored.role } : null
        }
        this.initialized = true
      }
      return this.user
    },
    /** 进入后台或恢复登录态时向后端校验 token，失效则清理残留本地状态。 */
    async validate(): Promise<boolean> {
      this.restore()
      if (!getToken()) {
        this.clearLocal()
        return false
      }
      try {
        const res = await authApi.me()
        setStoredUser({ username: res.user.username, role: res.user.role })
        this.user = { id: res.user.id, username: res.user.username, role: res.user.role }
        return res.user.role === 'admin'
      } catch (e) {
        if (e instanceof ApiError && (e.status === 401 || e.status === 403)) {
          this.clearLocal()
        }
        return false
      }
    },
    async login(username: string, password: string) {
      const res = await authApi.login(username, password)
      setToken(res.token)
      setStoredUser(res.user)
      this.user = { id: res.user.id, username: res.user.username, role: res.user.role }
    },
    // 修改口令后服务端会吊销全部令牌，前端只需清掉本地状态
    clearLocal() {
      clearToken()
      this.user = null
      this.initialized = true
    },
    async logout() {
      try {
        await authApi.logout()
      } finally {
        this.clearLocal()
      }
    },
  },
})