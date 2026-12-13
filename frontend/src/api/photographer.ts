import { api } from './http'
import type {
  Album,
  Asset,
  AssetPage,
  EventItem,
  Folder,
  Grant,
  GrantCreated,
  GuestActivity,
  Me,
  Processing,
} from './types'

export const auth = {
  me: () => api<Me>('/api/auth/me'),
  register: (b: { email: string; password: string; display_name: string; org_name?: string }) =>
    api<Me>('/api/auth/register', { method: 'POST', json: b }),
  login: (b: { email: string; password: string }) => api<Me>('/api/auth/login', { method: 'POST', json: b }),
  logout: () => api('/api/auth/logout', { method: 'POST' }),
}

export const events = {
  list: () => api<EventItem[]>('/api/events'),
  get: (id: string) => api<EventItem>(`/api/events/${id}`),
  create: (b: { name: string; event_date?: string | null }) => api<EventItem>('/api/events', { method: 'POST', json: b }),
  patch: (id: string, b: Partial<Pick<EventItem, 'name' | 'event_date' | 'state' | 'face_search_enabled'>>) =>
    api<EventItem>(`/api/events/${id}`, { method: 'PATCH', json: b }),
  processing: (id: string) => api<Processing>(`/api/events/${id}/processing`),
}

export const albums = {
  list: (eventId: string) => api<Album[]>(`/api/events/${eventId}/albums`),
  create: (eventId: string, title: string) => api<Album>(`/api/events/${eventId}/albums`, { method: 'POST', json: { title } }),
  rename: (id: string, title: string) => api<Album>(`/api/albums/${id}`, { method: 'PATCH', json: { title } }),
  remove: (id: string) => api(`/api/albums/${id}`, { method: 'DELETE' }),
  folders: (albumId: string) => api<Folder[]>(`/api/albums/${albumId}/folders`),
  createFolder: (albumId: string, name: string, parent_id: string | null) =>
    api<Folder>(`/api/albums/${albumId}/folders`, { method: 'POST', json: { name, parent_id } }),
  patchFolder: (id: string, b: { name?: string; parent_id?: string | null }) =>
    api<Folder>(`/api/folders/${id}`, { method: 'PATCH', json: b }),
  removeFolder: (id: string) => api(`/api/folders/${id}`, { method: 'DELETE' }),
}

export type AssetFilter = { album_id?: string; folder_id?: string; status?: string }

export const assets = {
  page: (eventId: string, f: AssetFilter, offset: number, limit = 100) => {
    const q = new URLSearchParams({ limit: String(limit), offset: String(offset) })
    if (f.album_id) q.set('album_id', f.album_id)
    if (f.folder_id) q.set('folder_id', f.folder_id)
    if (f.status) q.set('status', f.status)
    return api<AssetPage>(`/api/events/${eventId}/assets?${q}`)
  },
  patch: (id: string, b: { hidden?: boolean; album_id?: string | null; folder_id?: string | null }) =>
    api<Asset>(`/api/assets/${id}`, { method: 'PATCH', json: b }),
  remove: (id: string) => api(`/api/assets/${id}`, { method: 'DELETE' }),
}

export const grants = {
  list: (eventId: string) => api<Grant[]>(`/api/events/${eventId}/grants`),
  create: (
    eventId: string,
    b: {
      kind: 'invite' | 'password'
      label?: string | null
      album_id?: string | null
      can_download?: boolean
      expires_at?: string | null
      password?: string
    },
  ) => api<GrantCreated>(`/api/events/${eventId}/grants`, { method: 'POST', json: b }),
  revoke: (id: string) => api(`/api/grants/${id}`, { method: 'DELETE' }),
  activity: (eventId: string) => api<GuestActivity>(`/api/events/${eventId}/guest-activity`),
}
