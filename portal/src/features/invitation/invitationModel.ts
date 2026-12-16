import { ApiError } from '../../api/http'
import type { InvitationContent, InvitationState, PublicRsvpRules, RemindReason, RsvpAnswer, RsvpClosedReason } from '../../api/types'

/** A brand-new invitation: nothing but a template, a time zone and the cover layout. */
export function emptyContent(timezone = 'UTC'): InvitationContent {
  return {
    v: 1,
    template: 'wedding',
    accent: null,
    heading_font: 'theme',
    mode: 'theme',
    cover_layout: 'full',
    title: null,
    tagline: null,
    hosts: [],
    message: null,
    starts_at: null,
    ends_at: null,
    timezone,
    venue_name: null,
    address: null,
    maps_url: null,
    schedule: [],
    details: [],
    contact_line: null,
    cover_asset_id: null,
    photo_ids: [],
  }
}

export const browserZone = (): string => {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC'
  } catch {
    return 'UTC'
  }
}

/** Zones the picker offers first; any IANA name the browser knows can still be typed. */
export function zoneChoices(current: string): string[] {
  let all: string[] = []
  try {
    all = (Intl as unknown as { supportedValuesOf?: (k: string) => string[] }).supportedValuesOf?.('timeZone') ?? []
  } catch {
    all = []
  }
  const common = ['UTC', 'Asia/Kolkata', 'Asia/Dubai', 'Asia/Singapore', 'Europe/London', 'Europe/Paris', 'America/New_York', 'America/Chicago', 'America/Los_Angeles', 'Australia/Sydney']
  return [...new Set([current, ...common, ...all])]
}

// ---- local wall-clock times ----------------------------------------------------------------------------------------
// The server keeps "the time on the clock at the venue" ("2030-02-14T18:30:00") and a zone name. These helpers never go
// through the browser's own time zone, so a guest in another country sees the venue's clock.
const WALL = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/

export type Wall = { y: number; mo: number; d: number; h: number; mi: number }

export function parseWall(s: string | null | undefined): Wall | null {
  const m = WALL.exec(s ?? '')
  if (!m) return null
  return { y: +m[1]!, mo: +m[2]!, d: +m[3]!, h: +m[4]!, mi: +m[5]! }
}

const asUtc = (w: Wall) => new Date(Date.UTC(w.y, w.mo - 1, w.d, w.h, w.mi))

/** "Thursday 14 February 2030", in the reader's own language and spelling, for the venue's calendar day. */
export function wallDate(s: string | null | undefined, style: 'long' | 'short' = 'long'): string {
  const w = parseWall(s)
  if (!w) return ''
  return asUtc(w).toLocaleDateString(undefined, { timeZone: 'UTC', weekday: style === 'long' ? 'long' : 'short', day: 'numeric', month: style === 'long' ? 'long' : 'short', year: 'numeric' })
}

export function wallTime(s: string | null | undefined): string {
  const w = parseWall(s)
  if (!w) return ''
  return asUtc(w).toLocaleTimeString(undefined, { timeZone: 'UTC', hour: 'numeric', minute: '2-digit' })
}

/** "IST", "GMT+5:30", "EST": which clock the times are on. Empty when the browser cannot say. */
export function zoneLabel(s: string | null | undefined, timeZone: string): string {
  const w = parseWall(s)
  if (!w) return ''
  try {
    const parts = new Intl.DateTimeFormat('en-US', { timeZone, timeZoneName: 'short' }).formatToParts(asUtc(w))
    return parts.find((p) => p.type === 'timeZoneName')?.value ?? ''
  } catch {
    return ''
  }
}

const sameDay = (a: Wall, b: Wall) => a.y === b.y && a.mo === b.mo && a.d === b.d

/** The line under the title: "Thursday 14 February 2030 · 6:30 PM – 11:00 PM IST". */
export function whenText(c: Pick<InvitationContent, 'starts_at' | 'ends_at' | 'timezone'>): string {
  const a = parseWall(c.starts_at)
  if (!a) return ''
  const b = parseWall(c.ends_at)
  const zone = zoneLabel(c.starts_at, c.timezone)
  const tail = zone ? ` ${zone}` : ''
  if (!b) return `${wallDate(c.starts_at)} · ${wallTime(c.starts_at)}${tail}`
  if (sameDay(a, b)) return `${wallDate(c.starts_at)} · ${wallTime(c.starts_at)} – ${wallTime(c.ends_at)}${tail}`
  return `${wallDate(c.starts_at)} ${wallTime(c.starts_at)} – ${wallDate(c.ends_at)} ${wallTime(c.ends_at)}${tail}`
}

/** The value an `<input type="datetime-local">` wants: "2030-02-14T18:30". */
export const toLocalInput = (s: string | null | undefined): string => (parseWall(s) ? (s as string).slice(0, 16) : '')

/** The reply deadline is a real moment (not venue time): shown and edited in the reader's own zone. */
export function instantToLocalInput(iso: string | null | undefined): string {
  if (!iso) return ''
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ''
  const p = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`
}
export function localInputToInstant(v: string): string | null {
  if (!v) return null
  const d = new Date(v)
  return Number.isNaN(d.getTime()) ? null : d.toISOString()
}

export const deadlineText = (iso: string | null | undefined): string =>
  iso ? new Date(iso).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' }) : ''

// ---- what the studio may publish ----------------------------------------------------------------------------------
/** Mirrors the server's rule: the only thing a page cannot do without is a start time. */
export function publishProblem(c: InvitationContent): string | null {
  if (!parseWall(c.starts_at)) return 'Give the date and time before publishing.'
  return null
}

export const sameContent = (a: InvitationContent, b: InvitationContent) => JSON.stringify(a) === JSON.stringify(b)

/** The server answers with seconds ("2030-02-14T18:30:00"); the editor works in minutes, like its inputs. */
const minutes = (s: string | null) => (parseWall(s) ? (s as string).slice(0, 16) : null)
export function normalizeContent(c: InvitationContent): InvitationContent {
  return { ...c, starts_at: minutes(c.starts_at), ends_at: minutes(c.ends_at), schedule: c.schedule.map((s) => ({ ...s, at: minutes(s.at) ?? s.at })) }
}

const orNull = (s: string | null | undefined) => (s && s.trim() ? s.trim() : null)

/** What is sent: blank text becomes "nothing" and blank host names are dropped. */
export function tidyContent(c: InvitationContent): InvitationContent {
  return {
    ...c,
    title: orNull(c.title),
    tagline: orNull(c.tagline),
    message: orNull(c.message),
    venue_name: orNull(c.venue_name),
    address: orNull(c.address),
    maps_url: orNull(c.maps_url),
    contact_line: orNull(c.contact_line),
    hosts: c.hosts.map((h) => h.trim()).filter(Boolean),
    schedule: c.schedule.map((s) => ({ ...s, title: s.title.trim(), place: orNull(s.place) })),
    details: c.details.map((d) => ({ label: d.label.trim(), text: d.text.trim() })),
  }
}

/** Problems the editor can see before asking the server (the server checks everything again). */
export function contentProblem(c: InvitationContent): string | null {
  if (c.starts_at && c.ends_at && c.ends_at < c.starts_at) return 'The end cannot be before the start.'
  if (c.schedule.some((s) => !parseWall(s.at) || !s.title.trim())) return 'Each schedule line needs a time and a title.'
  if (c.details.some((d) => !d.label.trim() || !d.text.trim())) return 'Each “good to know” line needs a label and a text.'
  if (c.maps_url && c.maps_url.trim() && !isHttps(c.maps_url.trim())) return 'The maps link must start with https://'
  return null
}

/** The content to edit: the draft if there is one, else what is published, else a blank page. */
export const workingContent = (s: InvitationState | undefined, fallbackZone: string): InvitationContent => normalizeContent(s?.draft ?? s?.published ?? emptyContent(fallbackZone))

export const STATUS: Record<InvitationState['status'], { label: string; tone: 'neutral' | 'good' | 'warn'; note: string }> = {
  none: { label: 'Not started', tone: 'neutral', note: 'Nobody can see anything until you publish.' },
  draft: { label: 'Draft, not published', tone: 'neutral', note: 'Guests cannot see it yet. Publish to switch the link on.' },
  published: { label: 'Published', tone: 'good', note: 'Anyone with the link sees this invitation.' },
  changes: { label: 'Published, with unpublished changes', tone: 'warn', note: 'Guests still see the published version. Publish to update what they see.' },
  unpublished: { label: 'Switched off', tone: 'warn', note: 'The link shows nothing until you publish again. Replies you received are kept.' },
}

export const ANSWERS: { id: RsvpAnswer; label: string; short: string }[] = [
  { id: 'yes', label: 'Yes, I’ll be there', short: 'Yes' },
  { id: 'maybe', label: 'Maybe', short: 'Maybe' },
  { id: 'no', label: 'Sorry, I can’t make it', short: 'No' },
]
export const answerLabel = (a: RsvpAnswer) => ANSWERS.find((x) => x.id === a)?.short ?? a

export const CLOSED_WORDS: Record<RsvpClosedReason, string> = {
  disabled: 'The hosts are not collecting replies on this page.',
  deadline_passed: 'The deadline for replies has passed.',
  event_over: 'This event is over.',
  full: 'This event is full: there are no places left.',
}

export function spotsText(r: Pick<PublicRsvpRules, 'spots_left'>): string | null {
  if (r.spots_left === null) return null
  if (r.spots_left === 0) return 'No places left'
  return r.spots_left === 1 ? 'Only 1 place left' : `${r.spots_left} places left`
}

export const REMIND_WORDS: Record<RemindReason, string> = {
  email_not_configured: 'E-mail is not set up on this server yet, so nothing can be sent. You can still copy the reminder text and send it yourself.',
  not_live: 'Publish the invitation first.',
  too_soon: 'A reminder was sent a little while ago. You can send another later.',
  event_over: 'The event is over.',
  nobody: 'Nobody has confirmed an e-mail address for reminders yet.',
}

// ---- text to share -------------------------------------------------------------------------------------------------
export function inviteMessage(title: string, c: Pick<InvitationContent, 'starts_at' | 'ends_at' | 'timezone' | 'venue_name'>, url: string): string {
  const when = whenText(c)
  const where = c.venue_name ? ` at ${c.venue_name}` : ''
  return `You are invited to ${title}${when ? `: ${when}${where}` : where}. Details and RSVP: ${url}`
}

export function reminderMessage(title: string, c: Pick<InvitationContent, 'starts_at' | 'ends_at' | 'timezone' | 'venue_name'>, url: string): string {
  const when = whenText(c)
  const where = c.venue_name ? ` at ${c.venue_name}` : ''
  return `A reminder: ${title}${when ? ` is on ${when}${where}` : ''}. Please reply if your plans have changed: ${url}`
}

// ---- what this browser remembers ------------------------------------------------------------------------------------
// The edit token of a guest's own reply lives in this browser only (localStorage), and the short-lived password pass in
// the tab (sessionStorage). Neither is ever put in an address. The key is a hash of the link, not the link itself.
export function keyFor(token: string): string {
  let h = 5381
  for (let i = 0; i < token.length; i++) h = ((h * 33) ^ token.charCodeAt(i)) >>> 0
  return h.toString(36)
}
type Store = Pick<Storage, 'getItem' | 'setItem' | 'removeItem'>
const safe = (which: 'localStorage' | 'sessionStorage'): Store | null => {
  try {
    return window[which]
  } catch {
    return null
  }
}
const read = (s: Store | null, k: string) => {
  try {
    return s?.getItem(k) ?? null
  } catch {
    return null
  }
}
const write = (s: Store | null, k: string, v: string | null) => {
  try {
    if (v === null) s?.removeItem(k)
    else s?.setItem(k, v)
  } catch {
    /* private mode or full: the page still works, it just will not remember */
  }
}
export const remembered = {
  edit: (token: string) => read(safe('localStorage'), `iv.edit.${keyFor(token)}`),
  setEdit: (token: string, v: string | null) => write(safe('localStorage'), `iv.edit.${keyFor(token)}`, v),
  pass: (token: string) => read(safe('sessionStorage'), `iv.pass.${keyFor(token)}`),
  setPass: (token: string, v: string | null) => write(safe('sessionStorage'), `iv.pass.${keyFor(token)}`, v),
}

export const isHttps = (u: string | null | undefined) => !!u && /^https:\/\//i.test(u)

/** "A", "A & B", "A, B & C". */
export function joinNames(names: string[]): string {
  if (names.length <= 1) return names[0] ?? ''
  return `${names.slice(0, -1).join(', ')} & ${names[names.length - 1]}`
}

/** Turn what the server said into one sentence a guest can act on. */
export function replyProblem(e: unknown): string {
  if (!(e instanceof ApiError)) return 'That did not work. Please try again.'
  const d = (e.detail && typeof e.detail === 'object' ? e.detail : {}) as { left?: number; max?: number }
  if (e.status === 0) return e.message
  if (e.status === 429) return 'Too many tries from this device. Please wait a while and try again.'
  if (e.code === 'full') return d.left ? `Only ${d.left} ${d.left === 1 ? 'place is' : 'places are'} left. Please lower the number of people.` : 'This event is full.'
  if (e.code === 'too_many_guests') return `You can reply for up to ${d.max ?? 'a few'} people at a time.`
  if (e.code === 'deadline_passed' || e.code === 'rsvp_closed') return e.message
  if (e.status === 404) return 'We could not find your reply. It may have been removed by the hosts.'
  return e.message || 'That did not work. Please try again.'
}
