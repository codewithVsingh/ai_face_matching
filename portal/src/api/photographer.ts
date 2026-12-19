import { api, ApiError } from './http'
import type {
  AnalyticsQuery,
  EventAnalytics,
  EventOperations,
  EventReport,
  LeadConfig,
  LeadConfigInput,
  PhotoInterest,
  LeadPage,
  SharedFavPage,
  LeadState,
  Overlay,
  OverlayBody,
  ReportLink,
  Sponsor,
  SponsorInput,
  WorkspaceAnalytics,
  AttentionPage,
  AttentionState,
  DeliverySummary,
  RescanResult,
  AccountType,
  AccountUsage,
  ActivityCategory,
  ActivityPage,
  Album,
  Asset,
  AssetPage,
  Collection,
  DesignConfig,
  DesignTemplate,
  PresetConfig,
  WatermarkPreset,
  DesignState,
  UploadSessionInfo,
  Deletion,
  DownloadQuality,
  InvitationContent,
  InvitationGuest,
  InvitationGuestsPage,
  InvitationSentRow,
  InvitationSettingsInput,
  InvitationState,
  RsvpAnswer,
  RsvpRepliesPage,
  AiAlbums,
  AiDescription,
  AiStatus,
  DashboardData,
  EventDetailsInput,
  EventAccess,
  EventItem,
  EventTeam,
  ExportItem,
  Folder,
  CriticalGrantActionPayload,
  Grant,
  GrantCreated,
  HighlightAdd,
  HighlightList,
  PreviewStarted,
  GuestActivity,
  StaffActionOtp,
  Invitation,
  InvitationCreated,
  InvitationPreview,
  Me,
  Member,
  NotificationPage,
  PermissionMatrix,
  Preferences,
  Role,
  SessionInfo,
  SupportInfo,
  Workspace,
  WorkspacePatch,
  People,
  Processing,
  DriveSummary,
  DriveTree,
  BulkAction,
  BulkResult,
  EmailStatus,
  EmailTestResult,
  RemovalAction,
  RemovalRequestPage,
  ProofClient,
  ProofClientCreated,
  ProofRound,
  ProofExportCheck,
  ProofExportFormat,
  ProofExportInclude,
  ProofReviewFilter,
  ProofReviewPage,
  Proofing,
  ProofingInput,
  ProofingPatch,
} from './types'

export const auth = {
  me: () => api<Me>('/api/auth/me'),
  register: (b: {
    email: string
    password: string
    display_name: string
    org_name?: string
    account_type?: AccountType
    invite_token?: string
  }) =>
    api<Me>('/api/auth/register', { method: 'POST', json: b }),
  login: (b: { email: string; password: string; code?: string }) => api<Me>('/api/auth/login', { method: 'POST', json: b }),
  logout: () => api('/api/auth/logout', { method: 'POST' }),
  updateProfile: (display_name: string) =>
    api<Me>('/api/auth/me', { method: 'PATCH', json: { display_name } }),
  changePassword: (current_password: string, new_password: string) =>
    api('/api/auth/password', { method: 'POST', json: { current_password, new_password } }),
}

export type UsageFilter = {
  file_type?: string
  event_id?: string
  album_id?: string
  from_date?: string
  to_date?: string
}

export const account = {
  usage: (f: UsageFilter = {}) => {
    const q = new URLSearchParams()
    if (f.file_type) q.set('file_type', f.file_type)
    if (f.event_id) q.set('event_id', f.event_id)
    if (f.album_id) q.set('album_id', f.album_id)
    if (f.from_date) q.set('from_date', f.from_date)
    if (f.to_date) q.set('to_date', f.to_date)
    const qs = q.toString()
    return api<AccountUsage>(qs ? `/api/account/usage?${qs}` : '/api/account/usage')
  },
}

export const events = {
  /** every event and every standalone gallery of the workspace */
  list: () => api<EventItem[]>('/api/events'),
  /** only events, or only standalone galleries */
  listKind: (kind: 'event' | 'gallery') => api<EventItem[]>(`/api/events?kind=${kind}`),
  get: (id: string) => api<EventItem>(`/api/events/${id}`),
  create: (b: { name: string; kind?: 'event' | 'gallery'; event_date?: string | null; assign_user_ids?: string[] } & EventDetailsInput) =>
    api<EventItem>('/api/events', { method: 'POST', json: b }),
  patch: (
    id: string,
    b: Partial<Pick<EventItem, 'name' | 'event_date' | 'state' | 'face_search_enabled' | 'watermark_text' | 'review_new_uploads'>> &
      EventDetailsInput & { cover_asset_id?: string | null },
  ) => api<EventItem>(`/api/events/${id}`, { method: 'PATCH', json: b }),
  /** Delete for good: needs an archived event and its exact name. */
  remove: (id: string, confirmName: string) =>
    api(`/api/events/${id}/delete`, { method: 'POST', json: { confirm_name: confirmName } }),
  processing: (id: string) => api<Processing>(`/api/events/${id}/processing`),
}

export const dashboardApi = { get: () => api<DashboardData>('/api/dashboard') }

export const eventTeam = {
  get: (eventId: string) => api<EventTeam>(`/api/events/${eventId}/team`),
  assign: (eventId: string, userId: string, expiresAt?: string | null) =>
    api(`/api/events/${eventId}/team`, { method: 'POST', json: { user_id: userId, ...(expiresAt ? { expires_at: expiresAt } : {}) } }),
  assignMany: (b: { user_ids: string[]; event_ids: string[]; expires_at?: string | null }) =>
    api<{ created: number; already_assigned: number }>('/api/event-assignments', { method: 'POST', json: { ...b, expires_at: b.expires_at || undefined } }),
  unassign: (eventId: string, userId: string) => api(`/api/events/${eventId}/team/${userId}`, { method: 'DELETE' }),
}

/** Optional writing helpers. They only ever return text to review: nothing is saved or created by them. */
export const aiApi = {
  status: (eventId?: string) =>
    api<AiStatus>(eventId ? `/api/ai/status?event_id=${encodeURIComponent(eventId)}` : '/api/ai/status'),
  description: (b: {
    event_type: string
    place?: string
    style?: string
    keywords?: string
    tone?: string
    event_id?: string
    draft_text?: string
    mode?: 'generate' | 'refine'
  }) => api<AiDescription>('/api/ai/event-description', { method: 'POST', json: b }),
  albums: (b: { event_type: string; style?: string }) =>
    api<AiAlbums>('/api/ai/album-suggestions', { method: 'POST', json: b }),
}

export const albums = {
  list: (eventId: string) => api<Album[]>(`/api/events/${eventId}/albums`),
  create: (eventId: string, title: string) =>
    api<Album>(`/api/events/${eventId}/albums`, { method: 'POST', json: { title } }),
  rename: (id: string, title: string) =>
    api<Album>(`/api/albums/${id}`, { method: 'PATCH', json: { title } }),
  setCover: (id: string, coverAssetId: string | null, pos?: { cover_x: number; cover_y: number }) =>
    api<Album>(`/api/albums/${id}`, {
      method: 'PATCH',
      json: pos ? { cover_asset_id: coverAssetId, ...pos } : { cover_asset_id: coverAssetId },
    }),
  order: (eventId: string, ids: string[]) =>
    api<Album[]>(`/api/events/${eventId}/albums/order`, { method: 'POST', json: { ids } }),
  tree: (eventId: string) => api<DriveTree>(`/api/events/${eventId}/drive/tree`),
  remove: (id: string) => api(`/api/albums/${id}`, { method: 'DELETE' }),
  folders: (albumId: string) => api<Folder[]>(`/api/albums/${albumId}/folders`),
  createFolder: (albumId: string, name: string, parent_id: string | null) =>
    api<Folder>(`/api/albums/${albumId}/folders`, { method: 'POST', json: { name, parent_id } }),
  patchFolder: (id: string, b: { name?: string; parent_id?: string | null; cover_asset_id?: string | null }) =>
    api<Folder>(`/api/folders/${id}`, { method: 'PATCH', json: b }),
  removeFolder: (id: string) => api(`/api/folders/${id}`, { method: 'DELETE' }),
}

/** Everything the Photo Drive can narrow a listing by. The same object is sent as `scope` to a bulk action. */
export type AssetFilter = {
  album_id?: string
  collection_id?: string
  folder_id?: string
  include_subfolders?: boolean
  unfiled?: boolean
  status?: string
  q?: string
  favorite?: boolean
  highlight?: boolean
  hidden?: boolean
  tag?: string
  uploaded_from?: string
  uploaded_to?: string
  captured_from?: string
  captured_to?: string
  camera_make?: string
  camera_model?: string
  image_format?: string
  recent_days?: number
  trash?: boolean
}
export type AssetSort = { sort?: 'default' | 'name' | 'captured' | 'size' | 'uploaded'; dir?: 'asc' | 'desc' }

export function filterParams(f: AssetFilter): URLSearchParams {
  const q = new URLSearchParams()
  for (const [k, v] of Object.entries(f)) {
    if (v === undefined || v === null || v === '' || v === false) continue
    q.set(k, String(v))
  }
  return q
}

export const assets = {
  page: (eventId: string, f: AssetFilter, offset: number, limit = 100, s: AssetSort = {}) => {
    const q = filterParams(f)
    q.set('limit', String(limit))
    q.set('offset', String(offset))
    if (s.sort && s.sort !== 'default') q.set('sort', s.sort)
    if (s.dir && s.sort && s.sort !== 'default') q.set('dir', s.dir)
    return api<AssetPage>(`/api/events/${eventId}/assets?${q}`)
  },
  patch: (
    id: string,
    b: {
      hidden?: boolean
      album_id?: string | null
      folder_id?: string | null
      faces_excluded?: boolean
      favorite?: boolean
      tags?: string[]
    },
  ) => api<Asset>(`/api/assets/${id}`, { method: 'PATCH', json: b }),
  /** PERMANENT deletion (workspace owners only). The portal reaches it only from the Trash screen. */
  remove: (id: string) => api(`/api/assets/${id}`, { method: 'DELETE' }),
  get: (id: string) => api<Asset>(`/api/assets/${id}`),
  trash: (id: string) => api<Asset>(`/api/assets/${id}/trash`, { method: 'POST' }),
  restore: (id: string) => api<Asset>(`/api/assets/${id}/restore`, { method: 'POST' }),
  retry: (id: string) => api<Asset>(`/api/assets/${id}/retry`, { method: 'POST' }),
  /** One photo through the classic upload (used for the cover chosen while creating an event). */
  upload: (eventId: string, file: File) => {
    const form = new FormData()
    form.append('file', file)
    return api<Asset>(`/api/events/${eventId}/assets`, { method: 'POST', body: form })
  },
}

/** Direct uploads still in flight (how the page offers to continue them after a reload). */
export const uploadSessions = {
  active: (eventId: string) => api<UploadSessionInfo[]>(`/api/events/${eventId}/uploads?active=true`),
  cancel: (id: string) => api(`/api/uploads/${id}/cancel`, { method: 'POST' }),
}

export const eventAccess = {
  get: (eventId: string) => api<EventAccess>(`/api/events/${eventId}/access`),
  /** a field that is present changes; null or blank removes a PIN or the date */
  put: (eventId: string, b: Partial<EventAccess>) =>
    api<EventAccess>(`/api/events/${eventId}/access`, { method: 'PUT', json: b }),
}

export const grants = {
  list: (eventId: string) => api<Grant[]>(`/api/events/${eventId}/grants`),
  create: (
    eventId: string,
    b: {
      kind: 'invite' | 'password'
      label?: string | null
      album_id?: string | null
      collection_id?: string | null
      can_download?: boolean
      can_upload?: boolean
      download_quality?: DownloadQuality
      require_otp?: boolean
      expires_at?: string | null
      password?: string
    },
  ) => api<GrantCreated>(`/api/events/${eventId}/grants`, { method: 'POST', json: b }),
  patch: (id: string, b: { can_download?: boolean; can_upload?: boolean; download_quality?: DownloadQuality; require_otp?: boolean }) =>
    api<Grant>(`/api/grants/${id}`, { method: 'PATCH', json: b }),
  reveal: (id: string) => api<GrantCreated>(`/api/grants/${id}/share`),
  /** a link that opens ONE photo; the same photo and download choice returns the link already made */
  quickShare: (eventId: string, assetId: string, b: { can_download?: boolean }) =>
    api<GrantCreated>(`/api/events/${eventId}/assets/${assetId}/quick-share`, { method: 'POST', json: b }),
  requestActionOtp: (id: string, action: 'revoke' | 'replace') =>
    api<StaffActionOtp>(`/api/grants/${id}/action-otp`, { method: 'POST', json: { action } }),
  /** always confirmed: the server takes no unconfirmed revoke */
  revoke: (id: string, payload: CriticalGrantActionPayload) =>
    api(`/api/grants/${id}/revoke`, { method: 'POST', json: payload }),
  /** a fresh link with the same settings; the old one is ended (guests signed out) */
  replace: (id: string, payload?: string | CriticalGrantActionPayload) =>
    api<GrantCreated>(`/api/grants/${id}/replace`, {
      method: 'POST',
      json: typeof payload === 'string' ? { expires_at: payload } : (payload ?? {}),
    }),
  activity: (eventId: string) => api<GuestActivity>(`/api/events/${eventId}/guest-activity`),
}

export const eventExports = {
  list: (eventId: string) => api<ExportItem[]>(`/api/events/${eventId}/exports`),
  create: (eventId: string, b: { quality: DownloadQuality; album_id?: string | null }) =>
    api<ExportItem>(`/api/events/${eventId}/exports`, { method: 'POST', json: b }),
  remove: (eventId: string, id: string) => api(`/api/events/${eventId}/exports/${id}`, { method: 'DELETE' }),
}

export const aiDelivery = {
  summary: (eventId: string) => api<DeliverySummary>(`/api/events/${eventId}/ai-delivery`),
  attention: (eventId: string, state: AttentionState | '', offset: number, limit = 48) =>
    api<AttentionPage>(
      `/api/events/${eventId}/ai-delivery/attention?${new URLSearchParams({ ...(state ? { state } : {}), offset: String(offset), limit: String(limit) })}`,
    ),
  rescan: (eventId: string, body: { scope?: 'failed' | 'unscanned' | 'needs_attention' | 'all'; asset_ids?: string[] }) =>
    api<RescanResult>(`/api/events/${eventId}/ai-delivery/rescan`, { method: 'POST', json: body }),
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

export const workspacesApi = {
  list: () => api<Workspace[]>('/api/workspaces'),
  create: (b: { name: string; business_type?: string }) => api<Workspace>('/api/workspaces', { method: 'POST', json: b }),
  get: (id: string) => api<Workspace>(`/api/workspaces/${id}`),
  update: (id: string, b: WorkspacePatch) => api<Workspace>(`/api/workspaces/${id}`, { method: 'PATCH', json: b }),
  nameHistory: (id: string) => api<{ old_name: string; new_name: string; changed_at: string; changed_by: string | null }[]>(`/api/workspaces/${id}/name-history`),
  onboarding: (id: string, status: 'completed' | 'skipped') =>
    api<Workspace>(`/api/workspaces/${id}/onboarding`, { method: 'POST', json: { status } }),
  uploadLogo: (id: string, file: File) => {
    const form = new FormData()
    form.append('file', file)
    return api<Workspace>(`/api/workspaces/${id}/logo`, { method: 'PUT', body: form })
  },
  removeLogo: (id: string) => api<Workspace>(`/api/workspaces/${id}/logo`, { method: 'DELETE' }),
  permissions: (id: string) => api<PermissionMatrix>(`/api/workspaces/${id}/permissions`),
  members: (id: string) => api<Member[]>(`/api/workspaces/${id}/members`),
  setRole: (id: string, userId: string, role: Role) =>
    api<Member>(`/api/workspaces/${id}/members/${userId}`, { method: 'PATCH', json: { role } }),
  setMemberPermissions: (id: string, userId: string, permissions: string[]) =>
    api<Member>(`/api/workspaces/${id}/members/${userId}/permissions`, { method: 'PATCH', json: { permissions } }),
  removeMember: (id: string, userId: string) => api(`/api/workspaces/${id}/members/${userId}`, { method: 'DELETE' }),
  invitations: (id: string) => api<Invitation[]>(`/api/workspaces/${id}/invitations`),
  invite: (id: string, b: { email: string; role: Role; permissions?: string[] }) =>
    api<InvitationCreated>(`/api/workspaces/${id}/invitations`, { method: 'POST', json: b }),
  revokeInvitation: (id: string, invitationId: string) =>
    api(`/api/workspaces/${id}/invitations/${invitationId}`, { method: 'DELETE' }),
}

export const invitationsApi = {
  preview: (token: string) => api<InvitationPreview>(`/api/invitations/${encodeURIComponent(token)}`),
  accept: (token: string) => api<Workspace>(`/api/invitations/${encodeURIComponent(token)}/accept`, { method: 'POST' }),
}

export const emailApi = {
  status: (orgId: string) => api<EmailStatus>(`/api/workspaces/${orgId}/email`),
  test: (orgId: string) => api<EmailTestResult>(`/api/workspaces/${orgId}/email/test`, { method: 'POST' }),
}

export const removalRequests = {
  list: (eventId: string, state: 'open' | 'resolved' = 'open') =>
    api<RemovalRequestPage>(`/api/events/${eventId}/removal-requests?state=${state}`),
  resolve: (eventId: string, assetId: string, action: RemovalAction) =>
    api<RemovalRequestPage>(`/api/events/${eventId}/removal-requests/${assetId}/resolve`, { method: 'POST', json: { action } }),
}

export const notificationsApi = {
  list: (unreadOnly = false) => api<NotificationPage>(`/api/notifications${unreadOnly ? '?unread_only=true' : ''}`),
  read: (id: string) => api(`/api/notifications/${id}/read`, { method: 'POST' }),
  readAll: () => api('/api/notifications/read-all', { method: 'POST' }),
}

export const accountSettings = {
  sessions: () => api<SessionInfo[]>('/api/account/sessions'),
  revokeSession: (id: string) => api(`/api/account/sessions/${id}`, { method: 'DELETE' }),
  revokeOthers: () => api<{ revoked: number }>('/api/account/sessions/revoke-others', { method: 'POST' }),
  preferences: () => api<Preferences>('/api/account/preferences'),
  updatePreferences: (b: { notifications?: Record<string, boolean>; email?: Record<string, boolean>; timezone?: string }) =>
    api<Preferences>('/api/account/preferences', { method: 'PATCH', json: b }),
  support: () => api<SupportInfo>('/api/support'),
}

export const drive = {
  summary: (eventId: string) => api<DriveSummary>(`/api/events/${eventId}/drive/summary`),
  tagSuggestions: (eventId: string) =>
    api<{ suggestions: string[]; source: string }>(`/api/events/${eventId}/drive/tag-suggestions`),
  /** One action over many photos: either the picked `ids` or everything matching `scope`. */
  bulk: (
    eventId: string,
    b: {
      action: BulkAction
      ids?: string[]
      scope?: AssetFilter
      destination?: { album_id?: string | null; folder_id?: string | null }
      collection_id?: string
      tags?: string[]
      confirm_count?: number
    },
  ) => api<BulkResult>(`/api/events/${eventId}/assets/bulk`, { method: 'POST', json: b }),
}

/** Highlights shown on the guest portal: a deliberate, ordered selection (workspace writers only). */
export const highlights = {
  list: (eventId: string) => api<HighlightList>(`/api/events/${eventId}/highlights`),
  add: (eventId: string, assetIds: string[]) =>
    api<HighlightAdd>(`/api/events/${eventId}/highlights`, { method: 'POST', json: { asset_ids: assetIds } }),
  remove: (eventId: string, assetIds: string[]) =>
    api<HighlightList>(`/api/events/${eventId}/highlights/remove`, { method: 'POST', json: { asset_ids: assetIds } }),
  order: (eventId: string, assetIds: string[]) =>
    api<HighlightList>(`/api/events/${eventId}/highlights/order`, { method: 'PUT', json: { asset_ids: assetIds } }),
}

/** "Preview as a guest": starts a short-lived preview session in this browser (no link secret involved). */
export const guestPreview = {
  start: (
    eventId: string,
    b: {
      grant_id?: string | null
      /** open one proofing client's page, read-only */
      proof_client_id?: string | null
      album_id?: string | null
      collection_id?: string | null
      can_download?: boolean
      download_quality?: DownloadQuality
      /** "draft" shows the unpublished gallery design instead of what guests see now */
      design?: 'published' | 'draft'
    },
  ) =>
    api<PreviewStarted>(`/api/events/${eventId}/guest-preview`, { method: 'POST', json: b }),
}

/** The gallery's look, with a draft and a published version (workspace writers only). */
export const designApi = {
  get: (eventId: string) => api<DesignState>(`/api/events/${eventId}/design`),
  saveDraft: (eventId: string, d: DesignConfig) => api<DesignState>(`/api/events/${eventId}/design`, { method: 'PUT', json: d }),
  publish: (eventId: string) => api<DesignState>(`/api/events/${eventId}/design/publish`, { method: 'POST' }),
  discard: (eventId: string) => api<DesignState>(`/api/events/${eventId}/design/discard`, { method: 'POST' }),
  restorePrevious: (eventId: string) => api<DesignState>(`/api/events/${eventId}/design/restore-previous`, { method: 'POST' }),
  applyTemplate: (eventId: string, templateId: string) => api<DesignState>(`/api/events/${eventId}/design/apply-template`, { method: 'POST', json: { template_id: templateId } }),
}

/** A workspace's named gallery looks (Phase 26). Applying one copies it into an event's draft. */
export const designTemplatesApi = {
  list: (orgId: string) => api<DesignTemplate[]>(`/api/workspaces/${orgId}/design-templates`),
  create: (orgId: string, name: string, config: DesignConfig) => api<DesignTemplate>(`/api/workspaces/${orgId}/design-templates`, { method: 'POST', json: { name, config } }),
  rename: (orgId: string, id: string, name: string) => api<DesignTemplate>(`/api/workspaces/${orgId}/design-templates/${id}`, { method: 'PATCH', json: { name } }),
  remove: (orgId: string, id: string) => api<void>(`/api/workspaces/${orgId}/design-templates/${id}`, { method: 'DELETE' }),
}

/** A workspace's named watermark setups (Phase 26). Applying one copies it into an event's overlay. */
export const watermarkPresetsApi = {
  list: (orgId: string) => api<WatermarkPreset[]>(`/api/workspaces/${orgId}/watermark-presets`),
  create: (orgId: string, name: string, config: PresetConfig) => api<WatermarkPreset>(`/api/workspaces/${orgId}/watermark-presets`, { method: 'POST', json: { name, config } }),
  update: (orgId: string, id: string, b: { name?: string; is_default?: boolean }) => api<WatermarkPreset>(`/api/workspaces/${orgId}/watermark-presets/${id}`, { method: 'PATCH', json: b }),
  remove: (orgId: string, id: string) => api<void>(`/api/workspaces/${orgId}/watermark-presets/${id}`, { method: 'DELETE' }),
  apply: (eventId: string, presetId: string) => api<Overlay>(`/api/events/${eventId}/overlay/apply-preset`, { method: 'POST', json: { preset_id: presetId } }),
}

type ItemsResult = { changed: number; skipped: { id: string; reason: string }[]; total: number }
/** Named sets of photos that can span albums: by hand or by tag, public or private. */
export const collectionsApi = {
  list: (eventId: string) => api<Collection[]>(`/api/events/${eventId}/collections`),
  create: (eventId: string, b: { title: string; description?: string | null; kind?: 'manual' | 'tag'; tag?: string | null; private?: boolean }) =>
    api<Collection>(`/api/events/${eventId}/collections`, { method: 'POST', json: b }),
  patch: (id: string, b: { title?: string; description?: string | null; private?: boolean; tag?: string; cover_asset_id?: string | null }) =>
    api<Collection>(`/api/collections/${id}`, { method: 'PATCH', json: b }),
  remove: (id: string) => api(`/api/collections/${id}`, { method: 'DELETE' }),
  order: (eventId: string, ids: string[]) =>
    api<Collection[]>(`/api/events/${eventId}/collections/order`, { method: 'POST', json: { ids } }),
  addItems: (id: string, assetIds: string[]) =>
    api<ItemsResult>(`/api/collections/${id}/items`, { method: 'PUT', json: { asset_ids: assetIds } }),
  removeItems: (id: string, assetIds: string[]) =>
    api<ItemsResult>(`/api/collections/${id}/items/remove`, { method: 'POST', json: { asset_ids: assetIds } }),
}

/** Phase 16: client proofing, the studio's side. Exports are plain downloads: the URL is built here and opened by the browser. */
export const proofings = {
  list: (eventId: string) => api<Proofing[]>(`/api/events/${eventId}/proofings`),
  get: (id: string) => api<Proofing>(`/api/proofings/${id}`),
  create: (eventId: string, b: ProofingInput) => api<Proofing>(`/api/events/${eventId}/proofings`, { method: 'POST', json: b }),
  patch: (id: string, b: ProofingPatch) => api<Proofing>(`/api/proofings/${id}`, { method: 'PATCH', json: b }),
  remove: (id: string) => api(`/api/proofings/${id}`, { method: 'DELETE' }),
  addClient: (id: string, b: { name: string; email?: string | null; phone?: string | null; kind?: 'invite' | 'password'; password?: string; joint_with?: string | null }) =>
    api<ProofClientCreated>(`/api/proofings/${id}/clients`, { method: 'POST', json: b }),
  setClientContact: (id: string, clientId: string, b: { email: string | null; phone: string | null }) =>
    api<ProofClient>(`/api/proofings/${id}/clients/${clientId}`, { method: 'PATCH', json: b }),
  removeClient: (id: string, clientId: string) => api(`/api/proofings/${id}/clients/${clientId}`, { method: 'DELETE' }),
  rounds: (id: string, clientId: string) => api<ProofRound[]>(`/api/proofings/${id}/clients/${clientId}/rounds`),
  approve: (id: string, clientId: string) => api<ProofClient>(`/api/proofings/${id}/clients/${clientId}/approve`, { method: 'POST' }),
  reopen: (id: string, clientId: string, note?: string) =>
    api<ProofClient>(`/api/proofings/${id}/clients/${clientId}/reopen`, { method: 'POST', json: note?.trim() ? { note: note.trim() } : {} }),
  review: (id: string, q: { client: string; choice: ProofReviewFilter; q?: string; offset?: number; limit?: number }) => {
    const p = new URLSearchParams({ client: q.client, choice: q.choice, offset: String(q.offset ?? 0), limit: String(q.limit ?? 60) })
    if (q.q?.trim()) p.set('q', q.q.trim())
    return api<ProofReviewPage>(`/api/proofings/${id}/review?${p}`)
  },
  exportQuery: (q: { format: ProofExportFormat; client: string; include: ProofExportInclude; ext?: boolean }) => {
    const p = new URLSearchParams({ format: q.format, client: q.client, include: q.include })
    if (q.ext !== undefined) p.set('ext', String(q.ext))
    return p
  },
  exportCheck: (id: string, q: { format: ProofExportFormat; client: string; include: ProofExportInclude; ext?: boolean }) =>
    api<ProofExportCheck>(`/api/proofings/${id}/export/check?${proofings.exportQuery(q)}`),
  /** the address the browser opens to download the file (same site, signed in by the cookie) */
  exportUrl: (id: string, q: { format: ProofExportFormat; client: string; include: ProofExportInclude; ext?: boolean }) =>
    `/api/proofings/${id}/export?${proofings.exportQuery(q)}`,
}

/** Phase 17: the invitation and its RSVP replies, the studio's side. The CSV is a plain download built on request, never stored. */
export const invitationApi = {
  get: (eventId: string) => api<InvitationState>(`/api/events/${eventId}/invitation`),
  saveDraft: (eventId: string, c: InvitationContent) => api<InvitationState>(`/api/events/${eventId}/invitation/draft`, { method: 'PUT', json: c }),
  publish: (eventId: string) => api<InvitationState>(`/api/events/${eventId}/invitation/publish`, { method: 'POST' }),
  unpublish: (eventId: string) => api<InvitationState>(`/api/events/${eventId}/invitation/unpublish`, { method: 'POST' }),
  settings: (eventId: string, b: InvitationSettingsInput) => api<InvitationState>(`/api/events/${eventId}/invitation/settings`, { method: 'PATCH', json: b }),
  replaceLink: (eventId: string) => api<InvitationState>(`/api/events/${eventId}/invitation/replace-link`, { method: 'POST' }),
  replies: (eventId: string, q: { attending?: RsvpAnswer | ''; q?: string; offset?: number; limit?: number } = {}) => {
    const p = new URLSearchParams({ offset: String(q.offset ?? 0), limit: String(q.limit ?? 100) })
    if (q.attending) p.set('attending', q.attending)
    if (q.q?.trim()) p.set('q', q.q.trim())
    return api<RsvpRepliesPage>(`/api/events/${eventId}/invitation/replies?${p}`)
  },
  removeReply: (eventId: string, replyId: string) => api(`/api/events/${eventId}/invitation/replies/${replyId}`, { method: 'DELETE' }),
  removeAllReplies: (eventId: string) => api(`/api/events/${eventId}/invitation/replies`, { method: 'DELETE' }),
  remind: (eventId: string) => api<{ queued: number }>(`/api/events/${eventId}/invitation/remind`, { method: 'POST' }),
  /** the address the browser opens to download the file (same site, signed in by the cookie) */
  exportUrl: (eventId: string) => `/api/events/${eventId}/invitation/replies/export.csv`,
  /** 22.7: the guest list, personal links, and what was sent */
  guests: (eventId: string) => api<InvitationGuestsPage>(`/api/events/${eventId}/invitation/guests`),
  addGuest: (eventId: string, b: { name: string; email?: string | null; phone?: string | null; plus_ones?: number }) =>
    api<InvitationGuest>(`/api/events/${eventId}/invitation/guests`, { method: 'POST', json: b }),
  importGuests: (eventId: string, text: string) => api<{ added: number; problems: string[] }>(`/api/events/${eventId}/invitation/guests/import`, { method: 'POST', json: { text } }),
  editGuest: (eventId: string, id: string, b: { name?: string; email?: string | null; phone?: string | null; plus_ones?: number }) =>
    api<InvitationGuest>(`/api/events/${eventId}/invitation/guests/${id}`, { method: 'PATCH', json: b }),
  removeGuest: (eventId: string, id: string) => api(`/api/events/${eventId}/invitation/guests/${id}`, { method: 'DELETE' }),
  sendGuests: (eventId: string, b: { channel: 'email' | 'sms' | 'whatsapp'; kind: 'invite' | 'reminder'; guest_ids?: string[] }) =>
    api<{ queued: number; skipped: Record<string, number> }>(`/api/events/${eventId}/invitation/guests/send`, { method: 'POST', json: b }),
  sentLog: (eventId: string) => api<InvitationSentRow[]>(`/api/events/${eventId}/invitation/reminders`),
}

/** Phase 18: analytics. Aggregates only; the CSV is a plain download built on request, never stored. */
const analyticsQs = (q: AnalyticsQuery) => {
  const p = new URLSearchParams()
  // the server's names for the two ends of the range are `from` and `to`
  if (q.first) p.set('from', q.first)
  if (q.last) p.set('to', q.last)
  if (q.tz) p.set('tz', q.tz)
  if (q.grain) p.set('grain', q.grain)
  const s = p.toString()
  return s ? `?${s}` : ''
}
export type ReportSettings = { has_password: boolean; expires_at: string | null; schedule: 'weekly' | 'monthly' | null; recipients: string[]; last_sent_at: string | null; mail_available: boolean }

export const photoInterestApi = {
  list: (eventId: string, sort: 'hearts' | 'downloads' = 'hearts') => api<PhotoInterest>(`/api/events/${eventId}/photo-interest?sort=${sort}&limit=24`),
  csvUrl: (eventId: string, sort: 'hearts' | 'downloads' = 'hearts') => `/api/events/${eventId}/photo-interest.csv?sort=${sort}`,
}

export const analyticsApi = {
  get: (eventId: string, q: AnalyticsQuery = {}) => api<EventAnalytics>(`/api/events/${eventId}/analytics${analyticsQs(q)}`),
  csvUrl: (eventId: string, q: AnalyticsQuery = {}) => `/api/events/${eventId}/analytics/export.csv${analyticsQs(q)}`,
  workspace: (orgId: string, q: AnalyticsQuery = {}) => api<WorkspaceAnalytics>(`/api/workspaces/${orgId}/analytics${analyticsQs(q)}`),
  operations: (eventId: string) => api<EventOperations>(`/api/events/${eventId}/operations`),
  pause: (eventId: string, note: string) => api<EventOperations>(`/api/events/${eventId}/operations/pause`, { method: 'POST', json: { note: note.trim() || null } }),
  resume: (eventId: string) => api<EventOperations>(`/api/events/${eventId}/operations/resume`, { method: 'POST' }),
  reportLink: (eventId: string) => api<ReportLink>(`/api/events/${eventId}/report-link`),
  enableReportLink: (eventId: string, replace = false) =>
    api<ReportLink>(`/api/events/${eventId}/report-link${replace ? '?replace=true' : ''}`, { method: 'POST' }),
  disableReportLink: (eventId: string) => api(`/api/events/${eventId}/report-link`, { method: 'DELETE' }),
  /** 22.7: a password and end date on the link, and a summary e-mailed to chosen team members */
  reportSettings: (eventId: string) => api<ReportSettings>(`/api/events/${eventId}/report-link/settings`),
  setReportSettings: (eventId: string, j: { password?: string; remove_password?: boolean; expires_on: string | null; schedule: 'weekly' | 'monthly' | null; recipients: string[] }) =>
    api<ReportSettings>(`/api/events/${eventId}/report-link/settings`, { method: 'PUT', json: j }),
  unlockReport: (token: string, password: string) => api<{ pass: string }>(`/api/report/${encodeURIComponent(token)}/unlock`, { method: 'POST', json: { password } }),
  /** the public read-only report: no sign-in, the link's secret is in the path (and the pass, when the host set a password) */
  report: (token: string, q: AnalyticsQuery = {}, pass?: string | null) =>
    api<EventReport>(`/api/report/${encodeURIComponent(token)}${analyticsQs(q)}`, { headers: pass ? { 'X-Report-Pass': pass } : undefined }),
}

/** Phase 18: sponsors, the photo overlay and the consent-based lead card. */
export const sponsorsApi = {
  list: (eventId: string) => api<Sponsor[]>(`/api/events/${eventId}/sponsors`),
  add: (eventId: string, b: SponsorInput) => api<Sponsor>(`/api/events/${eventId}/sponsors`, { method: 'POST', json: b }),
  patch: (eventId: string, id: string, b: Partial<SponsorInput> & { sort_order?: number }) =>
    api<Sponsor>(`/api/events/${eventId}/sponsors/${id}`, { method: 'PATCH', json: b }),
  remove: (eventId: string, id: string) => api(`/api/events/${eventId}/sponsors/${id}`, { method: 'DELETE' }),
  setLogo: (eventId: string, id: string, file: File) => {
    // the server reads a multipart form with one field called `file` (like the workspace logo)
    const form = new FormData()
    form.append('file', file)
    return api<Sponsor>(`/api/events/${eventId}/sponsors/${id}/logo`, { method: 'PUT', body: form })
  },
  fetchLogo: (eventId: string, id: string, url?: string) =>
    api<Sponsor>(`/api/events/${eventId}/sponsors/${id}/logo/fetch`, {
      method: 'POST',
      json: url ? { url } : {},
    }),
  removeLogo: (eventId: string, id: string) => api<Sponsor>(`/api/events/${eventId}/sponsors/${id}/logo`, { method: 'DELETE' }),
  overlay: (eventId: string) => api<Overlay>(`/api/events/${eventId}/overlay`),
  saveOverlay: (eventId: string, b: OverlayBody) => api<Overlay>(`/api/events/${eventId}/overlay`, { method: 'PUT', json: b }),
  /** a synthetic test picture stamped with the settings being edited; nothing is saved */
  previewOverlay: async (eventId: string, b: OverlayBody): Promise<Blob> => {
    const res = await fetch(`/api/events/${eventId}/overlay/preview`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Accept: 'image/jpeg' },
      body: JSON.stringify(b),
    })
    if (!res.ok) throw new ApiError(res.status, 'Could not make the preview', null)
    return res.blob()
  },
}
export const leadsApi = {
  config: (eventId: string) => api<LeadConfig>(`/api/events/${eventId}/leads/config`),
  saveConfig: (eventId: string, b: LeadConfigInput) => api<LeadConfig>(`/api/events/${eventId}/leads/config`, { method: 'PUT', json: b }),
  list: (eventId: string, p: { state?: LeadState; q?: string; offset?: number } = {}) => {
    const qs = new URLSearchParams({ limit: '50', offset: String(p.offset ?? 0) })
    if (p.state) qs.set('state', p.state)
    if (p.q) qs.set('q', p.q)
    return api<LeadPage>(`/api/events/${eventId}/leads?${qs}`)
  },
  remove: (eventId: string, id: string) => api(`/api/events/${eventId}/leads/${id}`, { method: 'DELETE' }),
  csvUrl: (eventId: string) => `/api/events/${eventId}/leads/export.csv`,
}
/** Phase 27.2: picks guests chose to share, after they said yes on the page in their e-mail */
export const favListsApi = {
  list: (eventId: string) => api<SharedFavPage>(`/api/events/${eventId}/favourite-lists`),
  remove: (eventId: string, id: string) => api(`/api/events/${eventId}/favourite-lists/${id}`, { method: 'DELETE' }),
  csvUrl: (eventId: string) => `/api/events/${eventId}/favourite-lists.csv`,
}
