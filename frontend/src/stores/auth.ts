import { defineStore } from 'pinia'
import * as authApi from '@/api/auth'
import { setToken, clearToken, setStoredUser, getStoredUser } from '@/api/http'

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
        const stored = getStoredUser()
        this.user = stored ? { username: stored.username, id: 0, role: stored.role } : null
        this.initialized = true
      }
      return this.user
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