import { api } from './http'

export interface FavoriteItem {
  id: string
  message_id: string
  title: string
  content: string
  created_at: number
}

export function listFavorites() {
  return api.get<{ items: FavoriteItem[] }>('/api/favorites')
}

export function addFavorite(body: {
  message_id: string
  title: string
  content: string
}) {
  return api.post<{ item: FavoriteItem }>('/api/favorites', body)
}

export function removeFavorite(messageId: string) {
  return api.del<{ ok: boolean }>(`/api/favorites/${encodeURIComponent(messageId)}`)
}
