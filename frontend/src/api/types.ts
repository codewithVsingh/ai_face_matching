// Shapes returned by the backend (see backend/app/api/*.py). Keep in sync by hand.

export type Membership = { org_id: string; org_name: string; role: 'owner' | 'photographer' }
export type Me = { id: string; email: string; display_name: string; memberships: Membership[] }

export type EventItem = {
  id: string
  org_id: string
  name: string
  event_date: string | null
  state: 'active' | 'archived'
  face_search_enabled: boolean
  created_at: string
  asset_count: number
}

export type Album = { id: string; event_id: string; title: string; position: number; asset_count: number }
export type Folder = { id: string; album_id: string; parent_id: string | null; name: string; depth: number }

export type AssetStatus = 'uploaded' | 'processing' | 'ready' | 'quarantined' | 'failed'
export type Asset = {
  id: string
  event_id: string
  album_id: string | null
  folder_id: string | null
  original_filename: string
  content_type: string
  byte_size: number
  status: AssetStatus
  failure_reason: string | null
  width: number | null
  height: number | null
  captured_at: string | null
  faces_detected: number | null
  faces_indexed: number | null
  hidden: boolean
  created_at: string
  thumb_url: string
  preview_url: string
  duplicate: boolean
}
export type AssetPage = { total: number; items: Asset[] }

export type Processing = {
  assets: Partial<Record<AssetStatus, number>>
  jobs: Record<string, number>
  faces_indexed: number
  face_search_enabled: boolean
}

export type Grant = {
  id: string
  event_id: string
  kind: 'invite' | 'password'
  label: string | null
  album_id: string | null
  can_download: boolean
  expires_at: string | null
  revoked_at: string | null
  created_at: string
  active_sessions: number
}
export type GrantCreated = Grant & { token: string; path: string; url: string }
export type GuestActivity = {
  guest_sessions: number
  active_guest_sessions: number
  searches: number
  consents_active: number
  consents_withdrawn: number
}

// ---- guest side ----
export type GuestSession = {
  event: { id: string; name: string; event_date: string | null }
  album_id: string | null
  can_download: boolean
  expires_at: string
  face_search: { available: boolean; consent_given: boolean; searches_remaining: number }
}
export type GuestAsset = {
  id: string
  album_id: string | null
  width: number | null
  height: number | null
  captured_at: string | null
  thumb_url: string
  preview_url: string
  download_url: string | null
  favorite: boolean
}
export type GuestAssetPage = { total: number; items: GuestAsset[] }
export type GuestAlbum = { id: string; title: string; photo_count: number }
export type SearchResult = { count: number; matches: GuestAsset[] }
export type ConsentNotice = { version: string; purpose: string; text: string }
