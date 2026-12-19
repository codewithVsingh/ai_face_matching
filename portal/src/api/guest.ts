import { api } from './http'
import type { ConsentNotice, ExportItem, GuestCorporate, LeadInput, GuestAlbum, GuestAssetPage, GuestCollection, GuestExportScope, GuestProofMark, GuestProofMarkInput, GuestProofMarkResult, GuestProofState, GuestPulse, GuestSession, GuestTree, SearchResult } from './types'

export type GuestOtpChallenge = {
  contact: string
  challenge_token: string
  expires_in_seconds: number
  channel?: 'email' | 'sms' | 'whatsapp' | 'screen'
  test_otp: string | null
}

export const guest = {
  notice: () => api<ConsentNotice>('/api/guest/consent-notice'),
  requestOtp: (token: string, contact: string) =>
    api<GuestOtpChallenge>('/api/guest/otp/request', { method: 'POST', json: { token, contact } }),
  /** `src: 'qr'` only when the address came from a QR code made in QR Studio (see the `?s=qr` mark) */
  enter: (
    token: string,
    password?: string,
    src?: 'qr',
    otp?: { contact: string; otp_code: string; challenge_token: string },
    pin?: string,
  ) =>
    api<GuestSession>('/api/guest/enter', {
      method: 'POST',
      json: { token, password, ...(src ? { src } : {}), ...(otp ?? {}), ...(pin ? { pin } : {}) },
    }),
  /** Phase 25: type the download PIN once; this guest session may then download */
  unlockDownloads: (pin: string) =>
    api<GuestSession>('/api/guest/download-pin', { method: 'POST', json: { pin } }),
  session: () => api<GuestSession>('/api/guest/session'),
  /** Phase 27.1: add one photo; it waits for the host's approval */
  addPhoto: (file: File) => {
    const form = new FormData()
    form.append('file', file)
    return api<{ accepted: boolean }>('/api/guest/uploads', { method: 'POST', body: form })
  },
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
  /** Phase 27.2: e-mail this guest's hearts to them; `share` also offers the picks to the studio (they confirm in the mail) */
  emailFavourites: (email: string, share: boolean) =>
    api<{ status: string }>('/api/guest/favorites/email', { method: 'POST', json: { email, share_with_studio: share } }),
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
  returnToGallery: (token: string, password?: string, pin?: string) =>
    api<GuestSession>('/api/guest/return', { method: 'POST', json: { token, password, ...(pin ? { pin } : {}) } }),
  pulse: () => api<GuestPulse>('/api/guest/pulse'),
}

export const guestExports = {
  list: () => api<ExportItem[]>('/api/guest/exports'),
  get: (id: string) => api<ExportItem>(`/api/guest/exports/${id}`),
  create: (scope: GuestExportScope, albumId?: string, assetIds?: string[], collectionId?: string) =>
    api<ExportItem>('/api/guest/exports', { method: 'POST', json: { scope, album_id: albumId, asset_ids: assetIds, collection_id: collectionId } }),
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

/** Phase 18: sponsors shown on the gallery, the host's consent card, and the one-number share beacon. */
export const guestCorporate = {
  get: () => api<GuestCorporate>('/api/guest/corporate'),
  /** counts one successful share through the phone's share sheet; carries no photo, name or address */
  shared: () => api('/api/guest/share', { method: 'POST' }),
  sendLead: (b: LeadInput) => api<{ received: boolean; verification: 'email' | 'none' }>('/api/guest/lead', { method: 'POST', json: b }),
}
/** the links in the lead e-mails: a button on a page, never an automatic GET */
export const leadMailApi = {
  confirm: (token: string) => api<{ event_name: string; recipient: string }>('/api/lead/mail/confirm', { method: 'POST', json: { token } }),
  withdraw: (token: string) => api('/api/lead/mail/withdraw', { method: 'POST', json: { token } }),
}
