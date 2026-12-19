// Shapes returned by the backend (see backend/app/api/*.py). Keep in sync by hand.

export type Role = 'owner' | 'admin' | 'photographer' | 'collaborator' | 'organizer'
export type AccountType = 'photographer' | 'studio' | 'organizer'
export type Membership = {
  org_id: string
  org_name: string
  role: Role
  /** Phase 8 additions (absent from older servers) */
  role_label?: string
  onboarding_status?: 'pending' | 'completed' | 'skipped'
  logo_url?: string | null
  capabilities?: string[]
  /** 22.2: an owner asked for this workspace to be deleted */
  deletion_due_at?: string | null
  /** 22.5: what the workspace's plan includes */
  features?: string[]
}
export type Me = {
  id: string
  email: string
  display_name: string
  memberships: Membership[]
  account_type?: AccountType | null
  can_create_workspace?: boolean
  timezone?: string | null
  /** Phase 22: has the sign-in address been confirmed? (absent on older servers) */
  email_verified?: boolean
  /** Phase 22: set only from the server command line; opens the platform administration console */
  is_platform_admin?: boolean
  /** 22.2: set while the account is waiting to be deleted (it can still be kept) */
  deletion_due_at?: string | null
  totp_enabled?: boolean
}

export type Workspace = {
  id: string
  name: string
  /** 22.7: studio details kept from guests: "website", "social:<name>" */
  guest_hidden?: string[]
  role: Role
  role_label: string
  capabilities: string[]
  onboarding_status: 'pending' | 'completed' | 'skipped'
  business_type: string | null
  description: string | null
  contact_email: string | null
  contact_phone: string | null
  website: string | null
  location: string | null
  social_links: Record<string, string>
  brand_color: string | null
  timezone: string | null
  interests: string[]
  preferred_modules: string[]
  logo_url: string | null
  completeness: number
  missing: string[]
  member_count: number
  created_at: string
}
export type WorkspacePatch = Partial<
  Pick<
    Workspace,
    | 'name'
    | 'business_type'
    | 'description'
    | 'contact_email'
    | 'contact_phone'
    | 'website'
    | 'location'
    | 'social_links'
    | 'brand_color'
    | 'timezone'
    | 'interests'
    | 'preferred_modules'
  >
>
export type Member = {
  user_id: string
  email: string
  display_name: string
  role: Role
  role_label: string
  joined_at: string
  is_you: boolean
  you_can_manage: boolean
  permissions?: string[]
  effective_permissions?: string[]
}
export type Invitation = {
  id: string
  email: string
  role: Role
  role_label: string
  created_at: string
  expires_at: string
  expired: boolean
  invited_by: string | null
  permissions?: string[]
}
/** `email_delivery`: what happened to the e-mail copy of the invitation; the link is always shown as well */
export type InvitationEmail = 'queued' | 'not_configured' | 'limit_reached' | 'invalid_address' | 'duplicate'
export type InvitationCreated = Invitation & { token: string; accept_path: string; delivery: 'link'; email_delivery: InvitationEmail }
export type InvitationPreview = {
  workspace_name: string
  role: Role
  role_label: string
  email_hint: string
  expires_at: string
  account_exists: boolean
}
export type PermissionItem = {
  key: string
  label: string
  description: string
}
export type PermissionGroup = {
  id: string
  label: string
  items: PermissionItem[]
}
export type PermissionMatrix = {
  you: Role
  can_edit_permissions?: boolean
  roles: { role: Role; label: string; summary: string; capabilities: string[] }[]
  assignable_by_you: Role[]
  groups?: PermissionGroup[]
  strict_owner_only?: string[]
}
export type AppNotification = {
  id: string
  org_id: string
  org_name: string
  kind: string
  title: string
  body: string | null
  link: string | null
  created_at: string
  read: boolean
}
export type NotificationPage = { items: AppNotification[]; unread: number }
export type SessionInfo = { id: string; label: string; created_at: string; expires_at: string; current: boolean }
export type Preferences = {
  notifications: Record<string, boolean>
  /** per category: also send me an e-mail copy */
  email: Record<string, boolean>
  /** false = this installation cannot send e-mail yet, so the e-mail choices have no effect */
  email_configured: boolean
  timezone: string | null
  categories: Record<string, string>
}
// ---- e-mail delivery and guest requests (Phase 14) ----
export type EmailStatus = {
  configured: boolean
  problem: string | null
  from_address: string | null
  support_address_set: boolean
  waiting: number
  sent_24h: number
  failed_24h: number
  last_test: { state: 'queued' | 'sending' | 'sent' | 'failed'; failure_code: string | null; created_at: string; finished_at: string | null } | null
}
export type EmailTestResult = { result: 'queued' | 'not_configured' | 'too_soon' | 'invalid_address' | 'duplicate' }
export type RemovalRequestGroup = {
  asset_id: string
  filename: string
  thumb_url: string
  preview_url: string
  photo: 'visible' | 'hidden' | 'trashed'
  state: 'open' | 'hidden' | 'trashed' | 'dismissed'
  requests: number
  reasons: string[]
  first_at: string
  last_at: string
}
export type RemovalRequestPage = { open: number; items: RemovalRequestGroup[] }
export type RemovalAction = 'hide' | 'trash' | 'dismiss'
export type SupportInfo = { configured: boolean; email: string | null; message: string | null }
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

export type EventAccess = {
  view_pin: string | null
  download_pin: string | null
  gallery_expires_at: string | null
  view_only: boolean
}

export type EventItem = {
  id: string
  org_id: string
  name: string
  event_date: string | null
  state: 'active' | 'archived'
  face_search_enabled: boolean
  /** "gallery" = a standalone gallery (no face matching); absent on older servers = event */
  kind?: 'event' | 'gallery'
  /** text stamped over the photos guests see; null = none */
  /** 22.5: filled for a single event */
  closes_at?: string | null
  closed?: boolean
  sponsor_strip?: boolean
  watermark_text: string | null
  /** Phase 22: photos uploaded by collaborators and organizers wait for approval first */
  review_new_uploads?: boolean
  /** Phase 25: gallery access controls (the PINs only for members who may switch downloads) */
  gallery_expires_at?: string | null
  view_only?: boolean
  has_view_pin?: boolean
  has_download_pin?: boolean
  view_pin?: string | null
  download_pin?: string | null
  /** Phase 22: how many photos wait for approval (counted for members who may approve) */
  pending_review?: number
  created_at: string
  asset_count: number
  /** Phase 9 additions (absent from older servers) */
  event_type?: string | null
  end_date?: string | null
  location?: string | null
  description?: string | null
  /** hidden from collaborators by the server */
  client_name?: string | null
  client_email?: string | null
  client_phone?: string | null
  internal_notes?: string | null
  cover_asset_id?: string | null
  cover_url?: string | null
  album_count?: number
  /** active and reachable through at least one live guest link (derived by the server) */
  published?: boolean
  last_activity_at?: string | null
  /** the caller's role for this event and what they may do here (the server enforces it) */
  my_role?: Role | null
  can_manage_face_search?: boolean
  owner_names?: string[]
  access?: string[]
  /** Phase 18: guest access is paused by the host (the note is what guests are told) */
  guest_paused?: boolean
  guest_pause_note?: string | null
}
export type EventDetailsInput = {
  event_type?: string | null
  end_date?: string | null
  location?: string | null
  description?: string | null
  client_name?: string | null
  client_email?: string | null
  client_phone?: string | null
  internal_notes?: string | null
}
export type EventTeamMember = {
  user_id: string
  display_name: string
  email: string | null
  role: Role
  role_label: string
  /** "workspace" = sees every event through their role; "assigned" = only through this assignment */
  access: 'workspace' | 'assigned'
  assigned: boolean
  /** 22.7: a time-limited assignment ends then */
  until?: string | null
  is_you: boolean
}
export type EventTeam = { members: EventTeamMember[]; candidates: EventTeamMember[]; can_manage: boolean }

/** Phase 18: totals over the last 30 days across the events the caller can see (no person, no list) */
export type DashboardGuestActivity = { days: number; visits: number; searches: number; downloads: number; shares: number }
export type DashboardData = {
  guest_activity?: DashboardGuestActivity | null
  galleries_total?: number
  events_total: number
  events_active: number
  events_archived: number
  events_published: number
  events_unpublished: number
  photos_total: number
  photos_ready: number
  photos_processing: number
  photos_failed: number
  photos_quarantined: number
  uploads_in_progress: number
  recent_events: EventItem[]
  upcoming_events: EventItem[]
  failed_assets: {
    id: string
    event_id: string
    event_name: string
    filename: string
    reason: string | null
    created_at: string
  }[]
}

export type AiStatus = {
  configured: boolean
  model: string | null
  workspace_used_today: number
  workspace_limit_today: number
  message: string | null
  event_desc_used_today?: number
  event_desc_limit_today?: number
  event_desc_remaining_today?: number
}
/** "ai" = written by the model; "template" = a ready-made local text (notice says why) */
export type AiDescription = {
  description: string
  source: 'ai' | 'template'
  notice: string | null
  used_today?: number | null
  limit_today?: number | null
  remaining_today?: number | null
}
export type AiAlbums = { albums: string[]; source: 'ai' | 'template'; notice: string | null }

export type Album = {
  id: string
  event_id: string
  title: string
  position: number
  /** photos in the album, the trash not counted */
  asset_count: number
  cover_asset_id?: string | null
  cover_url?: string | null
  cover_is_custom?: boolean
  cover_x?: number
  cover_y?: number
}
export type Folder = {
  id: string
  album_id: string
  parent_id: string | null
  name: string
  depth: number
  /** photos in this folder and the folders inside it */
  asset_count?: number
  cover_asset_id?: string | null
  cover_url?: string | null
  cover_is_custom?: boolean
  cover_x?: number
  cover_y?: number
}
export type DriveTree = { albums: Album[]; folders: Folder[] }

export type AssetStatus = 'uploaded' | 'processing' | 'ready' | 'quarantined' | 'failed'
export type Asset = {
  highlighted?: boolean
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
  camera_make?: string | null
  camera_model?: string | null
  favorite?: boolean
  tags?: string[]
  deleted_at?: string | null
  /** where a photo lives (filled by the list) */
  album_title?: string | null
  folder_name?: string | null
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
  /** Phase 10: is the background worker running? (older servers do not send this) */
  worker?: { alive: boolean; last_seen_at: string | null }
  active_uploads?: number
  oldest_queued_seconds?: number | null
  recent_failures?: { id: string; filename: string; failure_code: string | null; status: string }[]
}

export type DriveSummary = {
  all: number
  ready: number
  processing: number
  failed: number
  quarantined: number
  hidden: number
  favorites: number
  highlights?: number
  recent: number
  unfiled: number
  /** null when this person may not see the trash */
  trash: number | null
  formats: { name: string; count: number }[]
  cameras: { make: string; model: string | null; count: number }[]
  tags: { name: string; count: number }[]
}

export type BulkAction =
  | 'move'
  | 'hide'
  | 'unhide'
  | 'favorite'
  | 'unfavorite'
  | 'tag_add'
  | 'tag_remove'
  | 'collection_add'
  | 'collection_remove'
  | 'trash'
  | 'restore'
  | 'purge'
export type BulkResult = {
  action: BulkAction
  matched: number
  succeeded: number
  failed: { id: string; reason: string }[]
  failed_total: number
}

export type Grant = {
  id: string
  event_id: string
  kind: 'invite' | 'password'
  label: string | null
  album_id: string | null
  /** Phase 15: a link made for one collection (never together with an album) */
  collection_id?: string | null
  /** Phase 26.1: a quick-share link that opens exactly one photo */
  asset_id?: string | null
  can_download: boolean
  /** Phase 27.1: guests who use this link may add photos (held for approval) */
  can_upload?: boolean
  download_quality: DownloadQuality
  require_otp?: boolean
  can_reopen?: boolean
  expires_at: string | null
  revoked_at: string | null
  created_by_name?: string | null
  revoked_by_name?: string | null
  revoke_reason?: string | null
  replaced_by_id?: string | null
  created_at: string
  active_sessions: number
  /** counts only: guest sessions started through this link, selfie searches, latest visit */
  visits: number
  searches: number
  last_visit_at: string | null
  /** Phase 16: set when this link is a proofing client's own link (manage it on the Proofing tab) */
  proofing_title?: string | null
  proof_client?: string | null
}
export type DownloadQuality = 'web' | 'original'
export type GrantCreated = Grant & { token: string; path: string; url: string }
export type StaffActionOtp = {
  channel: 'email'
  contact: string
  challenge_token: string
  expires_in: number
  test_otp?: string | null
}
export type CriticalGrantActionPayload = {
  confirm_text?: string
  otp_code?: string
  challenge_token?: string
  reason?: string | null
  expires_at?: string | null
}
export type GuestActivity = {
  guest_sessions: number
  active_guest_sessions: number
  searches: number
  consents_active: number
  consents_withdrawn: number
}

// ---- guest side ----
export type GuestStudio = {
  name: string
  logo_url: string | null
  website: string | null
  social_links: Record<string, string>
  brand_color: string | null
}
export type GuestSession = {
  /** 22.5: false when the studio's plan shows the gallery without the EventLens name */
  platform_badge?: boolean
  event: {
    id: string
    name: string
    event_date: string | null
    location: string | null
    description: string | null
    cover_url: string | null
  }
  studio: GuestStudio
  /** how this visit was granted; a preview is a photographer looking, not a guest */
  access: {
    kind: 'link' | 'password'
    album_scoped: boolean
    /** a quick-share link: it opens exactly one photo */
    photo_scoped?: boolean
    preview: boolean
    collection_scoped?: boolean
    collection_title?: string | null
    /** a photographer's preview that shows the unpublished design */
    design_draft?: boolean
  }
  albums_count: number
  highlights_count: number
  /** collections this link can open (a private one is never counted for a link that cannot open it) */
  collections_count?: number
  /** the published look of this gallery (Phase 15); absent on older servers = classic */
  design?: GalleryLook
  album_id: string | null
  can_download: boolean
  download_quality: DownloadQuality
  /** Phase 25: downloads are on but wait for the download PIN / the studio switched downloads off */
  download_pin_required?: boolean
  /** Phase 27: the studio asks for name and e-mail before the gallery opens */
  lead_gate?: boolean
  /** Phase 27.1: this link lets guests add photos (held for the host's approval) */
  upload_allowed?: boolean
  view_only?: boolean
  gallery_expires_at?: string | null
  expires_at: string
  /** Phase 16: this link is a client's proofing link (a selection to make, not just a gallery to browse) */
  proofing?: GuestProofingBrief | null
  /** e-mail alerts need an SMTP server on the platform; a photographer's preview cannot sign anybody up */
  alerts_available: boolean
  /** 22.3: the key this browser needs to be told about new photos; absent or null = not offered */
  push_key?: string | null
  removal_available: boolean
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
export type GuestCollection = { id: string; title: string; description: string | null; photo_count: number; cover_url: string | null }
export type GuestPulse = { photos: number; photos_pending: number }
export type GuestAlbum = { id: string; title: string; photo_count: number; cover_url: string | null; cover_x?: number; cover_y?: number }
export type GuestFolder = {
  id: string
  album_id: string
  parent_id: string | null
  name: string
  depth: number
  photo_count: number
  cover_url: string | null
}
export type GuestTree = { albums: GuestAlbum[]; folders: GuestFolder[]; unfiled_count: number }
export type SearchResult = { count: number; matches: GuestAsset[] }
export type ConsentNotice = { version: string; purpose: string; text: string }

// ---- galleries, collections and design (Phase 15) ----
export type ThemeId =
  | 'classic'
  | 'fine_art'
  | 'cinematic'
  | 'modern_corporate'
  | 'wedding_editorial'
  | 'conference'
  | 'linen'
  | 'noir'
  | 'botanical'
  | 'terracotta'
  | 'harbour'
  | 'festival'
export type CoverLayout = 'full' | 'split' | 'centered' | 'minimal' | 'framed' | 'stacked' | 'banner'
export type PhotoSize = 'small' | 'medium' | 'large'
export type PhotoGap = 'tight' | 'normal' | 'wide'
export type PhotoLayoutId = 'grid' | 'masonry' | 'editorial' | 'sessions'
export type ModeId = 'theme' | 'light' | 'dark'
export type HeadingFontId =
  | 'theme'
  | 'playfair'
  | 'cormorant'
  | 'oswald'
  | 'source_serif'
  | 'inter'
  | 'lora'
  | 'libre_baskerville'
  | 'montserrat'
  | 'bodoni_moda'
  | 'josefin_sans'
export type BodyFontId = 'theme' | 'inter' | 'source_serif' | 'lora' | 'work_sans' | 'manrope'
/** What a guest's browser gets: only allow-listed choices, never free HTML or CSS. */
export type GalleryLook = {
  theme: ThemeId
  cover_layout: CoverLayout
  cover_x: number
  cover_y: number
  headline: string | null
  description: string | null
  heading_font: HeadingFontId
  body_font: BodyFontId
  accent: string | null
  mode: ModeId
  photo_layout: PhotoLayoutId
  photo_size: PhotoSize
  photo_gap: PhotoGap
  allow_layout_switch: boolean
  show_date: boolean
  show_location: boolean
  slideshow: boolean
  slideshow_seconds: number
  allow_sharing: boolean
  featured_collection_ids: string[]
}
/** What the editor loads and saves (a draft). */
export type DesignConfig = GalleryLook & { v: 1; cover_asset_id: string | null }
export type DesignStatus = 'never_published' | 'published' | 'draft'
export type DesignState = {
  status: DesignStatus
  working: DesignConfig
  published: DesignConfig | null
  has_draft: boolean
  has_previous: boolean
  version: number
  published_at: string | null
  draft_updated_at: string | null
}
export type Collection = {
  id: string
  event_id: string
  title: string
  description: string | null
  kind: 'manual' | 'tag'
  tag: string | null
  private: boolean
  position: number
  asset_count: number
  visible_count: number
  cover_asset_id: string | null
  cover_url: string | null
  link_count: number
}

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
export type GuestExportScope = 'all' | 'matches' | 'favorites' | 'selected'

// ---- highlights and guest preview (photographer side) ----
export type HighlightItem = {
  asset_id: string
  position: number
  thumb_url: string
  original_filename: string
  visible_to_guests: boolean
  reason: string | null
}
export type HighlightList = { items: HighlightItem[]; max: number }
export type HighlightAdd = { added: number; skipped: { id: string; reason: string }[]; total: number }
export type PreviewStarted = {
  path: string
  expires_at: string
  album_id: string | null
  collection_id?: string | null
  design?: 'published' | 'draft'
  can_download: boolean
  download_quality: DownloadQuality
  protected: boolean
}

// ---- AI delivery (photographer only) ----
export type DeliveryState = 'excluded' | 'waiting' | 'failed' | 'unscanned' | 'no_face' | 'no_usable' | 'partial' | 'scanned'
export type AttentionState = Exclude<DeliveryState, 'waiting' | 'scanned'>
export type DeliverySummary = {
  enabled: boolean
  event_state: string
  readiness: { verdict: 'archived' | 'off' | 'empty' | 'scanning' | 'attention' | 'ready'; text: string; n: number }
  photos: number
  not_processed: number
  states: Record<DeliveryState, number>
  faces: number
  models: string
  /** Phase 22: photos scanned with earlier settings that are being scanned again */
  updating?: number
  thresholds: { match_threshold: number; people_threshold: number; min_face_px: number; min_det_score: number; max_yaw_ratio: number; min_sharpness: number }
  guests: { searches: number; searches_with_results: number; searches_without_results: number; consents_given: number; consents_withdrawn: number; enough_data?: boolean }
}
export type AttentionItem = {
  asset_id: string
  original_filename: string
  thumb_url: string
  state: DeliveryState
  reason: string
  faces_detected: number | null
  faces_indexed: number | null
  failure_code: string | null
  can_rescan: boolean
  can_exclude: boolean
}
export type AttentionPage = { total: number; items: AttentionItem[] }
export type RescanResult = { queued: number; skipped_waiting: number; skipped_excluded: number }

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
export type ActivityCategory = 'photos' | 'events' | 'sharing' | 'guests' | 'downloads' | 'people' | 'team' | 'studio'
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

// ---- Phase 16: client proofing ----
export type ProofChoice = 'selected' | 'maybe' | 'rejected'
export type ProofCounts = { selected: number; maybe: number; rejected: number; favorites: number; noted: number }
/** what the client row says in the database */
export type ProofClientState = 'open' | 'submitted' | 'approved'
/** the one word the studio sees */
export type ProofDisplayState = 'not_opened' | 'in_progress' | 'reopened' | 'submitted' | 'approved'
export type ProofLock = 'submitted' | 'approved' | 'deadline_passed' | null
export type ProofClient = {
  id: string
  proofing_id: string
  name: string
  /** 22.7: this person shares another client's selection (a couple, a family) */
  joint_with?: string | null
  joint_with_name?: string | null
  email: string | null
  phone?: string | null
  reminded_at?: string | null
  state: ProofClientState
  display_state: ProofDisplayState
  round: number
  lock_reason: ProofLock
  grant_id: string | null
  link: 'active' | 'ended' | 'expired' | 'none'
  counts: ProofCounts
  /** more photos needed before they may submit (null = no minimum) */
  needed: number | null
  percent: number | null
  opened_at: string | null
  last_activity_at: string | null
  submitted_at: string | null
  approved_at: string | null
  reopened_at: string | null
  reopen_note: string | null
  client_note: string | null
}
/** 22.7: one submitted selection, as it was then. */
export type ProofRound = {
  round: number
  submitted_at: string
  selected_count: number
  client_note: string | null
  resolution: 'approved' | 'reopened' | null
  resolved_at: string | null
  photos: {
    asset_id: string
    filename: string
    current_filename: string | null
    available: boolean
    renamed_since_submission: boolean
    note: string | null
    thumb_url: string | null
  }[]
}
/** The secret appears here once and nowhere else. */
export type ProofClientCreated = ProofClient & { token: string; path: string; url: string }
export type Proofing = {
  auto_remind?: boolean
  id: string
  event_id: string
  title: string
  instructions: string | null
  album_id: string | null
  album_title: string | null
  collection_id: string | null
  collection_title: string | null
  min_select: number | null
  max_select: number | null
  deadline_at: string | null
  deadline_passed: boolean
  can_download: boolean
  download_quality: DownloadQuality
  link_expires_at: string | null
  created_at: string
  total_photos: number
  clients: ProofClient[]
  completion_percent: number | null
}
export type ProofingInput = {
  title: string
  instructions?: string | null
  album_id?: string | null
  collection_id?: string | null
  min_select?: number | null
  max_select?: number | null
  deadline_at?: string | null
  can_download?: boolean
  download_quality?: DownloadQuality
  link_expires_at?: string | null
  auto_remind?: boolean
}
export type ProofingPatch = Partial<Omit<ProofingInput, 'album_id' | 'collection_id'>>
export type ProofReviewFilter = 'selected' | 'maybe' | 'rejected' | 'favorite' | 'noted' | 'all' | 'selected_all' | 'unavailable'
export type ProofReviewMark = { client_id: string; client_name: string; choice: ProofChoice | null; favorite: boolean; note: string | null }
export type ProofReviewItem = {
  asset_id: string
  filename: string
  thumb_url: string
  available: boolean
  renamed_since_submission: boolean
  album: string | null
  marks: ProofReviewMark[]
}
export type ProofReviewPage = { total: number; items: ProofReviewItem[]; clients: { id: string; name: string }[] }
export type ProofExportFormat = 'csv' | 'filenames' | 'lightroom'
export type ProofExportInclude = 'selected' | 'maybe' | 'rejected' | 'favorites' | 'noted' | 'all'
export type ProofExportCheck = {
  photos: number
  unavailable: number
  duplicates: string[]
  with_spaces: string[]
  with_commas: string[]
  with_line_breaks: string[]
  long_list: boolean
  extension_included: boolean
}

// the client's side
export type GuestProofingBrief = { id: string; title: string; state: ProofClientState }
export type GuestProofProgress = {
  counts: ProofCounts
  needed: number | null
  percent: number | null
  can_submit: boolean
  lock_reason: ProofLock
}
export type GuestProofState = GuestProofProgress & {
  id: string
  title: string
  instructions: string | null
  client_name: string
  state: ProofClientState
  round: number
  min_select: number | null
  max_select: number | null
  deadline_at: string | null
  total_photos: number
  reopen_note: string | null
  submitted_at: string | null
  approved_at: string | null
  can_download: boolean
}
export type GuestProofMark = { asset_id: string; choice: ProofChoice | null; favorite: boolean; note: string | null }
export type GuestProofMarkResult = { mark: GuestProofMark | null; progress: GuestProofProgress }
/** only the fields that are sent change; `choice: null` clears the choice */
export type GuestProofMarkInput = { choice?: ProofChoice | null; favorite?: boolean; note?: string }

// ---- Phase 17: digital invitations and RSVP ------------------------------------------------------
export type InvitationTemplate = 'wedding' | 'celebration' | 'corporate' | 'conference'
export type InvitationCoverLayout = 'full' | 'split' | 'minimal'
export type InvitationScheduleItem = { at: string; title: string; place: string | null }
export type InvitationDetail = { label: string; text: string }
/** What the host writes. Times are local wall-clock at the venue ("2030-02-14T18:30") plus an IANA zone. */
export type InvitationContent = {
  v: 1
  template: InvitationTemplate
  accent: string | null
  heading_font: HeadingFontId
  mode: ModeId
  cover_layout: InvitationCoverLayout
  title: string | null
  tagline: string | null
  hosts: string[]
  message: string | null
  starts_at: string | null
  ends_at: string | null
  timezone: string
  venue_name: string | null
  address: string | null
  maps_url: string | null
  schedule: InvitationScheduleItem[]
  details: InvitationDetail[]
  contact_line: string | null
  cover_asset_id: string | null
  photo_ids: string[]
}
export type InvitationStatus = 'none' | 'draft' | 'published' | 'changes' | 'unpublished'
export type InvitationRules = {
  rsvp_enabled: boolean
  rsvp_deadline_at: string | null
  max_guests_per_reply: number
  capacity_total: number | null
  remind_days_before: number | null
  has_password: boolean
}
export type RsvpTotals = {
  replies: number
  yes: number
  yes_guests: number
  maybe: number
  maybe_guests: number
  no: number
  capacity: number | null
  capacity_left: number | null
}
export type RemindReason = 'email_not_configured' | 'not_live' | 'too_soon' | 'event_over' | 'nobody'
export type RemindState = { ok: boolean; reason: RemindReason | null; recipients: number; next_at: string | null }
export type InvitationState = {
  event_id: string
  exists: boolean
  status: InvitationStatus
  live: boolean
  draft: InvitationContent | null
  published: InvitationContent | null
  version: number
  /** the guest link, shown to the studio only (derived on the server, never logged) */
  link_path: string | null
  rules: InvitationRules
  totals: RsvpTotals
  mail_configured: boolean
  remind: RemindState
  draft_updated_at: string | null
  published_at: string | null
  can_manage: boolean
}
/** only the fields that are sent change; null clears a deadline, capacity or reminder */
export type InvitationSettingsInput = {
  rsvp_enabled?: boolean
  rsvp_deadline_at?: string | null
  max_guests_per_reply?: number
  capacity_total?: number | null
  remind_days_before?: number | null
  password?: string
  clear_password?: boolean
}
export type RsvpAnswer = 'yes' | 'maybe' | 'no'
export type RsvpEmailState = 'none' | 'pending' | 'active'
export type RsvpReply = {
  id: string
  name: string
  attending: RsvpAnswer
  guests: number
  note: string | null
  /** 22.7: names of the plus-ones, and whether the reply came through a personal link */
  companions?: string[]
  from_guest_list?: boolean
  /** only for people who may manage the invitation */
  email: string | null
  email_state: RsvpEmailState
  created_at: string
  updated_at: string
}

/** 22.7: one person on the host's guest list */
export type InvitationGuest = {
  id: string
  name: string
  email: string | null
  phone: string | null
  plus_ones: number
  status: 'not_invited' | 'invited' | 'yes' | 'maybe' | 'no'
  reply_people: number | null
  companions: string[]
  invited_at: string | null
  invited_via: string | null
  last_sent_at: string | null
  link: string | null
}
export type InvitationGuestsPage = {
  total: number
  items: InvitationGuest[]
  counts: Record<string, number>
  channels: { email: boolean; sms: boolean; whatsapp: boolean }
}
export type InvitationSentRow = { id: string; kind: string; channel: string; sent: number; skipped: number; at: string }
export type RsvpRepliesPage = { total: number; items: RsvpReply[]; totals: RsvpTotals }
export type RsvpClosedReason = 'disabled' | 'deadline_passed' | 'event_over' | 'full'
export type PublicRsvpRules = {
  open: boolean
  reason: RsvpClosedReason | null
  deadline_at: string | null
  max_guests: number
  spots_left: number | null
  /** 22.7: full or closed to new yeses, but a "No" is still welcome */
  can_decline?: boolean
}
/** 22.7: set when the link is a personal one from the host's guest list */
export type PublicGuest = { name: string; max_people: number; replied: boolean }
/** what a guest with the link may read: `title` is always set, `content.photo_ids` only lists photos still on the page */
export type PublicInvitationContent = Omit<InvitationContent, 'title'> & { title: string }
export type PublicInvitation = {
  locked: boolean
  title: string | null
  content: PublicInvitationContent | null
  version: number | null
  rsvp: PublicRsvpRules | null
  mail_available: boolean
  guest?: PublicGuest | null
}
export type RsvpInput = { name: string; attending: RsvpAnswer; guests: number; note: string | null; email: string | null; email_consent: boolean; companions?: string[]; guest?: string | null }
export type OwnReply = { name: string; attending: RsvpAnswer; guests: number; note: string | null; email_hint: string | null; email_state: RsvpEmailState; companions?: string[] }
export type RsvpSaved = { edit_token: string; reply: OwnReply; email: 'none' | 'check_your_inbox' | 'not_available' }

// ---- analytics and corporate solutions (Phase 18) ----
/** Aggregates only: nothing here names, lists or follows a person. */
export type AnalyticsGrain = 'hour' | 'day' | 'month'
export type AnalyticsPoint = { t: string; visits: number; searches: number; downloads: number; shares: number }
export type AnalyticsFunnel = { visits: number; consented: number; searched: number; found: number; downloaded: number }
export type AnalyticsSources = { qr: number; link: number; alert_email: number; other: number }
export type AnalyticsRegistrations = {
  face_search_consents: number
  alert_signups: number
  alert_subscribers_now: number
  rsvp_replies: number
  leads: number
}
export type AnalyticsDiscovery = {
  searches: number
  found: number
  found_nothing: number
  consents_withdrawn: number
  nothing_rate: number | null
  enough_data: boolean
}
export type AnalyticsDownloads = {
  single: number
  single_web: number
  single_original: number
  zip_requests: number
  zip_downloads: number
  zip_photos: number
  shares: number
}
export type AnalyticsLink = { id: string; label: string | null; kind: string; state: 'active' | 'revoked' | 'expired'; visits: number; searches: number; downloads: number }
export type AnalyticsProcessing = {
  photos_ready: number
  photos_processing: number
  photos_failed: number
  photos_quarantined: number
  jobs_succeeded: number
  jobs_failed: number
  jobs_waiting: number
  failure_rate: number | null
  avg_seconds: number | null
  failures: Record<string, number>
}
export type AnalyticsStorage = {
  original_bytes: number
  preview_bytes: number
  thumbnail_bytes: number
  workspace_quota_bytes: number | null
  workspace_used_bytes: number
  share_of_quota: number | null
}
export type AnalyticsMail = { sent: number; failed: number; expired: number; waiting: number; by_family: Record<string, Record<string, number>> }
export type AnalyticsPhotographer = { name: string; photos: number; ready: number; failed: number; bytes: number }
export type EventAnalytics = {
  first: string
  last: string
  tz: string
  grain: AnalyticsGrain
  visits: number
  unique_visitors: number
  returning_visits: number
  unclassified_visits: number
  unique_note: string
  sources: AnalyticsSources
  registrations: AnalyticsRegistrations
  discovery: AnalyticsDiscovery
  downloads: AnalyticsDownloads
  funnel: AnalyticsFunnel
  series: AnalyticsPoint[]
  links: AnalyticsLink[]
  processing: AnalyticsProcessing
  storage: AnalyticsStorage
  mail: AnalyticsMail
  photographers: AnalyticsPhotographer[]
  definitions: Record<string, string>
}
/** What the public report link shows: engagement only. */
export type EventReport = Pick<
  EventAnalytics,
  'first' | 'last' | 'tz' | 'grain' | 'visits' | 'unique_visitors' | 'sources' | 'registrations' | 'discovery' | 'downloads' | 'funnel' | 'series' | 'definitions'
> & { event_name: string; event_date: string | null }
export type AnalyticsQuery = { first?: string; last?: string; tz?: string; grain?: AnalyticsGrain }
export type WorkspaceAnalytics = {
  first: string
  last: string
  tz: string
  visits: number
  searches: number
  downloads: number
  shares: number
  events: { id: string; name: string; visits: number; searches: number; downloads: number }[]
}
export type EventOperations = {
  paused: boolean
  paused_at: string | null
  pause_note: string | null
  jobs_waiting: number
  jobs_running: number
  failure_rate_24h: number | null
  active_sessions: number
  visits_15m: number
  searches_15m: number
  mail_waiting: number
  photos_processing: number
  photos_failed: number
  checked_at: string
}
export type ReportLink = { enabled: boolean; path: string | null }

export type Sponsor = {
  id: string
  name: string
  url: string | null
  has_logo: boolean
  logo_url: string | null
  show_in_gallery: boolean
  use_in_overlay: boolean
  sort_order: number
}
export type SponsorInput = { name: string; url?: string | null; show_in_gallery?: boolean; use_in_overlay?: boolean }
export type TextPosition =
  | 'tiled'
  | 'center'
  | 'top_left'
  | 'top_center'
  | 'top_right'
  | 'middle_left'
  | 'middle_right'
  | 'bottom_left'
  | 'bottom_center'
  | 'bottom_right'
  | 'band'
export type LogoPosition = 'top_left' | 'top_center' | 'top_right' | 'middle_left' | 'center' | 'middle_right' | 'bottom_left' | 'bottom_center' | 'bottom_right'
export type LogoSource = 'none' | 'workspace' | 'sponsor'
export type OverlayBody = {
  text_position: TextPosition
  text_opacity: number
  logo_source: LogoSource
  sponsor_id: string | null
  logo_position: LogoPosition
  logo_opacity: number
  logo_scale: number
  /** % of the shorter side kept free at the edge; null = automatic */
  padding: number | null
}
export type Overlay = OverlayBody & { watermark_text: string | null; workspace_logo: boolean; sponsors_with_logo: Sponsor[] }

export type LeadState = 'pending' | 'confirmed' | 'unverified'
export type LeadConfig = {
  enabled: boolean
  headline: string
  purpose: string
  recipient_label: string
  share_with_sponsor_id: string | null
  ask_name: boolean
  ask_company: boolean
  /** Phase 27: ask for name and e-mail before the gallery opens */
  gate: boolean
  notice_version: number
  notice: string
  /** what a guest agrees to in order to open the gallery (gate on) */
  gate_notice: string
  recipient: string
  mail_configured: boolean
  sponsors: { id: string; name: string }[]
  totals: Record<string, number>
  retention_days: number
}
export type LeadConfigInput = Pick<LeadConfig, 'enabled' | 'headline' | 'purpose' | 'recipient_label' | 'share_with_sponsor_id' | 'ask_name' | 'ask_company' | 'gate'>
export type LeadRow = { id: string; name: string | null; email: string; company: string | null; state: LeadState; notice_version: number; source?: 'card' | 'gate'; marketing_ok?: boolean; created_at: string; confirmed_at: string | null }
export type SharedFavList = { id: string; email: string; photos: number; thumb_urls: string[]; notice: string | null; shared_at: string }
export type SharedFavPage = { total: number; waiting_for_guest: number; items: SharedFavList[] }
export type LeadPage = { total: number; items: LeadRow[]; totals: Record<string, number> }

/** The guest's side: sponsors to show and the host's consent card. */
export type GuestSponsor = { id: string; name: string; url: string | null; logo_url: string | null }
export type GuestLeadCard = {
  headline: string
  notice: string
  notice_version: number
  ask_name: boolean
  ask_company: boolean
  recipient: string
  shared_with: string | null
  gate?: boolean
  gate_notice?: string | null
  verification: 'email' | 'none'
  preview: boolean
}
export type GuestCorporate = { sponsors: GuestSponsor[]; lead: GuestLeadCard | null }
export type LeadInput = { email: string; name?: string | null; company?: string | null; consent: boolean; marketing?: boolean; notice_version: number }

/** Phase 27: how guests used each photo (counts only: nobody is named or followed) */
export type PhotoInterestRow = { asset_id: string; original_filename: string; thumb_url: string; hearts: number; downloads: number; hidden: boolean }
export type PhotoInterest = { total_photos: number; total_hearts: number; total_downloads: number; items: PhotoInterestRow[] }

// ---- design templates and watermark presets (Phase 26) ----
/** The reusable part of a gallery look: no cover photo, framing, headline, description or featured sets. */
export type TemplateLook = Omit<GalleryLook, 'cover_x' | 'cover_y' | 'headline' | 'description' | 'featured_collection_ids'>
export type DesignTemplate = { id: string; name: string; config: TemplateLook; created_at: string; updated_at: string }
export type PresetConfig = {
  text: string | null
  text_position: TextPosition
  text_opacity: number
  logo_source: 'none' | 'workspace'
  logo_position: LogoPosition
  logo_opacity: number
  logo_scale: number
  padding: number | null
}
export type WatermarkPreset = { id: string; name: string; config: PresetConfig; is_default: boolean; created_at: string; updated_at: string }
