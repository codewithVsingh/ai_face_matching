import { api } from './http'
import type { ConsentNotice, ExportItem, GuestAlbum, GuestAssetPage, GuestExportScope, GuestSession, GuestTree, SearchResult } from './types'

export const guest = {
  notice: () => api<ConsentNotice>('/api/guest/consent-notice'),
  enter: (token: string, password?: string) =>
    api<GuestSession>('/api/guest/enter', { method: 'POST', json: { token, password } }),
  session: () => api<GuestSession>('/api/guest/session'),
  exit: () => api('/api/guest/exit', { method: 'POST' }),
  albums: () => api<GuestAlbum[]>('/api/guest/albums'),
  tree: () => api<GuestTree>('/api/guest/tree'),
  highlights: () => api<GuestAssetPage>('/api/guest/highlights'),
  assets: (offset: number, albumId?: string, limit = 60, folderId?: string) => {
    const q = new URLSearchParams({ limit: String(limit), offset: String(offset) })
    if (albumId) q.set('album_id', albumId)
    if (folderId) q.set('folder_id', folderId)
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

export const guestExports = {
  list: () => api<ExportItem[]>('/api/guest/exports'),
  get: (id: string) => api<ExportItem>(`/api/guest/exports/${id}`),
  create: (scope: GuestExportScope, albumId?: string, assetIds?: string[]) =>
    api<ExportItem>('/api/guest/exports', { method: 'POST', json: { scope, album_id: albumId, asset_ids: assetIds } }),
  remove: (id: string) => api(`/api/guest/exports/${id}`, { method: 'DELETE' }),
}
