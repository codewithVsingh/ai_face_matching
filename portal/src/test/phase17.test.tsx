import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { Outlet, Route, Routes, useLocation } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { EventItem, InvitationContent, InvitationState, PublicInvitation, PublicInvitationContent, RsvpReply, RsvpTotals } from '../api/types'
import { InvitationView } from '../features/invitation/InvitationView'
import {
  contentProblem,
  emptyContent,
  instantToLocalInput,
  inviteMessage,
  joinNames,
  keyFor,
  localInputToInstant,
  normalizeContent,
  parseWall,
  publishProblem,
  reminderMessage,
  remembered,
  spotsText,
  tidyContent,
  toLocalInput,
  wallDate,
  wallTime,
  whenText,
} from '../features/invitation/invitationModel'
import { TEMPLATES, invitationStyle, resolveHeading, resolveMode } from '../features/invitation/templates'
import { accentVars } from '../features/guest/theme'
import { contrastRatio } from '../features/gallery/color'
import { describeActivity } from '../lib/activity'
import { queryClient } from '../lib/session'
import { forgetWorkspace } from '../lib/workspace'
import EventInvitation from '../pages/app/EventInvitation'
import EventLayout from '../pages/app/EventLayout'
import EventReplies from '../pages/app/EventReplies'
import InvitationPage from '../pages/invite/InvitationPage'
import { InviteMailConfirm, InviteMailUnsubscribe } from '../pages/invite/MailConfirm'
import { mockFetch, renderApp } from './utils'

beforeEach(() => {
  forgetWorkspace()
  localStorage.clear()
  sessionStorage.clear()
})
afterEach(() => {
  vi.unstubAllGlobals()
  vi.useRealTimers()
  queryClient.clear()
})

// ---------------------------------------------------------------------------------------------
// fixtures
// ---------------------------------------------------------------------------------------------
const content = (over: Partial<InvitationContent> = {}): InvitationContent => ({
  ...emptyContent('Asia/Kolkata'),
  title: 'Asha and Rohan',
  tagline: 'Two families, one evening',
  hosts: ['Asha', 'Rohan'],
  message: 'Join us for the wedding.\nDinner follows.',
  starts_at: '2030-02-14T18:30',
  ends_at: '2030-02-14T23:00',
  venue_name: 'Grand Hall',
  address: '1 Main Road, Pune',
  maps_url: 'https://maps.app.goo.gl/abc123',
  schedule: [{ at: '2030-02-14T18:30', title: 'Welcome drinks', place: 'Lawn' }],
  details: [{ label: 'Dress code', text: 'Festive' }],
  ...over,
})
const published = (over: Partial<InvitationContent> = {}): PublicInvitationContent => ({ ...content(over), title: over.title ?? 'Asha and Rohan' }) as PublicInvitationContent

const TOTALS: RsvpTotals = { replies: 3, yes: 2, yes_guests: 5, maybe: 1, maybe_guests: 1, no: 0, capacity: 10, capacity_left: 5 }
const state = (over: Partial<InvitationState> = {}): InvitationState => ({
  event_id: 'e1',
  exists: true,
  status: 'published',
  live: true,
  draft: content(),
  published: content(),
  version: 2,
  link_path: '/i/TOKEN.abc',
  rules: { rsvp_enabled: true, rsvp_deadline_at: null, max_guests_per_reply: 4, capacity_total: 10, remind_days_before: 2, has_password: false },
  totals: TOTALS,
  mail_configured: true,
  remind: { ok: true, reason: null, recipients: 2, next_at: null },
  draft_updated_at: '2030-01-01T10:00:00Z',
  published_at: '2030-01-01T10:00:00Z',
  can_manage: true,
  ...over,
})

const pub = (over: Partial<PublicInvitation> = {}): PublicInvitation => ({
  locked: false,
  title: 'Asha and Rohan',
  content: published(),
  version: 2,
  rsvp: { open: true, reason: null, deadline_at: null, max_guests: 4, spots_left: null },
  mail_available: false,
  ...over,
})

const EV = { id: 'e1', org_id: 'o1', name: 'Mehta wedding', event_date: '2030-02-14', location: 'Pune', state: 'active', kind: 'event', face_search_enabled: true, watermark_text: null, created_at: '2030-01-01T00:00:00Z', asset_count: 3, access: ['invitation.view', 'invitation.manage', 'assets.read'] } as unknown as EventItem
const READ_ONLY = { ...EV, access: ['invitation.view', 'assets.read'] } as EventItem
const GALLERY = { ...EV, kind: 'gallery' } as EventItem

const asset = (id: string) => ({ id, event_id: 'e1', status: 'ready', deleted: false, hidden: false, thumb_url: `/api/assets/${id}/thumb`, preview_url: `/api/assets/${id}/preview`, width: 400, height: 300 })
const ASSETS = { total: 3, items: ['a1', 'a2', 'a3'].map(asset) }

const reply = (over: Partial<RsvpReply> = {}): RsvpReply => ({
  id: 'r1',
  name: 'Meera Shah',
  attending: 'yes',
  guests: 2,
  note: 'Looking forward',
  email: 'meera@example.com',
  email_state: 'active',
  created_at: '2030-01-02T10:00:00Z',
  updated_at: '2030-01-02T10:00:00Z',
  ...over,
})

const asStudio = (el: React.ReactElement, ev: EventItem = EV) => (
  <Routes>
    <Route element={<Outlet context={{ event: ev }} />}>
      <Route index element={el} />
      <Route path="invitation" element={el} />
      <Route path="invitation/replies" element={el} />
    </Route>
  </Routes>
)
function Where() {
  const l = useLocation()
  return <span data-testid="where">{l.pathname + l.search}</span>
}
const guestPage = (token = 'tok.123') => renderApp(<Routes><Route path="i/:token" element={<InvitationPage />} /></Routes>, `/i/${token}`)

// ---------------------------------------------------------------------------------------------
// plain functions: times, text, storage
// ---------------------------------------------------------------------------------------------
describe('times are the clock at the venue, never shifted by the reader’s time zone', () => {
  it('reads and shows a wall-clock time', () => {
    expect(parseWall('2030-02-14T18:30:00')).toEqual({ y: 2030, mo: 2, d: 14, h: 18, mi: 30 })
    expect(parseWall('nonsense')).toBeNull()
    expect(wallDate('2030-02-14T18:30')).toMatch(/14/)
    expect(wallDate('2030-02-14T18:30')).toMatch(/2030/)
    expect(wallTime('2030-02-14T18:30')).toMatch(/6:30|18:30/)
    expect(wallTime('2030-02-14T00:05')).toMatch(/12:05|00:05/)
  })

  it('writes one line for the start and end, and names the zone when it can', () => {
    const a = whenText({ starts_at: '2030-02-14T18:30:00', ends_at: '2030-02-14T23:00:00', timezone: 'Asia/Kolkata' })
    expect(a).toMatch(/6:30|18:30/)
    expect(a).toMatch(/11:00|23:00/)
    expect(a).toMatch(/GMT\+5:30|IST/)
    const b = whenText({ starts_at: '2030-02-14T18:30:00', ends_at: null, timezone: 'America/New_York' })
    expect(b).toMatch(/6:30|18:30/) // the same clock, whatever the zone
    expect(b).toMatch(/EST|GMT-5/)
    expect(whenText({ starts_at: null, ends_at: null, timezone: 'UTC' })).toBe('')
  })

  it('shows both days when the event runs over midnight', () => {
    const t = whenText({ starts_at: '2030-02-14T20:00', ends_at: '2030-02-15T02:00', timezone: 'UTC' })
    expect(t).toMatch(/14/)
    expect(t).toMatch(/15/)
  })

  it('round-trips the values the date inputs use', () => {
    expect(toLocalInput('2030-02-14T18:30:00')).toBe('2030-02-14T18:30')
    expect(toLocalInput(null)).toBe('')
    const iso = localInputToInstant('2030-02-10T09:15') as string
    expect(instantToLocalInput(iso)).toBe('2030-02-10T09:15')
    expect(localInputToInstant('')).toBeNull()
    expect(instantToLocalInput(null)).toBe('')
  })
})

describe('what the editor checks before asking the server', () => {
  it('needs a start time to publish, and nothing else', () => {
    expect(publishProblem(emptyContent())).toMatch(/date and time/)
    expect(publishProblem(content())).toBeNull()
  })

  it('catches an end before the start, half-filled lines and a map link that is not https', () => {
    expect(contentProblem(content({ ends_at: '2030-02-14T10:00' }))).toMatch(/end cannot be before/)
    expect(contentProblem(content({ schedule: [{ at: '2030-02-14T18:30', title: ' ', place: null }] }))).toMatch(/time and a title/)
    expect(contentProblem(content({ details: [{ label: 'Parking', text: '' }] }))).toMatch(/label and a text/)
    expect(contentProblem(content({ maps_url: 'http://maps.google.com/x' }))).toMatch(/https/)
    expect(contentProblem(content())).toBeNull()
  })

  it('sends blank text as nothing, drops blank hosts and trims', () => {
    const t = tidyContent(content({ title: '  ', tagline: '', hosts: [' Asha ', '', '  '], venue_name: '  Grand Hall ', schedule: [{ at: '2030-02-14T18:30', title: ' Toast ', place: ' ' }] }))
    expect(t.title).toBeNull()
    expect(t.tagline).toBeNull()
    expect(t.hosts).toEqual(['Asha'])
    expect(t.venue_name).toBe('Grand Hall')
    expect(t.schedule[0]).toMatchObject({ title: 'Toast', place: null })
  })

  it('shows times in minutes whatever the server sends', () => {
    const n = normalizeContent(content({ starts_at: '2030-02-14T18:30:00', ends_at: null, schedule: [{ at: '2030-02-14T19:00:00', title: 'x', place: null }] }))
    expect(n.starts_at).toBe('2030-02-14T18:30')
    expect(n.schedule[0]!.at).toBe('2030-02-14T19:00')
  })
})

describe('words and share text', () => {
  it('writes the share and reminder text with the title, time, place and link', () => {
    const c = content()
    const m = inviteMessage('Asha and Rohan', c, 'https://x.test/i/abc')
    expect(m).toContain('Asha and Rohan')
    expect(m).toContain('Grand Hall')
    expect(m).toContain('https://x.test/i/abc')
    const r = reminderMessage('Asha and Rohan', c, 'https://x.test/i/abc')
    expect(r).toMatch(/reminder/i)
    expect(r).toContain('https://x.test/i/abc')
  })

  it('says how many places are left', () => {
    expect(spotsText({ spots_left: null })).toBeNull()
    expect(spotsText({ spots_left: 0 })).toBe('No places left')
    expect(spotsText({ spots_left: 1 })).toBe('Only 1 place left')
    expect(spotsText({ spots_left: 7 })).toBe('7 places left')
  })

  it('joins host names', () => {
    expect(joinNames([])).toBe('')
    expect(joinNames(['A'])).toBe('A')
    expect(joinNames(['A', 'B'])).toBe('A & B')
    expect(joinNames(['A', 'B', 'C'])).toBe('A, B & C')
  })

  it('has a line for every audit action the invitation writes', () => {
    const line = (action: string, details: Record<string, unknown> = {}) => describeActivity({ action, decision: 'allow', details })
    expect(line('invitation.publish')).toBe('Published the invitation')
    expect(line('invitation.settings', { changed: ['capacity', 'password_set'] })).toMatch(/capacity, password set/)
    expect(line('invitation.reply', { answer: 'yes' })).toMatch(/replied.*yes/)
    expect(line('invitation.reply_delete', { all: true, replies: 3 })).toMatch(/every reply.*3 replies/)
    expect(line('invitation.reply_delete')).toBe('Deleted a reply to the invitation')
    expect(line('invitation.remind', { recipients: 1 })).toMatch(/1 guest/)
    expect(line('invitation.export', { rows: 4 })).toMatch(/4 rows/)
    expect(line('invitation.replace_link')).toBe('Replaced the invitation link')
  })
})

describe('what this browser remembers', () => {
  it('keeps the edit token per link, never under the link itself', () => {
    expect(keyFor('a.b')).toBe(keyFor('a.b'))
    expect(keyFor('a.b')).not.toBe(keyFor('a.c'))
    remembered.setEdit('tok.1', 'EDIT')
    expect(remembered.edit('tok.1')).toBe('EDIT')
    expect(remembered.edit('tok.2')).toBeNull()
    expect(Object.keys(localStorage).some((k) => k.includes('tok.1'))).toBe(false)
    remembered.setEdit('tok.1', null)
    expect(remembered.edit('tok.1')).toBeNull()
    remembered.setPass('tok.1', 'PASS')
    expect(sessionStorage.length).toBe(1)
    expect(localStorage.getItem(`iv.pass.${keyFor('tok.1')}`)).toBeNull() // the pass is for this tab only
  })

  it('still works when the browser refuses storage', () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('denied')
    })
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('denied')
    })
    expect(remembered.edit('x')).toBeNull()
    expect(() => remembered.setEdit('x', 'y')).not.toThrow()
    vi.restoreAllMocks()
  })
})

// ---------------------------------------------------------------------------------------------
// templates: every colour pair that carries text must be readable
// ---------------------------------------------------------------------------------------------
describe('the four templates are readable in light and dark', () => {
  it('offers wedding, celebration, corporate and conference', () => {
    expect(TEMPLATES.map((t) => t.id)).toEqual(['wedding', 'celebration', 'corporate', 'conference'])
  })

  for (const t of TEMPLATES)
    for (const mode of ['light', 'dark'] as const)
      it(`${t.id} ${mode}: text, muted text, buttons and the display accent pass`, () => {
        const p = t[mode]
        for (const bg of [p.paper, p.surface, p.soft]) {
          expect(contrastRatio(p.ink, bg), `ink on ${bg}`).toBeGreaterThanOrEqual(7)
          expect(contrastRatio(p.muted, bg), `muted on ${bg}`).toBeGreaterThanOrEqual(4.5)
        }
        expect(contrastRatio('#ffffff', p.accent), 'white on accent').toBeGreaterThanOrEqual(4.5)
        expect(contrastRatio('#ffffff', p.accentStrong), 'white on accent (hover)').toBeGreaterThanOrEqual(4.5)
        expect(contrastRatio(p.accent, p.paper), 'accent as large text or a rule').toBeGreaterThanOrEqual(3)
        expect(contrastRatio(p.accent, p.surface), 'accent icon on a card').toBeGreaterThanOrEqual(3)
      })

  it('the hero text is white on a dark overlay and on the darker accent', () => {
    for (const t of TEMPLATES) for (const mode of ['light', 'dark'] as const) expect(contrastRatio('#ffffff', t[mode].accentStrong)).toBeGreaterThanOrEqual(4.5)
    // over a photo: white on the gradient's lightest point (28 % black) is not enough alone; the text sits where it is 50-82 % black
    expect(contrastRatio('#ffffff', '#808080')).toBeGreaterThanOrEqual(3.5)
  })

  it('a host’s own accent is darkened until white text on it is readable', () => {
    for (const accent of ['#ffd54f', '#7fffd4', '#ffffff', '#33ff33']) {
      const { style } = invitationStyle({ ...content(), accent })
      const bg = (style as Record<string, string>)['--iv-accent']!
      expect(contrastRatio('#ffffff', bg), accent).toBeGreaterThanOrEqual(4.5)
    }
    expect(accentVars('not a colour')).toEqual({})
  })

  it('a conference starts dark, the others light, and "template default" follows that', () => {
    expect(resolveMode({ template: 'conference', mode: 'theme' })).toBe('dark')
    expect(resolveMode({ template: 'wedding', mode: 'theme' })).toBe('light')
    expect(resolveMode({ template: 'conference', mode: 'light' })).toBe('light')
    expect(resolveHeading({ template: 'wedding', heading_font: 'theme' })).toBe('cormorant')
    expect(resolveHeading({ template: 'wedding', heading_font: 'oswald' })).toBe('oswald')
  })
})

// ---------------------------------------------------------------------------------------------
// the page itself
// ---------------------------------------------------------------------------------------------
describe('the invitation view', () => {
  const photo = (id: string) => `/p/${id}`
  const render = (c: PublicInvitationContent, extra = {}) =>
    renderApp(
      <InvitationView content={c} photoSrc={photo} {...extra}>
        <p>RSVP goes here</p>
      </InvitationView>,
    )

  it('shows the title, hosts, time, place, message, schedule, notes and the RSVP slot', () => {
    render(published())
    expect(screen.getByRole('heading', { level: 1, name: 'Asha and Rohan' })).toBeInTheDocument()
    expect(screen.getByText('Two families, one evening')).toBeInTheDocument()
    expect(screen.getByText('Hosted by Asha & Rohan')).toBeInTheDocument()
    expect(screen.getByText('Grand Hall')).toBeInTheDocument()
    expect(screen.getByText('1 Main Road, Pune')).toBeInTheDocument()
    expect(screen.getByText(/Times are local time at the venue \(Asia\/Kolkata\)/)).toBeInTheDocument()
    expect(screen.getByText('Join us for the wedding.')).toBeInTheDocument()
    expect(screen.getByText('Dinner follows.')).toBeInTheDocument()
    expect(screen.getByText('Welcome drinks')).toBeInTheDocument()
    expect(screen.getByText('Dress code')).toBeInTheDocument()
    expect(screen.getByText('Festive')).toBeInTheDocument()
    expect(screen.getByText('RSVP goes here')).toBeInTheDocument()
    expect(screen.getByText(/Invitation made with/)).toBeInTheDocument()
  })

  it('opens the map in a new tab without handing over the page, and only for an https link', () => {
    const { unmount } = render(published())
    const link = screen.getByRole('link', { name: /Open in maps/ })
    expect(link).toHaveAttribute('href', 'https://maps.app.goo.gl/abc123')
    expect(link).toHaveAttribute('target', '_blank')
    expect(link.getAttribute('rel')).toContain('noopener')
    expect(link.getAttribute('rel')).toContain('noreferrer')
    unmount()
    render(published({ maps_url: 'javascript:alert(1)' }))
    expect(screen.queryByRole('link', { name: /Open in maps/ })).toBeNull()
  })

  it('shows what the hosts typed as text, never as markup', () => {
    render(published({ title: '<img src=x onerror=alert(1)>', message: '<script>alert(1)</script>\n<b>bold</b>' }))
    expect(screen.getByRole('heading', { level: 1 }).textContent).toBe('<img src=x onerror=alert(1)>')
    expect(document.querySelector('script')).toBeNull()
    expect(document.querySelector('b')).toBeNull()
    expect(screen.getByText('<b>bold</b>')).toBeInTheDocument()
  })

  it('uses one cover layout class and the template name on the root', () => {
    for (const [layout, cls] of [['full', 'iv-hero-full'], ['split', 'iv-hero-split'], ['minimal', 'iv-hero-minimal']] as const) {
      const { container, unmount } = render(published({ cover_layout: layout, cover_asset_id: 'c1', template: 'conference' }))
      expect(container.querySelector(`.${cls}`)).not.toBeNull()
      expect(container.querySelector('[data-template="conference"]')).not.toBeNull()
      expect(container.querySelector('[data-mode="dark"]')).not.toBeNull()
      unmount()
    }
  })

  it('draws the cover and the chosen photos from the link, with no cover on the minimal layout', () => {
    const { container, unmount } = render(published({ cover_asset_id: 'c1', photo_ids: ['p1', 'p2'] }))
    const srcs = [...container.querySelectorAll('img')].map((i) => i.getAttribute('src'))
    expect(srcs).toEqual(['/p/c1', '/p/p1', '/p/p2'])
    expect(screen.getByAltText('Photo 2 chosen by the hosts')).toBeInTheDocument()
    unmount()
    const m = render(published({ cover_layout: 'minimal', cover_asset_id: 'c1' }))
    expect(m.container.querySelector('.iv-cover')).toBeNull()
  })

  it('is not the main heading when it is only a preview', () => {
    render(published(), { preview: true })
    expect(screen.queryByRole('heading', { level: 1 })).toBeNull()
    expect(screen.getByRole('heading', { level: 2, name: 'Asha and Rohan' })).toBeInTheDocument()
  })

  it('says "date to be announced" when there is no start time and hides the schedule when empty', () => {
    render(published({ starts_at: null, ends_at: null, schedule: [], details: [] }))
    expect(screen.getByText('Date to be announced')).toBeInTheDocument()
    expect(screen.queryByText('Schedule')).toBeNull()
    expect(screen.queryByText('Good to know')).toBeNull()
  })
})

// ---------------------------------------------------------------------------------------------
// the guest's page: open, reply, change, withdraw
// ---------------------------------------------------------------------------------------------
describe('a guest opens the invitation link', () => {
  it('shows the invitation and the reply form, and sets the page title', async () => {
    mockFetch({ 'GET /api/invite/tok.123': { body: pub() } })
    guestPage()
    expect(await screen.findByRole('heading', { level: 1, name: 'Asha and Rohan' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Will you come?' })).toBeInTheDocument()
    expect(document.title).toBe('Asha and Rohan')
    expect(screen.getByRole('button', { name: 'Add to calendar' })).toBeInTheDocument()
  })

  it('answers the same way for a link that is wrong, replaced or switched off', async () => {
    mockFetch({ 'GET /api/invite/tok.123': { status: 404, body: { detail: 'This invitation is not available' } } })
    guestPage()
    expect(await screen.findByRole('heading', { name: 'This invitation is not available' })).toBeInTheDocument()
    expect(screen.getByText(/replaced or switched off/)).toBeInTheDocument()
  })

  it('asks the guest to wait when the server says too many requests', async () => {
    mockFetch({ 'GET /api/invite/tok.123': { status: 429, body: { detail: 'Too many requests' } } })
    guestPage()
    expect(await screen.findByRole('heading', { name: 'Please wait a moment' })).toBeInTheDocument()
  })

  it('sends a yes with the number of people and keeps the edit token on this device only', async () => {
    const m = mockFetch({
      'GET /api/invite/tok.123': { body: pub() },
      'POST /api/invite/tok.123/rsvp': () => ({
        status: 201,
        body: { edit_token: 'EDIT1', reply: { name: 'Meera', attending: 'yes', guests: 2, note: null, email_hint: null, email_state: 'none' }, email: 'none' },
      }),
      'GET /api/invite/tok.123/reply': { body: { name: 'Meera', attending: 'yes', guests: 2, note: null, email_hint: null, email_state: 'none' } },
    })
    const user = userEvent.setup()
    guestPage()
    await screen.findByRole('heading', { name: 'Will you come?' })
    await user.type(screen.getByLabelText('Your name'), '  Meera ')
    await user.click(screen.getByLabelText('Yes, I’ll be there'))
    await user.click(screen.getByRole('button', { name: 'One person more' }))
    await user.click(screen.getByRole('button', { name: 'Send my reply' }))
    expect(await screen.findByText('You are on the list')).toBeInTheDocument()
    const post = m.calls.find((c) => c.key === 'POST /api/invite/tok.123/rsvp')!
    expect(JSON.parse(String(post.body))).toEqual({ name: 'Meera', attending: 'yes', guests: 2, note: null, email: null, email_consent: false, companions: [] })
    expect(remembered.edit('tok.123')).toBe('EDIT1')
    expect(screen.getByTestId('reply-summary')).toHaveTextContent('Meera: Yes · 2 people')
    // the edit token travels in a header, never in an address
    expect(m.calls.filter((c) => c.key.includes('EDIT1'))).toEqual([])
    const own = m.calls.find((c) => c.key === 'GET /api/invite/tok.123/reply')!
    expect(own.headers['X-Rsvp-Edit']).toBe('EDIT1')
  })

  it('asks for a name and an answer before sending anything', async () => {
    const m = mockFetch({ 'GET /api/invite/tok.123': { body: pub() } })
    const user = userEvent.setup()
    guestPage()
    await screen.findByRole('heading', { name: 'Will you come?' })
    await user.click(screen.getByRole('button', { name: 'Send my reply' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Please type your name.')
    await user.type(screen.getByLabelText('Your name'), 'Meera')
    await user.click(screen.getByRole('button', { name: 'Send my reply' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Please choose Yes, Maybe or No.')
    expect(m.calls.some((c) => c.key.startsWith('POST'))).toBe(false)
  })

  it('sends a no with no people and hides the counter', async () => {
    const m = mockFetch({
      'GET /api/invite/tok.123': { body: pub() },
      'POST /api/invite/tok.123/rsvp': { status: 201, body: { edit_token: 'E', reply: { name: 'Meera', attending: 'no', guests: 0, note: 'Away', email_hint: null, email_state: 'none' }, email: 'none' } },
      'GET /api/invite/tok.123/reply': { body: { name: 'Meera', attending: 'no', guests: 0, note: 'Away', email_hint: null, email_state: 'none' } },
    })
    const user = userEvent.setup()
    guestPage()
    await screen.findByRole('heading', { name: 'Will you come?' })
    await user.type(screen.getByLabelText('Your name'), 'Meera')
    await user.click(screen.getByLabelText('Sorry, I can’t make it'))
    expect(screen.queryByRole('button', { name: 'One person more' })).toBeNull()
    await user.type(screen.getByLabelText(/A note for the hosts/), 'Away')
    await user.click(screen.getByRole('button', { name: 'Send my reply' }))
    expect(await screen.findByText('Thank you for letting us know')).toBeInTheDocument()
    const body = JSON.parse(String(m.calls.find((c) => c.key.startsWith('POST'))!.body))
    expect(body).toMatchObject({ attending: 'no', guests: 0, note: 'Away' })
  })

  it('explains a full event and an event that is not full yet but short of places', async () => {
    mockFetch({
      'GET /api/invite/tok.123': { body: pub({ rsvp: { open: true, reason: null, deadline_at: null, max_guests: 4, spots_left: 2 } }) },
      'POST /api/invite/tok.123/rsvp': { status: 409, body: { detail: { code: 'full', message: 'Not enough places', left: 2 } } },
    })
    const user = userEvent.setup()
    guestPage()
    await screen.findByText('2 places left')
    await user.type(screen.getByLabelText('Your name'), 'Meera')
    await user.click(screen.getByLabelText('Yes, I’ll be there'))
    await user.click(screen.getByRole('button', { name: 'Send my reply' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Only 2 places are left. Please lower the number of people.')
  })

  for (const [reason, words] of [
    ['deadline_passed', 'The deadline for replies has passed.'],
    ['event_over', 'This event is over.'],
    ['full', 'This event is full: there are no places left.'],
  ] as const)
    it(`shows "${reason}" instead of the form`, async () => {
      mockFetch({ 'GET /api/invite/tok.123': { body: pub({ rsvp: { open: false, reason, deadline_at: null, max_guests: 4, spots_left: 0 } }) } })
      guestPage()
      expect(await screen.findByText(words)).toBeInTheDocument()
      expect(screen.queryByLabelText('Your name')).toBeNull()
    })

  it('shows no reply card at all when the hosts are not collecting replies', async () => {
    mockFetch({ 'GET /api/invite/tok.123': { body: pub({ rsvp: { open: false, reason: 'disabled', deadline_at: null, max_guests: 4, spots_left: null } }) } })
    guestPage()
    await screen.findByRole('heading', { level: 1, name: 'Asha and Rohan' })
    expect(screen.queryByLabelText('Your name')).toBeNull()
    expect(screen.queryByText('RSVP')).toBeNull()
  })

  it('offers an e-mail box only when the server can send mail, and asks for the tick', async () => {
    const m = mockFetch({
      'GET /api/invite/tok.123': { body: pub({ mail_available: true }) },
      'POST /api/invite/tok.123/rsvp': { status: 201, body: { edit_token: 'E', reply: { name: 'Meera', attending: 'yes', guests: 1, note: null, email_hint: 'm***@example.com', email_state: 'pending' }, email: 'check_your_inbox' } },
      'GET /api/invite/tok.123/reply': { body: { name: 'Meera', attending: 'yes', guests: 1, note: null, email_hint: 'm***@example.com', email_state: 'pending' } },
    })
    const user = userEvent.setup()
    guestPage()
    await screen.findByRole('heading', { name: 'Will you come?' })
    expect(screen.queryByLabelText('Your e-mail address')).toBeNull()
    await user.type(screen.getByLabelText('Your name'), 'Meera')
    await user.click(screen.getByLabelText('Yes, I’ll be there'))
    await user.click(screen.getByLabelText('E-mail me a confirmation and one reminder'))
    await user.click(screen.getByRole('button', { name: 'Send my reply' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Type the e-mail address, or untick the box.')
    await user.type(screen.getByLabelText('Your e-mail address'), 'meera@example.com')
    expect(screen.getByText(/deleted when you unsubscribe or withdraw, and 14 days after the event/)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Send my reply' }))
    expect(await screen.findByText(/We sent a message to m\*\*\*@example.com/)).toBeInTheDocument()
    expect(JSON.parse(String(m.calls.find((c) => c.key.startsWith('POST'))!.body))).toMatchObject({ email: 'meera@example.com', email_consent: true })
    // the page never shows the full address back
    expect(screen.queryByText('meera@example.com')).toBeNull()
  })

  it('offers no e-mail box when mail is not set up', async () => {
    mockFetch({ 'GET /api/invite/tok.123': { body: pub({ mail_available: false }) } })
    guestPage()
    await screen.findByRole('heading', { name: 'Will you come?' })
    expect(screen.queryByText(/E-mail me a confirmation/)).toBeNull()
  })

  it('shows a stored reply, changes it with the edit token and withdraws it', async () => {
    remembered.setEdit('tok.123', 'EDIT9')
    let current = { name: 'Meera', attending: 'yes', guests: 2, note: null as string | null, email_hint: null, email_state: 'none' }
    const m = mockFetch({
      'GET /api/invite/tok.123': { body: pub() },
      'GET /api/invite/tok.123/reply': () => ({ body: current }),
      'PUT /api/invite/tok.123/reply': ({ body }) => {
        const b = JSON.parse(String(body))
        current = { ...current, attending: b.attending, guests: b.guests, note: b.note }
        return { body: { edit_token: 'EDIT9', reply: current, email: 'none' } }
      },
      'DELETE /api/invite/tok.123/reply': { status: 204 },
    })
    const user = userEvent.setup()
    guestPage()
    expect(await screen.findByTestId('reply-summary')).toHaveTextContent('Meera: Yes · 2 people')
    await user.click(screen.getByRole('button', { name: 'Change my reply' }))
    expect(screen.getByLabelText('Your name')).toHaveValue('Meera')
    await user.click(screen.getByLabelText('Maybe'))
    await user.click(screen.getByRole('button', { name: 'Save my reply' }))
    await waitFor(() => expect(screen.getByTestId('reply-summary')).toHaveTextContent('Maybe'))
    const put = m.calls.find((c) => c.key === 'PUT /api/invite/tok.123/reply')!
    expect(put.headers['X-Rsvp-Edit']).toBe('EDIT9')
    expect(JSON.parse(String(put.body))).toMatchObject({ attending: 'maybe', remove_email: false })
    await user.click(screen.getByRole('button', { name: 'Withdraw my reply' }))
    expect(screen.getByRole('button', { name: 'Yes, withdraw it' })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Yes, withdraw it' }))
    expect(await screen.findByRole('heading', { name: 'Will you come?' })).toBeInTheDocument()
    expect(remembered.edit('tok.123')).toBeNull()
    expect(m.calls.find((c) => c.key === 'DELETE /api/invite/tok.123/reply')!.headers['X-Rsvp-Edit']).toBe('EDIT9')
  })

  it('opens the reply from the e-mail link (?e=), keeps the token and removes it from the address bar', async () => {
    const m = mockFetch({
      'GET /api/invite/tok.123': { body: pub() },
      'GET /api/invite/tok.123/reply': { body: { name: 'Meera', attending: 'maybe', guests: 1, note: null, email_hint: 'm***@example.com', email_state: 'active' } },
    })
    renderApp(
      <Routes>
        <Route path="i/:token" element={<><InvitationPage /><Where /></>} />
      </Routes>,
      '/i/tok.123?e=MAILEDIT',
    )
    expect(await screen.findByTestId('reply-summary')).toHaveTextContent('Meera: Maybe')
    expect(m.calls.find((c) => c.key === 'GET /api/invite/tok.123/reply')!.headers['X-Rsvp-Edit']).toBe('MAILEDIT')
    expect(remembered.edit('tok.123')).toBe('MAILEDIT')
    await waitFor(() => expect(screen.getByTestId('where')).toHaveTextContent('/i/tok.123'))
    expect(screen.getByTestId('where')).not.toHaveTextContent('MAILEDIT')
  })

  it('forgets a stored reply that the hosts deleted and shows the form again', async () => {
    remembered.setEdit('tok.123', 'GONE')
    mockFetch({
      'GET /api/invite/tok.123': { body: pub() },
      'GET /api/invite/tok.123/reply': { status: 404, body: { detail: 'Reply not found' } },
    })
    guestPage()
    expect(await screen.findByRole('heading', { name: 'Will you come?' })).toBeInTheDocument()
    await waitFor(() => expect(remembered.edit('tok.123')).toBeNull())
  })

  it('lets a guest withdraw after the deadline but not change the reply', async () => {
    remembered.setEdit('tok.123', 'E')
    mockFetch({
      'GET /api/invite/tok.123': { body: pub({ rsvp: { open: false, reason: 'deadline_passed', deadline_at: null, max_guests: 4, spots_left: null } }) },
      'GET /api/invite/tok.123/reply': { body: { name: 'Meera', attending: 'yes', guests: 1, note: null, email_hint: null, email_state: 'none' } },
    })
    guestPage()
    expect(await screen.findByTestId('reply-summary')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Change my reply' })).toBeNull()
    expect(screen.getByRole('button', { name: 'Withdraw my reply' })).toBeInTheDocument()
    expect(screen.getByText(/deadline for replies has passed\. You can still withdraw/)).toBeInTheDocument()
  })

  it('downloads the calendar file with the pass header when there is a password', async () => {
    sessionStorage.setItem(`iv.pass.${keyFor('tok.123')}`, 'PASS1')
    const m = mockFetch({
      'GET /api/invite/tok.123': { body: pub() },
      'GET /api/invite/tok.123/calendar.ics': { body: {} },
    })
    const user = userEvent.setup()
    guestPage()
    await user.click(await screen.findByRole('button', { name: 'Add to calendar' }))
    await waitFor(() => expect(m.calls.some((c) => c.key === 'GET /api/invite/tok.123/calendar.ics')).toBe(true))
    expect(m.calls.find((c) => c.key === 'GET /api/invite/tok.123/calendar.ics')!.headers['X-Invite-Pass']).toBe('PASS1')
  })
})

describe('an invitation with a password', () => {
  it('shows only the password box, opens with the right one and keeps the pass for this tab', async () => {
    let unlocked = false
    const m = mockFetch({
      'GET /api/invite/tok.123': ({ headers }) => ({ body: headers['X-Invite-Pass'] === 'PASS1' ? ((unlocked = true), pub()) : { locked: true, title: null, content: null, version: null, rsvp: null, mail_available: false } }),
      'POST /api/invite/tok.123/unlock': ({ body }) => (JSON.parse(String(body)).password === 'secret' ? { body: { pass: 'PASS1' } } : { status: 403, body: { detail: 'That password is not right' } }),
    })
    const user = userEvent.setup()
    guestPage()
    expect(await screen.findByRole('heading', { name: 'This invitation has a password' })).toBeInTheDocument()
    expect(screen.queryByText('Asha and Rohan')).toBeNull() // nothing of the invitation before the password
    await user.type(screen.getByLabelText('Password'), 'wrong')
    await user.click(screen.getByRole('button', { name: 'Open the invitation' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('That password is not right.')
    await user.clear(screen.getByLabelText('Password'))
    await user.type(screen.getByLabelText('Password'), 'secret')
    await user.click(screen.getByRole('button', { name: 'Open the invitation' }))
    expect(await screen.findByRole('heading', { level: 1, name: 'Asha and Rohan' })).toBeInTheDocument()
    expect(unlocked).toBe(true)
    expect(sessionStorage.getItem(`iv.pass.${keyFor('tok.123')}`)).toBe('PASS1')
    expect(localStorage.length).toBe(0) // the pass is never kept beyond the tab
    expect(m.calls.filter((c) => c.key === 'GET /api/invite/tok.123').at(-1)!.headers['X-Invite-Pass']).toBe('PASS1')
  })

  it('forgets a pass the server no longer accepts and asks again', async () => {
    sessionStorage.setItem(`iv.pass.${keyFor('tok.123')}`, 'OLD')
    mockFetch({ 'GET /api/invite/tok.123': { body: { locked: true, title: null, content: null, version: null, rsvp: null, mail_available: false } } })
    guestPage()
    expect(await screen.findByRole('heading', { name: 'This invitation has a password' })).toBeInTheDocument()
    await waitFor(() => expect(sessionStorage.getItem(`iv.pass.${keyFor('tok.123')}`)).toBeNull())
  })

  it('says to wait after too many wrong tries', async () => {
    mockFetch({
      'GET /api/invite/tok.123': { body: { locked: true, title: null, content: null, version: null, rsvp: null, mail_available: false } },
      'POST /api/invite/tok.123/unlock': { status: 429, body: { detail: 'Too many attempts' } },
    })
    const user = userEvent.setup()
    guestPage()
    await user.type(await screen.findByLabelText('Password'), 'x')
    await user.click(screen.getByRole('button', { name: 'Open the invitation' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Too many tries')
  })
})

describe('the links in the e-mails are buttons, not automatic', () => {
  it('confirms only after the guest presses the button', async () => {
    const m = mockFetch({ 'POST /api/invite/mail/confirm': { body: { title: 'Asha and Rohan' } } })
    const user = userEvent.setup()
    renderApp(<Routes><Route path="i/mail/confirm" element={<InviteMailConfirm />} /></Routes>, '/i/mail/confirm?t=TOK')
    expect(m.calls).toHaveLength(0) // opening the link changes nothing
    await user.click(screen.getByRole('button', { name: 'Yes, remind me' }))
    expect(await screen.findByText('Reminder is on')).toBeInTheDocument()
    expect(JSON.parse(String(m.calls[0]!.body))).toEqual({ token: 'TOK' })
  })

  it('says an old confirmation link has expired', async () => {
    mockFetch({ 'POST /api/invite/mail/confirm': { status: 404, body: { detail: 'This link is not valid any more' } } })
    const user = userEvent.setup()
    renderApp(<Routes><Route path="i/mail/confirm" element={<InviteMailConfirm />} /></Routes>, '/i/mail/confirm?t=TOK')
    await user.click(screen.getByRole('button', { name: 'Yes, remind me' }))
    expect(await screen.findByRole('alert')).toHaveTextContent(/isn’t working any more/)
  })

  it('unsubscribes only after the guest presses the button', async () => {
    const m = mockFetch({ 'POST /api/invite/mail/unsubscribe': { status: 204 } })
    const user = userEvent.setup()
    renderApp(<Routes><Route path="i/mail/unsubscribe" element={<InviteMailUnsubscribe />} /></Routes>, '/i/mail/unsubscribe?t=TOK')
    expect(m.calls).toHaveLength(0)
    await user.click(screen.getByRole('button', { name: 'Unsubscribe' }))
    expect(await screen.findByText('You’re unsubscribed')).toBeInTheDocument()
    expect(screen.getByText(/Your reply itself is still with the hosts/)).toBeInTheDocument()
  })
})

// ---------------------------------------------------------------------------------------------
// the studio: edit, save, publish, share, rules
// ---------------------------------------------------------------------------------------------
describe('the invitation editor', () => {
  const routes = (over: Record<string, unknown> = {}) =>
    ({
      'GET /api/events/e1/invitation': { body: state() },
      'GET /api/events/e1/assets': { body: ASSETS },
      ...over,
    }) as never

  it('says a standalone gallery has no invitation', () => {
    mockFetch({})
    renderApp(asStudio(<EventInvitation />, GALLERY))
    expect(screen.getByText(/Invitations are for events/)).toBeInTheDocument()
  })

  it('shows the status, the draft in a preview and the totals', async () => {
    mockFetch(routes())
    renderApp(asStudio(<EventInvitation />))
    expect(await screen.findByText('Published')).toBeInTheDocument()
    expect(screen.getByRole('heading', { level: 2, name: 'Asha and Rohan' })).toBeInTheDocument() // the preview, not the page heading
    expect(screen.getByTestId('reply-totals')).toHaveTextContent('3 replies: 2 yes (5 people), 1 maybe, 0 no. 5 of 10 places left.')
    expect(screen.getByRole('link', { name: 'See the replies' })).toBeInTheDocument()
  })

  it('shows what is unpublished and what is switched off in words', async () => {
    mockFetch(routes({ 'GET /api/events/e1/invitation': { body: state({ status: 'changes' }) } }))
    renderApp(asStudio(<EventInvitation />))
    expect(await screen.findByText('Published, with unpublished changes')).toBeInTheDocument()
    expect(screen.getByText(/Guests still see the published version/)).toBeInTheDocument()
  })

  it('follows what is typed in the preview and saves the draft as tidy content', async () => {
    const m = mockFetch(
      routes({
        'PUT /api/events/e1/invitation/draft': ({ body }: { body: unknown }) => ({ body: state({ status: 'changes', draft: { ...JSON.parse(String(body)), starts_at: '2030-02-14T18:30:00' } }) }),
      }),
    )
    const user = userEvent.setup()
    renderApp(asStudio(<EventInvitation />))
    const title = await screen.findByLabelText('Title')
    expect(screen.getByRole('button', { name: 'Save draft' })).toBeDisabled() // nothing changed yet
    await user.clear(title)
    await user.type(title, 'Birthday bash')
    expect(screen.getByRole('heading', { level: 2, name: 'Birthday bash' })).toBeInTheDocument()
    expect(screen.getByText('Unsaved changes')).toBeInTheDocument()
    await user.clear(screen.getByLabelText('Line under the title'))
    await user.click(screen.getByRole('button', { name: 'Save draft' }))
    await waitFor(() => expect(m.calls.some((c) => c.key === 'PUT /api/events/e1/invitation/draft')).toBe(true))
    const sent = JSON.parse(String(m.calls.find((c) => c.key === 'PUT /api/events/e1/invitation/draft')!.body))
    expect(sent).toMatchObject({ title: 'Birthday bash', tagline: null, hosts: ['Asha', 'Rohan'], timezone: 'Asia/Kolkata', starts_at: '2030-02-14T18:30' })
  })

  it('will not publish without a start time and says why', async () => {
    mockFetch(routes({ 'GET /api/events/e1/invitation': { body: state({ status: 'draft', live: false, published: null, draft: content({ starts_at: null, ends_at: null, schedule: [] }) }) } }))
    renderApp(asStudio(<EventInvitation />))
    await screen.findByText('Draft, not published')
    expect(screen.getByRole('button', { name: 'Publish…' })).toBeDisabled()
    expect(screen.getByText('Give the date and time before publishing.')).toBeInTheDocument()
  })

  it('publishes after a confirmation, saving unsaved changes first', async () => {
    const m = mockFetch(
      routes({
        'PUT /api/events/e1/invitation/draft': { body: state({ status: 'changes' }) },
        'POST /api/events/e1/invitation/publish': { body: state() },
      }),
    )
    const user = userEvent.setup()
    renderApp(asStudio(<EventInvitation />))
    const title = await screen.findByLabelText('Title')
    await user.type(title, '!')
    await user.click(screen.getByRole('button', { name: 'Publish changes…' }))
    const dialog = within(screen.getByRole('dialog'))
    expect(dialog.getByText(/your unsaved changes are saved first/)).toBeInTheDocument()
    await user.click(dialog.getByRole('button', { name: 'Publish' }))
    await waitFor(() => expect(m.calls.some((c) => c.key === 'POST /api/events/e1/invitation/publish')).toBe(true))
    const keys = m.calls.map((c) => c.key).filter((k) => k.startsWith('PUT') || k.startsWith('POST'))
    expect(keys).toEqual(['PUT /api/events/e1/invitation/draft', 'POST /api/events/e1/invitation/publish'])
  })

  it('switches the link off only after a confirmation', async () => {
    const m = mockFetch(routes({ 'POST /api/events/e1/invitation/unpublish': { body: state({ status: 'unpublished', live: false }) } }))
    const user = userEvent.setup()
    renderApp(asStudio(<EventInvitation />))
    await user.click(await screen.findByRole('button', { name: 'Switch the link off…' }))
    expect(m.calls.some((c) => c.key.startsWith('POST'))).toBe(false)
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Switch it off' }))
    await waitFor(() => expect(m.calls.some((c) => c.key === 'POST /api/events/e1/invitation/unpublish')).toBe(true))
  })

  it('stops a half-filled schedule line from being saved', async () => {
    mockFetch(routes())
    const user = userEvent.setup()
    renderApp(asStudio(<EventInvitation />))
    await user.click(await screen.findByRole('button', { name: 'Add a schedule line' }))
    expect(screen.getByRole('button', { name: 'Save draft' })).toBeDisabled()
    expect(screen.getByText('Each schedule line needs a time and a title.')).toBeInTheDocument()
  })

  it('lets the studio choose up to six photos and a cover', async () => {
    mockFetch(routes())
    const user = userEvent.setup()
    renderApp(asStudio(<EventInvitation />))
    await screen.findByText('Photos on the page (0 of 6)')
    await user.click(screen.getByRole('button', { name: 'Photo 1 on the page' }))
    await user.click(screen.getByRole('button', { name: 'Photo 2 on the page' }))
    expect(screen.getByText('Photos on the page (2 of 6)')).toBeInTheDocument()
    await user.click(screen.getByRole('radio', { name: 'Use photo 3 as the cover' }))
    expect(screen.getByRole('radio', { name: 'Use photo 3 as the cover' })).toHaveAttribute('aria-checked', 'true')
    // the preview draws the studio's own authorised photo addresses
    const srcs = [...document.querySelectorAll('.iv-root img')].map((i) => i.getAttribute('src'))
    expect(srcs).toContain('/api/assets/a3/preview')
    expect(srcs).toContain('/api/assets/a1/thumb')
  })

  it('is read-only for someone who may only look, with no link and no way to publish', async () => {
    mockFetch(routes({ 'GET /api/events/e1/invitation': { body: state({ can_manage: false, link_path: null }) } }))
    renderApp(asStudio(<EventInvitation />, READ_ONLY))
    expect(await screen.findByText(/only the studio team and the organizer can change it/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Save draft/ })).toBeNull()
    expect(screen.queryByRole('button', { name: /Publish/ })).toBeNull()
    expect(screen.queryByText('Share the invitation')).toBeNull()
    expect(screen.queryByRole('button', { name: 'Save reply rules' })).toBeNull()
    expect(screen.getByLabelText('Title').closest('fieldset')).toBeDisabled()
  })
})

describe('sharing the invitation', () => {
  const base = { 'GET /api/events/e1/assets': { body: ASSETS } }
  it('shows the link, share buttons and says it is separate from the gallery', async () => {
    mockFetch({ ...base, 'GET /api/events/e1/invitation': { body: state() } } as never)
    renderApp(asStudio(<EventInvitation />))
    expect(await screen.findByTestId('invite-url')).toHaveTextContent(`${window.location.origin}/i/TOKEN.abc`)
    expect(screen.getByText('Link is on')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'WhatsApp' }).getAttribute('href')).toContain('wa.me');
    expect(decodeURIComponent(screen.getByRole('link', { name: 'WhatsApp' }).getAttribute('href') ?? '')).toContain('You are invited to Asha and Rohan')
    expect(screen.getByRole('link', { name: 'E-mail' }).getAttribute('href')).toContain('mailto:')
    expect(screen.getAllByText(/opening it never shows a photo of the event/).length).toBeGreaterThan(0)
    expect(screen.getByRole('link', { name: 'Open as a guest' })).toHaveAttribute('href', '/i/TOKEN.abc')
  })

  it('says nobody can see a link that is off, and shows a password badge when there is one', async () => {
    mockFetch({ ...base, 'GET /api/events/e1/invitation': { body: state({ live: false, status: 'unpublished', rules: { ...state().rules, has_password: true } }) } } as never)
    renderApp(asStudio(<EventInvitation />))
    expect(await screen.findByText('Link is off')).toBeInTheDocument()
    expect(screen.getByText('Password')).toBeInTheDocument()
    expect(screen.getByText(/Nobody can see anything at this link until you publish/)).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Open as a guest' })).toBeNull()
  })

  it('replaces the link only after a warning that the old one stops working', async () => {
    const m = mockFetch({ ...base, 'GET /api/events/e1/invitation': { body: state() }, 'POST /api/events/e1/invitation/replace-link': { body: state({ link_path: '/i/NEW.xyz' }) } } as never)
    const user = userEvent.setup()
    renderApp(asStudio(<EventInvitation />))
    await user.click(await screen.findByRole('button', { name: 'Replace the link…' }))
    const dialog = within(screen.getByRole('dialog'))
    expect(dialog.getByText(/old link stops working straight away, and so does every QR code/)).toBeInTheDocument()
    expect(m.calls.some((c) => c.key.startsWith('POST'))).toBe(false)
    await user.click(dialog.getByRole('button', { name: 'Replace the link' }))
    await waitFor(() => expect(m.calls.some((c) => c.key === 'POST /api/events/e1/invitation/replace-link')).toBe(true))
  })

  it('opens the QR studio for the invitation, with its own headline', async () => {
    mockFetch({ ...base, 'GET /api/events/e1/invitation': { body: state() }, 'GET /api/workspace/profile': { body: {} } } as never)
    const user = userEvent.setup()
    renderApp(asStudio(<EventInvitation />))
    await user.click(await screen.findByRole('button', { name: 'QR code and card' }))
    const dialog = within(await screen.findByRole('dialog'))
    expect(dialog.getByText('QR code and card for the invitation')).toBeInTheDocument()
    expect(dialog.getByLabelText('Headline')).toHaveValue('Scan to open the invitation')
    expect(dialog.getByText(/read the invitation and reply to it/)).toBeInTheDocument()
  })
})

describe('the reply rules', () => {
  const setup = (over: Partial<InvitationState> = {}, extra: Record<string, unknown> = {}) =>
    mockFetch({ 'GET /api/events/e1/invitation': { body: state(over) }, 'GET /api/events/e1/assets': { body: ASSETS }, ...extra } as never)

  it('sends only what changed', async () => {
    const m = setup({}, { 'PATCH /api/events/e1/invitation/settings': { body: state({ rules: { ...state().rules, capacity_total: 50 } }) } })
    const user = userEvent.setup()
    renderApp(asStudio(<EventInvitation />))
    const places = await screen.findByLabelText('Places')
    await user.clear(places)
    await user.type(places, '50')
    await user.click(screen.getByRole('button', { name: 'Save reply rules' }))
    await waitFor(() => expect(m.calls.some((c) => c.key.startsWith('PATCH'))).toBe(true))
    expect(JSON.parse(String(m.calls.find((c) => c.key.startsWith('PATCH'))!.body))).toEqual({ capacity_total: 50 })
  })

  it('clears the limit and the deadline with null, and turns replies off', async () => {
    const m = setup({ rules: { ...state().rules, rsvp_deadline_at: '2030-02-10T09:15:00Z' } }, { 'PATCH /api/events/e1/invitation/settings': { body: state() } })
    const user = userEvent.setup()
    renderApp(asStudio(<EventInvitation />))
    await user.clear(await screen.findByLabelText('Places'))
    fireEvent.change(screen.getByLabelText('Reply by'), { target: { value: '' } })
    await user.click(screen.getByLabelText(/Collect replies/))
    await user.click(screen.getByRole('button', { name: 'Save reply rules' }))
    await waitFor(() => expect(m.calls.some((c) => c.key.startsWith('PATCH'))).toBe(true))
    expect(JSON.parse(String(m.calls.find((c) => c.key.startsWith('PATCH'))!.body))).toEqual({ rsvp_enabled: false, rsvp_deadline_at: null, capacity_total: null })
  })

  it('checks the places and the password before asking the server', async () => {
    const m = setup()
    const user = userEvent.setup()
    renderApp(asStudio(<EventInvitation />))
    const places = await screen.findByLabelText('Places')
    await user.clear(places)
    await user.type(places, '0')
    await user.click(screen.getByRole('button', { name: 'Save reply rules' }))
    expect(await screen.findByText(/whole number from 1 to 5000/)).toBeInTheDocument()
    await user.clear(places)
    await user.type(places, '10')
    await user.type(screen.getByLabelText('Password (optional)'), 'abc')
    await user.click(screen.getByRole('button', { name: 'Save reply rules' }))
    expect(await screen.findByText('A password needs at least 4 characters.')).toBeInTheDocument()
    expect(m.calls.some((c) => c.key.startsWith('PATCH'))).toBe(false)
  })

  it('sets and removes the password, and never shows it back', async () => {
    let now = state()
    const m = mockFetch({
      'GET /api/events/e1/invitation': () => ({ body: now }),
      'GET /api/events/e1/assets': { body: ASSETS },
      'PATCH /api/events/e1/invitation/settings': () => ({ body: (now = state({ rules: { ...state().rules, has_password: true } })) }),
    } as never)
    const user = userEvent.setup()
    renderApp(asStudio(<EventInvitation />))
    await user.type(await screen.findByLabelText('Password (optional)'), 'hunter22')
    await user.click(screen.getByRole('button', { name: 'Save reply rules' }))
    await waitFor(() => expect(m.calls.some((c) => c.key.startsWith('PATCH'))).toBe(true))
    expect(JSON.parse(String(m.calls.find((c) => c.key.startsWith('PATCH'))!.body))).toEqual({ password: 'hunter22' })
    expect(await screen.findByLabelText('New password')).toHaveValue('') // the box is empty again
    expect(screen.getByText(/A password is set/)).toBeInTheDocument()
  })

  it('says honestly when e-mail is not set up', async () => {
    setup({ mail_configured: false })
    renderApp(asStudio(<EventInvitation />))
    expect(await screen.findByText(/E-mail is not set up on this server yet, so guests are not offered an e-mail box/)).toBeInTheDocument()
  })
})

// ---------------------------------------------------------------------------------------------
// the replies page
// ---------------------------------------------------------------------------------------------
describe('the replies page', () => {
  const page = (items: RsvpReply[] = [reply(), reply({ id: 'r2', name: 'Dev Patel', attending: 'maybe', guests: 1, note: null, email: null, email_state: 'none' })]) => ({ body: { total: items.length, items, totals: TOTALS } })
  const setup = (over: Partial<InvitationState> = {}, extra: Record<string, unknown> = {}) =>
    mockFetch({ 'GET /api/events/e1/invitation': { body: state(over) }, 'GET /api/events/e1/invitation/replies': page(), ...extra } as never)

  it('shows the totals and every reply, with the e-mail state and address for those who may manage', async () => {
    setup()
    renderApp(asStudio(<EventReplies />))
    expect(await screen.findByText('Meera Shah')).toBeInTheDocument()
    expect(screen.getByText('Dev Patel')).toBeInTheDocument()
    expect(screen.getByText('Confirmed')).toBeInTheDocument()
    expect(screen.getByText('meera@example.com')).toBeInTheDocument()
    expect(screen.getByLabelText('Totals')).toHaveTextContent('Places left')
    expect(screen.getByRole('link', { name: 'Export CSV' })).toHaveAttribute('href', '/api/events/e1/invitation/replies/export.csv')
  })

  it('asks the server for the filter and the search', async () => {
    const m = setup()
    const user = userEvent.setup()
    renderApp(asStudio(<EventReplies />))
    await screen.findByText('Meera Shah')
    await user.selectOptions(screen.getByLabelText('Show'), 'maybe')
    await waitFor(() => expect(m.fn.mock.calls.some((c) => String(c[0]).includes('attending=maybe'))).toBe(true))
    await user.type(screen.getByLabelText('Search by name'), 'dev')
    await waitFor(() => expect(m.fn.mock.calls.some((c) => String(c[0]).includes('q=dev'))).toBe(true))
  })

  it('deletes one reply only after a confirmation', async () => {
    const m = setup({}, { 'DELETE /api/events/e1/invitation/replies/r1': { status: 204 } })
    const user = userEvent.setup()
    renderApp(asStudio(<EventReplies />))
    await user.click(await screen.findByRole('button', { name: 'Delete the reply from Meera Shah' }))
    expect(m.calls.some((c) => c.key.startsWith('DELETE'))).toBe(false)
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Delete' }))
    await waitFor(() => expect(m.calls.some((c) => c.key === 'DELETE /api/events/e1/invitation/replies/r1')).toBe(true))
  })

  it('deletes every reply only after a warning', async () => {
    const m = setup({}, { 'DELETE /api/events/e1/invitation/replies': { status: 204 } })
    const user = userEvent.setup()
    renderApp(asStudio(<EventReplies />))
    await user.click(await screen.findByRole('button', { name: 'Delete all…' }))
    const dialog = within(screen.getByRole('dialog'))
    expect(dialog.getByText(/All 3 replies, with their notes and e-mail addresses, are deleted/)).toBeInTheDocument()
    await user.click(dialog.getByRole('button', { name: 'Delete all replies' }))
    await waitFor(() => expect(m.calls.some((c) => c.key === 'DELETE /api/events/e1/invitation/replies')).toBe(true))
  })

  it('sends a reminder now to the confirmed guests', async () => {
    const m = setup({}, { 'POST /api/events/e1/invitation/remind': { body: { queued: 2 } } })
    const user = userEvent.setup()
    renderApp(asStudio(<EventReplies />))
    await user.click(await screen.findByRole('button', { name: 'Send a reminder now (2)' }))
    // nothing is mailed until it is confirmed
    const dialog = within(screen.getByRole('dialog'))
    expect(dialog.getByText(/2 guests who said Yes or Maybe and confirmed their address get an e-mail now/)).toBeInTheDocument()
    expect(m.calls.some((c) => c.key === 'POST /api/events/e1/invitation/remind')).toBe(false)
    await user.click(dialog.getByRole('button', { name: 'Send reminder' }))
    await waitFor(() => expect(m.calls.some((c) => c.key === 'POST /api/events/e1/invitation/remind')).toBe(true))
    expect(await screen.findByText('2 reminders are on their way.')).toBeInTheDocument()
  })

  for (const [reason, words] of [
    ['email_not_configured', /E-mail is not set up on this server yet, so nothing can be sent/],
    ['nobody', /Nobody has confirmed an e-mail address for reminders yet/],
    ['too_soon', /A reminder was sent a little while ago/],
    ['event_over', /The event is over/],
    ['not_live', /Publish the invitation first/],
  ] as const)
    it(`disables the reminder with a plain reason: ${reason}`, async () => {
      setup({ remind: { ok: false, reason, recipients: 0, next_at: reason === 'too_soon' ? '2030-02-12T10:00:00Z' : null } })
      renderApp(asStudio(<EventReplies />))
      expect(await screen.findByTestId('remind-reason')).toHaveTextContent(words)
      expect(screen.getByRole('button', { name: /Send a reminder now/ })).toBeDisabled()
    })

  it('offers a copyable WhatsApp reminder text that always works, even without mail', async () => {
    setup({ mail_configured: false, remind: { ok: false, reason: 'email_not_configured', recipients: 0, next_at: null } })
    renderApp(asStudio(<EventReplies />))
    const text = await screen.findByTestId('reminder-text')
    expect(text).toHaveTextContent('A reminder: Asha and Rohan')
    expect(text).toHaveTextContent(`${window.location.origin}/i/TOKEN.abc`)
    expect(screen.getByRole('link', { name: 'Open WhatsApp' }).getAttribute('href')).toContain('wa.me')
  })

  it('shows a collaborator the replies without addresses, export, delete or reminders', async () => {
    mockFetch({
      'GET /api/events/e1/invitation': { body: state({ can_manage: false, link_path: null }) },
      'GET /api/events/e1/invitation/replies': page([reply({ email: null })]),
    } as never)
    renderApp(asStudio(<EventReplies />, READ_ONLY))
    expect(await screen.findByText('Meera Shah')).toBeInTheDocument()
    expect(screen.queryByText('meera@example.com')).toBeNull()
    expect(screen.queryByRole('link', { name: 'Export CSV' })).toBeNull()
    expect(screen.queryByRole('button', { name: /Delete/ })).toBeNull()
    expect(screen.queryByRole('button', { name: /Send a reminder now/ })).toBeNull()
    expect(screen.getByText(/Only the studio team and the organizer can send reminders/)).toBeInTheDocument()
  })

  it('says when nobody has replied yet, and when a filter matches nobody', async () => {
    setup({ live: true }, { 'GET /api/events/e1/invitation/replies': { body: { total: 0, items: [], totals: { ...TOTALS, replies: 0 } } } })
    const user = userEvent.setup()
    renderApp(asStudio(<EventReplies />))
    expect(await screen.findByText('No replies yet')).toBeInTheDocument()
    await user.selectOptions(screen.getByLabelText('Show'), 'no')
    expect(await screen.findByText('No replies match')).toBeInTheDocument()
  })

  it('tells the studio how long addresses are kept', async () => {
    setup()
    renderApp(asStudio(<EventReplies />))
    expect(await screen.findByText(/deleted automatically 14 days after the event/)).toBeInTheDocument()
  })
})

// ---------------------------------------------------------------------------------------------
// the tab
// ---------------------------------------------------------------------------------------------
describe('the Invitation tab in the event workspace', () => {
  const layout = (ev: EventItem) => {
    mockFetch({ 'GET /api/events/e1': { body: ev }, 'GET /api/events/e1/assets': { body: { total: 0, items: [] } }, 'GET /api/events/e1/removal-requests': { body: { open: 0, items: [] } } } as never)
    renderApp(<Routes><Route path="app/events/:eventId" element={<EventLayout />}><Route index element={<p>overview</p>} /></Route></Routes>, '/app/events/e1')
  }

  it('is offered to someone with the capability', async () => {
    layout(EV)
    expect(await screen.findByRole('link', { name: /Invitation/ })).toHaveAttribute('href', '/app/events/e1/invitation')
  })

  it('is hidden without the capability and for a standalone gallery', async () => {
    layout({ ...EV, access: ['assets.read'] } as EventItem)
    await screen.findByRole('link', { name: /Overview/ })
    expect(screen.queryByRole('link', { name: /Invitation/ })).toBeNull()
  })

  it('is hidden for a standalone gallery', async () => {
    layout(GALLERY)
    await screen.findByRole('link', { name: /Overview/ })
    expect(screen.queryByRole('link', { name: /Invitation/ })).toBeNull()
  })
})
