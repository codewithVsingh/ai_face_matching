import { api } from './http'

export type FavListPhoto = { id: string; thumb_url: string; preview_url: string; width: number | null; height: number | null }
export type FavList = {
  event_name: string
  studio_name: string
  expires_at: string
  items: FavListPhoto[]
  /** none: not shared; asked: waits for this person's yes; confirmed: the studio can see it */
  share: 'none' | 'asked' | 'confirmed'
  notice: string | null
}

/** Phase 27.2: the page a guest opens from the e-mail (the link is the secret; no account) */
export const favListApi = {
  view: (token: string) => api<FavList>(`/api/favlist/${encodeURIComponent(token)}`),
  share: (token: string) => api(`/api/favlist/${encodeURIComponent(token)}/share`, { method: 'POST' }),
  withdraw: (token: string) => api(`/api/favlist/${encodeURIComponent(token)}/withdraw`, { method: 'POST' }),
}
