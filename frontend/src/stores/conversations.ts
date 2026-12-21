import { defineStore } from 'pinia'
import {
  createConversation,
  deleteConversation,
  listConversations,
} from '@/api/conversation'
import type { Conversation } from '@/types'

interface ConversationState {
  conversations: Conversation[]
  activeId: string
  query: string
  loaded: boolean
  loading: boolean
}

export const useConversationStore = defineStore('conversations', {
  state: (): ConversationState => ({
    conversations: [],
    activeId: '',
    query: '',
    loaded: false,
    loading: false,
  }),
  getters: {
    groups(state) {
      const startOfToday = new Date().setHours(0, 0, 0, 0)
      const keyword = state.query.trim().toLowerCase()
      const today: Conversation[] = []
      const earlier: Conversation[] = []
      for (const item of state.conversations) {
        if (keyword && !String(item.title || '').toLowerCase().includes(keyword)) continue
        if ((item.updated_at || 0) * 1000 >= startOfToday) today.push(item)
        else earlier.push(item)
      }
      return [
        { label: '今天', items: today },
        { label: '更早', items: earlier },
      ].filter((group) => group.items.length > 0)
    },
  },
  actions: {
    async fetch(force = false) {
      if (this.loading) return
      if (this.loaded && !force) return
      this.loading = true
      try {
        const res = await listConversations()
        this.conversations = res.conversations
        this.loaded = true
      } catch {
        if (force || !this.loaded) this.conversations = []
      } finally {
        this.loading = false
      }
    },
    async refresh() {
      await this.fetch(true)
    },
    setActive(id: string) {
      this.activeId = id
    },
    async newSession() {
      const blank = this.conversations.find((item) => item.msg_count === 0)
      if (blank) {
        this.activeId = blank.id
        return blank.id
      }
      const res = await createConversation()
      this.activeId = res.session_id
      await this.fetch(true)
      return res.session_id
    },
    async remove(id: string) {
      await deleteConversation(id)
      if (this.activeId === id) this.activeId = ''
      await this.fetch(true)
    },
  },
})
