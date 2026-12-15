// Shapes returned by the backend (see backend/app/api/*.py). Keep in sync by hand.

export type Membership = { org_id: string; org_name: string; role: 'owner' | 'photographer' }
export type Me = { id: string; email: string; display_name: string; memberships: Membership[] }
export type WorkspaceUsage = Membership & {
  original_bytes: number
  preview_bytes: number
  thumbnail_bytes: number
  export_bytes: number
  total_bytes: number
  photo_count: number
  event_count: number
  pending_deletions: number
  /** Phase 6 additions (absent from older servers) */
  quota_bytes?: number | null
  available_bytes?: number | null
  reserved_bytes?: number
  pending_uploads?: number
  trashed_photo_count?: number
}
export type AccountUsage = { total_bytes: number; organizations: WorkspaceUsage[] }

export type EventItem = {
  id: string
  org_id: string
  name: string
  event_date: string | null
  state: 'active' | 'archived'
  face_search_enabled: boolean
  /** text stamped over the photos guests see; null = none */
  watermark_text: string | null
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
  /** the photographer opted this photo out of face matching */
  faces_excluded: boolean
  created_at: string
  thumb_url: string
  preview_url: string
  duplicate: boolean
  /** machine-readable reason when processing failed (storage_unavailable, image_too_large, ...) */
  failure_code?: string | null
  /** true when the photo is in the trash */
  deleted?: boolean
  image_format?: string | null
}
/** An upload that has not finished yet (direct-to-storage session). Holds no file data or URLs. */
export type UploadSessionInfo = {
  id: string
  event_id: string
  state: string
  filename: string
  size: number
  expires_at: string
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
  download_quality: DownloadQuality
  expires_at: string | null
  revoked_at: string | null
  created_at: string
  active_sessions: number
}
export type DownloadQuality = 'web' | 'original'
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
  download_quality: DownloadQuality
  expires_at: string
  face_search: {
    available: boolean
    consent_given: boolean
    searches_remaining: number
    photos_pending: number
  }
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

// ---- downloads (ZIP) ----
export type ExportState = 'queued' | 'running' | 'ready' | 'failed' | 'expired'
export type ExportItem = {
  id: string
  scope: string
  quality: DownloadQuality
  state: ExportState
  photo_count: number
  file_count: number
  byte_size: number | null
  created_at: string
  expires_at: string
  error: string | null
  download_url: string | null
}
export type GuestExportScope = 'all' | 'matches' | 'favorites'

// ---- people (photographer only) ----
export type FaceRef = { id: number; asset_id: string }
export type Person = { face_count: number; photo_count: number; faces: FaceRef[]; truncated: boolean }
export type People = {
  threshold: number
  faces: number
  people: number
  seen_once: number
  offset: number
  limit: number
  items: Person[]
}

// ---- activity log (owner only) ----
export type ActivityCategory = 'photos' | 'events' | 'sharing' | 'guests' | 'downloads' | 'people'
export type ActivityItem = {
  id: number
  created_at: string
  action: string
  actor: string | null
  event_id: string | null
  event_name: string | null
  object_type: string | null
  decision: 'allow' | 'deny' | string
  details: Record<string, unknown>
}
export type ActivityPage = { items: ActivityItem[]; next_before: number | null }
export type Deletion = {
  id: string
  kind: 'asset' | 'event'
  event_id: string
  event_name: string | null
  deleted_by: string | null
  asset_count: number
  created_at: string
  completed_at: string | null
  files_remaining: number
  attempts: number
}
