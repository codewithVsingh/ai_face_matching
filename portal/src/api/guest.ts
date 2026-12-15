import { api } from './http'
import type { ConsentNotice, ExportItem, GuestAlbum, GuestAssetPage, GuestCollection, GuestExportScope, GuestProofMark, GuestProofMarkInput, GuestProofMarkResult, GuestProofState, GuestPulse, GuestSession, GuestTree, SearchResult } from './types'

export const guest = {
  notice: () => api<ConsentNotice>('/api/guest/consent-notice'),
  enter: (token: string, password?: string) =>
    api<GuestSession>('/api/guest/enter', { method: 'POST', json: { token, password } }),
  session: () => api<GuestSession>('/api/guest/session'),
  exit: () => api('/api/guest/exit', { method: 'POST' }),
  albums: () => api<GuestAlbum[]>('/api/guest/albums'),
  tree: () => api<GuestTree>('/api/guest/tree'),
  highlights: () => api<GuestAssetPage>('/api/guest/highlights'),
  collections: () => api<GuestCollection[]>('/api/guest/collections'),
  assets: (offset: number, albumId?: string, limit = 60, folderId?: string, collectionId?: string) => {
    const q = new URLSearchParams({ limit: String(limit), offset: String(offset) })
    if (albumId) q.set('album_id', albumId)
    if (folderId) q.set('folder_id', folderId)
    if (collectionId) q.set('collection_id', collectionId)
    return api<GuestAssetPage>(`/api/guest/assets?${q}`)
  },
  favorites: () => api<GuestAssetPage>('/api/guest/favorites'),
  setFavorite: (id: string, on: boolean) =>
    api(`/api/guest/favorites/${id}`, { method: on ? 'PUT' : 'DELETE' }),
  matches: () => api<SearchResult>('/api/guest/matches'),
  /** The request body IS the selfie. Nothing else about it is sent or kept. */
  search: (selfie: Blob, consent: boolean, noticeVersion: string) =>
    api<SearchResult>(
      `/api/guest/search?${new URLSearchParams({ consent: String(consent), notice_version: noticeVersion })}`,
      { method: 'POST', body: selfie, headers: { 'Content-Type': selfie.type || 'image/jpeg' } },
    ),
  withdraw: () => api('/api/guest/consent/withdraw', { method: 'POST' }),
}

export const guestExtras = {
  /** Ask the studio to remove one photo. No name or contact is sent. */
  askRemoval: (assetId: string, reason?: string) =>
    api<{ received: boolean; already: boolean }>(`/api/guest/assets/${assetId}/removal-request`, {
      method: 'POST',
      json: { reason: reason?.trim() || null },
    }),
  /** Starts the double opt-in: the answer is the same whatever the address was. */
  subscribeAlerts: (email: string) => api<{ status: string }>('/api/guest/alerts', { method: 'POST', json: { email } }),
  confirmAlerts: (token: string) => api<{ event_name: string }>('/api/guest/alerts/confirm', { method: 'POST', json: { token } }),
  unsubscribeAlerts: (token: string) => api('/api/guest/alerts/unsubscribe', { method: 'POST', json: { token } }),
  returnToGallery: (token: string, password?: string) =>
    api<GuestSession>('/api/guest/return', { method: 'POST', json: { token, password } }),
  pulse: () => api<GuestPulse>('/api/guest/pulse'),
}

export const guestExports = {
  list: () => api<ExportItem[]>('/api/guest/exports'),
  get: (id: string) => api<ExportItem>(`/api/guest/exports/${id}`),
  create: (scope: GuestExportScope, albumId?: string, assetIds?: string[]) =>
    api<ExportItem>('/api/guest/exports', { method: 'POST', json: { scope, album_id: albumId, asset_ids: assetIds } }),
  remove: (id: string) => api(`/api/guest/exports/${id}`, { method: 'DELETE' }),
}

/** The client's side of a proofing: the selection belongs to the link, and the server finds it from the session. */
export const guestProofing = {
  state: () => api<GuestProofState>('/api/guest/proofing'),
  marks: () => api<GuestProofMark[]>('/api/guest/proofing/marks'),
  mark: (assetId: string, b: GuestProofMarkInput) =>
    api<GuestProofMarkResult>(`/api/guest/proofing/marks/${assetId}`, { method: 'PUT', json: b }),
  submit: (note?: string) => api<GuestProofState>('/api/guest/proofing/submit', { method: 'POST', json: note?.trim() ? { note: note.trim() } : {} }),
}
