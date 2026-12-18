/** Account and privacy safety (22.2): address change, deletion with undo, one-time codes, workspace
 *  deletion and hand-over, retention, and guests asking about their data. */
import { api } from './http'

export type SecurityState = {
  pending_email: string | null
  deletion_due_at: string | null
  mail_configured: boolean
  totp_enabled: boolean
  recovery_codes_left: number
}

export const accountApi = {
  security: () => api<SecurityState>('/api/auth/security'),
  changeEmail: (current_password: string, new_email: string) =>
    api<{ status: string }>('/api/auth/email', { method: 'POST', json: { current_password, new_email } }),
  dropEmailChange: () => api('/api/auth/email/pending', { method: 'DELETE' }),
  emailLink: (action: 'confirm' | 'cancel' | 'undo', token: string) =>
    api<{ status: string }>(`/api/auth/email/${action}`, { method: 'POST', json: { token } }),
  deleteAccount: (current_password: string) =>
    api<{ deletion_due_at: string }>('/api/auth/delete-account', { method: 'POST', json: { current_password } }),
  keepAccount: () => api('/api/auth/delete-account/cancel', { method: 'POST' }),
  totpSetup: (current_password: string) =>
    api<{ secret: string; otpauth_uri: string }>('/api/auth/totp/setup', { method: 'POST', json: { current_password } }),
  totpEnable: (code: string) => api<{ recovery_codes: string[] }>('/api/auth/totp/enable', { method: 'POST', json: { code } }),
  totpDisable: (current_password: string, code: string) =>
    api('/api/auth/totp/disable', { method: 'POST', json: { current_password, code } }),
  reauth: (password: string, code?: string) =>
    api('/api/auth/reauth', { method: 'POST', json: { password, code: code || null } }),
}

export type Retention = {
  archive_events_days: number | null
  delete_rsvp_days: number | null
  delete_enquiry_days: number | null
  erase_contact_days: number | null
}

export const workspaceSafetyApi = {
  remove: (orgId: string, current_password: string, confirm_name: string) =>
    api<{ deletion_due_at: string }>(`/api/workspaces/${orgId}/delete`, { method: 'POST', json: { current_password, confirm_name } }),
  keep: (orgId: string) => api(`/api/workspaces/${orgId}/delete/cancel`, { method: 'POST' }),
  transfer: (orgId: string, current_password: string, user_id: string) =>
    api(`/api/workspaces/${orgId}/transfer-ownership`, { method: 'POST', json: { current_password, user_id } }),
  retention: (orgId: string) => api<Retention>(`/api/workspaces/${orgId}/retention`),
  setRetention: (orgId: string, body: Retention) => api<Retention>(`/api/workspaces/${orgId}/retention`, { method: 'PUT', json: body }),
}

export type PrivacyKind = 'remove_face' | 'delete_data' | 'copy' | 'other'

export type PrivacyRequest = {
  id: string
  kind: PrivacyKind
  email: string | null
  message: string | null
  state: 'open' | 'done' | 'declined'
  photos: number
  thumb_urls: string[]
  created_at: string
  resolved_at: string | null
  resolution: string | null
}

export type PrivacyPage = { open: number; can_remove_faces: boolean; items: PrivacyRequest[] }

export const privacyApi = {
  contact: () => api<{ available: boolean; studio_name: string; contact_email: string | null }>('/api/guest/privacy'),
  ask: (body: { kind: PrivacyKind; email: string; message: string | null }) =>
    api<{ status: string }>('/api/guest/privacy', { method: 'POST', json: body }),
  confirm: (token: string) => api<{ studio_name: string }>('/api/privacy/confirm', { method: 'POST', json: { token } }),
  list: (eventId: string, state: 'open' | 'resolved') => api<PrivacyPage>(`/api/events/${eventId}/privacy-requests?state=${state}`),
  resolve: (eventId: string, id: string, body: { action: 'done' | 'declined'; note: string | null; remove_faces: boolean }) =>
    api<PrivacyPage>(`/api/events/${eventId}/privacy-requests/${id}/resolve`, { method: 'POST', json: body }),
}

export const KIND_LABELS: Record<PrivacyKind, string> = {
  remove_face: 'Remove my face from face search',
  delete_data: 'Delete what you keep about me',
  copy: 'Tell me what you hold about me',
  other: 'Something else',
}
