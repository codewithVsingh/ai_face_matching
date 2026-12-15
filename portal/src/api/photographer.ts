import { api } from './http'
import type {
  AccountUsage,
  ActivityCategory,
  ActivityPage,
  Album,
  Asset,
  AssetPage,
  UploadSessionInfo,
  Deletion,
  DownloadQuality,
  EventItem,
  ExportItem,
  Folder,
  Grant,
  GrantCreated,
  GuestActivity,
  Me,
  People,
  Processing,
} from './types'

export const auth = {
  me: () => api<Me>('/api/auth/me'),
  register: (b: { email: string; password: string; display_name: string; org_name?: string }) =>
    api<Me>('/api/auth/register', { method: 'POST', json: b }),
  login: (b: { email: string; password: string }) => api<Me>('/api/auth/login', { method: 'POST', json: b }),
  logout: () => api('/api/auth/logout', { method: 'POST' }),
  updateProfile: (display_name: string) =>
    api<Me>('/api/auth/me', { method: 'PATCH', json: { display_name } }),
  changePassword: (current_password: string, new_password: string) =>
    api('/api/auth/password', { method: 'POST', json: { current_password, new_password } }),
}

export const account = { usage: () => api<AccountUsage>('/api/account/usage') }

export const events = {
  list: () => api<EventItem[]>('/api/events'),
  get: (id: string) => api<EventItem>(`/api/events/${id}`),
  create: (b: { name: string; event_date?: string | null }) =>
    api<EventItem>('/api/events', { method: 'POST', json: b }),
  patch: (
    id: string,
    b: Partial<Pick<EventItem, 'name' | 'event_date' | 'state' | 'face_search_enabled' | 'watermark_text'>>,
  ) => api<EventItem>(`/api/events/${id}`, { method: 'PATCH', json: b }),
  /** Delete for good: needs an archived event and its exact name. */
  remove: (id: string, confirmName: string) =>
    api(`/api/events/${id}/delete`, { method: 'POST', json: { confirm_name: confirmName } }),
  processing: (id: string) => api<Processing>(`/api/events/${id}/processing`),
}

export const albums = {
  list: (eventId: string) => api<Album[]>(`/api/events/${eventId}/albums`),
  create: (eventId: string, title: string) =>
    api<Album>(`/api/events/${eventId}/albums`, { method: 'POST', json: { title } }),
  rename: (id: string, title: string) =>
    api<Album>(`/api/albums/${id}`, { method: 'PATCH', json: { title } }),
  remove: (id: string) => api(`/api/albums/${id}`, { method: 'DELETE' }),
  folders: (albumId: string) => api<Folder[]>(`/api/albums/${albumId}/folders`),
  createFolder: (albumId: string, name: string, parent_id: string | null) =>
    api<Folder>(`/api/albums/${albumId}/folders`, { method: 'POST', json: { name, parent_id } }),
  patchFolder: (id: string, b: { name?: string; parent_id?: string | null }) =>
    api<Folder>(`/api/folders/${id}`, { method: 'PATCH', json: b }),
  removeFolder: (id: string) => api(`/api/folders/${id}`, { method: 'DELETE' }),
}

export type AssetFilter = { album_id?: string; folder_id?: string; status?: string; trash?: boolean }

export const assets = {
  page: (eventId: string, f: AssetFilter, offset: number, limit = 100) => {
    const q = new URLSearchParams({ limit: String(limit), offset: String(offset) })
    if (f.album_id) q.set('album_id', f.album_id)
    if (f.folder_id) q.set('folder_id', f.folder_id)
    if (f.status) q.set('status', f.status)
    if (f.trash) q.set('trash', 'true')
    return api<AssetPage>(`/api/events/${eventId}/assets?${q}`)
  },
  patch: (
    id: string,
    b: { hidden?: boolean; album_id?: string | null; folder_id?: string | null; faces_excluded?: boolean },
  ) => api<Asset>(`/api/assets/${id}`, { method: 'PATCH', json: b }),
  /** PERMANENT deletion (workspace owners only). The portal reaches it only from the Trash screen. */
  remove: (id: string) => api(`/api/assets/${id}`, { method: 'DELETE' }),
  get: (id: string) => api<Asset>(`/api/assets/${id}`),
  trash: (id: string) => api<Asset>(`/api/assets/${id}/trash`, { method: 'POST' }),
  restore: (id: string) => api<Asset>(`/api/assets/${id}/restore`, { method: 'POST' }),
  retry: (id: string) => api<Asset>(`/api/assets/${id}/retry`, { method: 'POST' }),
}

/** Direct uploads still in flight (how the page offers to continue them after a reload). */
export const uploadSessions = {
  active: (eventId: string) => api<UploadSessionInfo[]>(`/api/events/${eventId}/uploads?active=true`),
  cancel: (id: string) => api(`/api/uploads/${id}/cancel`, { method: 'POST' }),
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
      download_quality?: DownloadQuality
      expires_at?: string | null
      password?: string
    },
  ) => api<GrantCreated>(`/api/events/${eventId}/grants`, { method: 'POST', json: b }),
  revoke: (id: string) => api(`/api/grants/${id}`, { method: 'DELETE' }),
  activity: (eventId: string) => api<GuestActivity>(`/api/events/${eventId}/guest-activity`),
}

export const eventExports = {
  list: (eventId: string) => api<ExportItem[]>(`/api/events/${eventId}/exports`),
  create: (eventId: string, b: { quality: DownloadQuality; album_id?: string | null }) =>
    api<ExportItem>(`/api/events/${eventId}/exports`, { method: 'POST', json: b }),
  remove: (eventId: string, id: string) => api(`/api/events/${eventId}/exports/${id}`, { method: 'DELETE' }),
}

export const peopleApi = {
  list: (eventId: string, minFaces: number, offset: number, limit = 24) =>
    api<People>(
      `/api/events/${eventId}/people?${new URLSearchParams({ min_faces: String(minFaces), offset: String(offset), limit: String(limit) })}`,
    ),
  cropUrl: (eventId: string, faceId: number, size = 112) =>
    `/api/events/${eventId}/faces/${faceId}/crop?size=${size}`,
  remove: (eventId: string, faceIds: number[]) =>
    api<{ faces_removed: number; photos_affected: number }>(`/api/events/${eventId}/people/remove`, {
      method: 'POST',
      json: { face_ids: faceIds },
    }),
  hide: (eventId: string, faceIds: number[]) =>
    api<{ photos_hidden: number }>(`/api/events/${eventId}/people/hide`, {
      method: 'POST',
      json: { face_ids: faceIds },
    }),
}

export const activityApi = {
  list: (f: { event_id?: string; category?: ActivityCategory; before?: number }) => {
    const q = new URLSearchParams({ limit: '40' })
    if (f.event_id) q.set('event_id', f.event_id)
    if (f.category) q.set('category', f.category)
    if (f.before) q.set('before', String(f.before))
    return api<ActivityPage>(`/api/activity?${q}`)
  },
  deletions: () => api<Deletion[]>('/api/deletions'),
}
