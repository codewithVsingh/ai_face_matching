import { api, ApiError, describeDetail } from './http'
import type { OwnReply, PublicInvitation, RsvpInput, RsvpSaved } from './types'

/**
 * Phase 17: the public side of an invitation. No sign-in and no cookie: the link's token is in the path of
 * every call. A password-protected invitation also needs the short-lived pass from `unlock`, sent as a
 * header; a guest's own reply is changed or withdrawn only with the edit token the server gave them
 * (also a header, never in an address).
 */
const path = (token: string, rest = '') => `/api/invite/${encodeURIComponent(token)}${rest}`
const passHeader = (pass: string | null | undefined): Record<string, string> => (pass ? { 'X-Invite-Pass': pass } : {})
const ownHeaders = (pass: string | null | undefined, edit: string): Record<string, string> => ({ ...passHeader(pass), 'X-Rsvp-Edit': edit })

export const inviteApi = {
  get: (token: string, pass?: string | null, guest?: string | null) => api<PublicInvitation>(path(token) + (guest ? `?g=${encodeURIComponent(guest)}` : ''), { headers: passHeader(pass) }),
  unlock: (token: string, password: string) => api<{ pass: string }>(path(token, '/unlock'), { method: 'POST', json: { password } }),
  /** a photo the host chose for the page (only those). Plain `<img>` use works without a password; with one, fetch it with `blob` */
  photoPath: (token: string, assetId: string, size: 'thumb' | 'preview') => path(token, `/photo/${assetId}?size=${size}`),
  calendarPath: (token: string) => path(token, '/calendar.ics'),
  /** fetch a file with the pass header and keep it as a Blob (an `<img>` or a link cannot send headers) */
  blob: async (url: string, pass?: string | null): Promise<Blob> => {
    let res: Response
    try {
      res = await fetch(url, { headers: passHeader(pass) })
    } catch {
      throw new ApiError(0, 'Cannot reach the server. Check your connection and try again.', null)
    }
    if (!res.ok) throw new ApiError(res.status, describeDetail(null, `Request failed (${res.status})`).message, null)
    return res.blob()
  },
  reply: (token: string, pass: string | null | undefined, body: RsvpInput) =>
    api<RsvpSaved>(path(token, '/rsvp'), { method: 'POST', json: body, headers: passHeader(pass) }),
  ownReply: (token: string, pass: string | null | undefined, edit: string) => api<OwnReply>(path(token, '/reply'), { headers: ownHeaders(pass, edit) }),
  changeReply: (token: string, pass: string | null | undefined, edit: string, body: RsvpInput & { remove_email: boolean }) =>
    api<RsvpSaved>(path(token, '/reply'), { method: 'PUT', json: body, headers: ownHeaders(pass, edit) }),
  withdraw: (token: string, pass: string | null | undefined, edit: string) =>
    api(path(token, '/reply'), { method: 'DELETE', headers: ownHeaders(pass, edit) }),
  /** the links in the e-mails: a button on a page, never an automatic GET */
  confirmEmail: (token: string) => api<{ title: string }>('/api/invite/mail/confirm', { method: 'POST', json: { token } }),
  unsubscribe: (token: string) => api('/api/invite/mail/unsubscribe', { method: 'POST', json: { token } }),
}
