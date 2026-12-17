import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { Outlet, Route, Routes } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError, isPaused } from '../api/http'
import type { EventAnalytics as AnalyticsData, EventItem, GuestAsset, GuestCorporate } from '../api/types'
import { BarChart, FunnelChart, SeriesTable, SplitBars } from '../features/analytics/charts'
import { Engagement } from '../features/analytics/Engagement'
import {
  addDays,
  allowedGrain,
  bucketLabel,
  daysBetween,
  fmtBytes,
  fmtPct,
  funnelSteps,
  rangeFor,
  toQuery,
  todayIn,
} from '../features/analytics/model'
import { LeadCard } from '../features/guest/LeadCard'
import { SponsorBand } from '../features/guest/SponsorBand'
import { THEMES, PHOTO_LAYOUTS } from '../features/gallery/themes'
import { describeActivity } from '../lib/activity'
import { queryClient } from '../lib/session'
import { forgetWorkspace } from '../lib/workspace'
import EventAnalytics from '../pages/app/EventAnalytics'
import EventLayout from '../pages/app/EventLayout'
import EventSponsors from '../pages/app/EventSponsors'
import GuestEnter from '../pages/guest/GuestEnter'
import { PausedNotice } from '../pages/guest/PausedNotice'
import { sessionSections } from '../pages/guest/GuestPhotos'
import { LeadMailConfirm, LeadMailWithdraw } from '../pages/lead/LeadMail'
import ReportPage from '../pages/report/ReportPage'
import { analyticsApi, sponsorsApi } from '../api/photographer'
import { mockFetch, renderApp } from './utils'

beforeEach(() => {
  forgetWorkspace()
  localStorage.clear()
  sessionStorage.clear()
})
afterEach(() => {
  vi.unstubAllGlobals()
  queryClient.clear()
})

const analytics = (over: Partial<AnalyticsData> = {}): AnalyticsData => ({
  first: '2030-02-01',
  last: '2030-02-03',
  tz: 'UTC',
  grain: 'day',
  visits: 12,
  unique_visitors: 9,
  returning_visits: 3,
  unclassified_visits: 0,
  unique_note: 'An estimate that can only be too high.',
  sources: { qr: 5, link: 6, alert_email: 1, other: 0 },
  registrations: { face_search_consents: 7, alert_signups: 2, alert_subscribers_now: 1, rsvp_replies: 4, leads: 3 },
  discovery: { searches: 8, found: 6, found_nothing: 2, consents_withdrawn: 1, nothing_rate: null, enough_data: false },
  downloads: { single: 4, single_web: 3, single_original: 1, zip_requests: 2, zip_downloads: 1, zip_photos: 30, shares: 2 },
  funnel: { visits: 12, consented: 7, searched: 8, found: 6, downloaded: 4 },
  series: [
    { t: '2030-02-01T00:00:00', visits: 2, searches: 1, downloads: 0, shares: 0 },
    { t: '2030-02-02T00:00:00', visits: 7, searches: 5, downloads: 3, shares: 1 },
    { t: '2030-02-03T00:00:00', visits: 3, searches: 2, downloads: 2, shares: 1 },
  ],
  links: [{ id: 'g1', label: 'Lobby QR', kind: 'invite', state: 'active', visits: 12, searches: 8, downloads: 4 }],
  processing: { photos_ready: 40, photos_processing: 0, photos_failed: 1, photos_quarantined: 0, jobs_succeeded: 40, jobs_failed: 1, jobs_waiting: 0, failure_rate: 0.024, avg_seconds: 3.2, failures: { no_face: 1 } },
  storage: { original_bytes: 5_000_000, preview_bytes: 1_000_000, thumbnail_bytes: 200_000, workspace_quota_bytes: 100_000_000, workspace_used_bytes: 6_200_000, share_of_quota: 0.062 },
  mail: { sent: 5, failed: 1, expired: 0, waiting: 0, by_family: {} },
  photographers: [{ name: 'Asha', photos: 41, ready: 40, failed: 1, bytes: 6_200_000 }],
  definitions: { visits: 'A visit is one guest session started.', funnel: 'Counted inside the database.' },
  ...over,
})

const EV = { id: 'e1', org_id: 'o1', name: 'Summit', event_date: '2030-02-01', state: 'active', kind: 'event', face_search_enabled: true, watermark_text: null, created_at: '2030-01-01T00:00:00Z', asset_count: 3, access: ['analytics.view', 'analytics.manage'] } as unknown as EventItem
const asStudio = (el: React.ReactElement, ev: EventItem = EV) => (
  <Routes>
    <Route element={<Outlet context={{ event: ev }} />}>
      <Route index element={el} />
    </Route>
  </Routes>
)

const OPS = { paused: false, paused_at: null, pause_note: null, jobs_waiting: 0, jobs_running: 0, failure_rate_24h: null, active_sessions: 2, visits_15m: 1, searches_15m: 0, mail_waiting: 0, photos_processing: 0, photos_failed: 0, checked_at: '2030-02-01T10:00:00Z' }

describe('the analytics request', () => {
  it('names the range the way the server reads it (from / to) so a chosen range is not silently ignored', async () => {
    let url = ''
    mockFetch({ 'GET /api/events/e1/analytics': (req) => { url = req.url; return { body: {} } } })
    await analyticsApi.get('e1', { first: '2026-12-10', last: '2026-12-16', tz: 'Asia/Kolkata', grain: 'hour' })
    const q = new URL(url, 'http://x').searchParams
    expect([q.get('from'), q.get('to'), q.get('tz'), q.get('grain')]).toEqual(['2026-12-10', '2026-12-16', 'Asia/Kolkata', 'hour'])
    expect(q.has('first') || q.has('last')).toBe(false)
    expect(analyticsApi.csvUrl('e1', { first: '2026-12-10', last: '2026-12-16' })).toContain('from=2026-12-10&to=2026-12-16')
  })
})

describe('the sponsor logo upload', () => {
  it('sends a multipart form with a `file` field, which is what the server reads', async () => {
    let sent: unknown
    mockFetch({ 'PUT /api/events/e1/sponsors/s1/logo': (req) => { sent = req.body; return { body: {} } } })
    await sponsorsApi.setLogo('e1', 's1', new File([new Uint8Array([137, 80, 78, 71])], 'logo.png', { type: 'image/png' }))
    expect(sent).toBeInstanceOf(FormData)
    expect((sent as FormData).get('file')).toBeInstanceOf(File)
  })

  it('allows toggling watermark text, editing text, and uploading a studio logo directly on Sponsors & branding', async () => {
    const user = userEvent.setup()
    let wmBody: unknown = null
    const overlayState = {
      watermark_text: 'Studio Mark',
      text_position: 'tiled',
      text_opacity: 59,
      logo_source: 'none',
      sponsor_id: null,
      logo_position: 'bottom_right',
      logo_opacity: 80,
      logo_scale: 15,
      workspace_logo: false,
      sponsors_with_logo: [],
    }
    const evObj = { ...EV, watermark_text: 'Studio Mark', access: ['event.view', 'settings.manage'] }
    mockFetch({
      'GET /api/auth/me': { body: { id: 'u1', email: 'a@b.c', display_name: 'Owner', memberships: [{ org_id: 'o1', org_name: 'Studio', role: 'owner', role_label: 'Owner', onboarding_status: 'completed', logo_url: null, capabilities: ['workspace.view', 'workspace.manage', 'events.write'] }] } },
      'GET /api/events/e1/sponsors': { body: [{ id: 's1', name: 'Tutors Parliament', url: 'https://www.tutorsparliament.com/', has_logo: false, logo_url: null, show_in_gallery: true, use_in_overlay: false, sort_order: 0 }] },
      'GET /api/events/e1/overlay': { body: overlayState },
      'POST /api/events/e1/overlay/preview': { status: 200, body: new Blob(['x'], { type: 'image/png' }) },
      'POST /api/events/e1/sponsors/s1/logo/fetch': { body: { id: 's1', name: 'Tutors Parliament', url: 'https://www.tutorsparliament.com/', has_logo: true, logo_url: '/api/events/e1/sponsors/s1/logo', show_in_gallery: true, use_in_overlay: false, sort_order: 0 } },
      'PUT /api/workspaces/o1/logo': { body: { id: 'o1', name: 'Studio', logo_url: '/api/workspaces/o1/logo' } },
      'PUT /api/events/e1/overlay': ({ body }: { body: unknown }) => ({ body: { ...overlayState, ...(JSON.parse(String(body)) as Record<string, unknown>), workspace_logo: true } }),
      'PATCH /api/events/e1': ({ body }: { body: unknown }) => {
        const patch = JSON.parse(String(body)) as Record<string, unknown>
        wmBody = patch
        return { body: { ...evObj, ...patch } }
      },
    })
    renderApp(
      <Routes>
        <Route element={<Outlet context={{ event: evObj }} />}>
          <Route path="/sponsors" element={<EventSponsors />} />
        </Route>
      </Routes>,
      '/sponsors',
    )
    expect(await screen.findByRole('heading', { name: 'Watermark & photo overlay' })).toBeInTheDocument()
    const wmSwitch = screen.getByRole('switch', { name: 'Toggle watermark text' })
    expect(wmSwitch).toHaveAttribute('aria-checked', 'true')
    await user.click(wmSwitch)
    await waitFor(() => expect(wmBody).toEqual({ watermark_text: null }))

    // Fetch sponsor logo directly from website URL
    await user.click(screen.getByRole('button', { name: 'Fetch logo' }))
    expect(await screen.findByText('Logo fetched from website.')).toBeInTheDocument()

    // Upload studio logo -> auto-selects workspace logo & shows success popup
    const input = document.querySelector('input[aria-label="Upload studio logo"]') as HTMLInputElement
    const file = new File([new Uint8Array([137, 80, 78, 71])], 'studio.png', { type: 'image/png' })
    await user.upload(input, file)
    expect(await screen.findByText('Studio logo uploaded and applied to overlay.')).toBeInTheDocument()
    expect(screen.getByText('Studio logo ready')).toBeInTheDocument()
  })
})

describe('analytics model', () => {
  it('works out "last N days" in the chosen time zone', () => {
    const now = new Date('2030-02-10T23:30:00Z')
    expect(todayIn('UTC', now)).toBe('2030-02-10')
    expect(todayIn('Asia/Kolkata', now)).toBe('2030-02-11') // already tomorrow there
    expect(rangeFor('7', 'UTC', now)).toEqual({ first: '2030-02-04', last: '2030-02-10' })
    expect(daysBetween('2030-02-04', '2030-02-10')).toBe(7)
    expect(addDays('2030-02-28', 1)).toBe('2030-03-01')
  })

  it('never asks for hourly numbers over more than 31 days', () => {
    expect(allowedGrain('hour', 31)).toBe('hour')
    expect(allowedGrain('hour', 32)).toBe('day')
    expect(allowedGrain('month', 400)).toBe('month')
    expect(toQuery({ preset: 'custom', first: '2030-01-01', last: '2030-03-01', grain: 'hour', tz: null })).toEqual({ first: '2030-01-01', last: '2030-03-01', grain: 'day' })
    expect(toQuery({ preset: '7', first: '2030-02-04', last: '2030-02-10', grain: null, tz: 'UTC' })).toEqual({ first: '2030-02-04', last: '2030-02-10', tz: 'UTC' })
  })

  it('turns the funnel into steps with the share of visits', () => {
    const steps = funnelSteps({ visits: 10, consented: 5, searched: 5, found: 4, downloaded: 1 })
    expect(steps.map((s) => s.value)).toEqual([10, 5, 5, 4, 1])
    expect(steps[3]!.share).toBeCloseTo(0.4)
    expect(funnelSteps({ visits: 0, consented: 0, searched: 0, found: 0, downloaded: 0 })[0]!.share).toBeNull()
  })

  it('formats plain numbers', () => {
    expect(fmtBytes(512)).toBe('512 B')
    expect(fmtBytes(5_000_000)).toBe('4.8 MB')
    expect(fmtPct(0.256, 1)).toBe('25.6%')
    expect(fmtPct(null)).toBe('-')
    expect(bucketLabel('2030-02-02T00:00:00', 'day')).toBe('2 Feb')
    expect(bucketLabel('2030-02-02T14:00:00', 'hour')).toContain('14:00')
    expect(bucketLabel('2030-02-01T00:00:00', 'month')).toBe('Feb 2030')
  })
})

describe('charts', () => {
  it('draw a bar chart that says its total and offers the same numbers as a table', () => {
    const a = analytics()
    const { container } = renderApp(
      <>
        <BarChart points={a.series} metric="visits" grain="day" label="Visits" />
        <SeriesTable points={a.series} grain="day" />
      </>,
    )
    expect(screen.getByRole('img', { name: /Visits: 12 in total over 3 days/ })).toBeInTheDocument()
    expect(container.querySelectorAll('svg rect').length).toBeGreaterThanOrEqual(3)
    const table = screen.getByRole('table', { name: /Activity by day/ })
    expect(within(table).getAllByRole('row')).toHaveLength(4) // header + 3 days
    expect(within(table).getByRole('row', { name: /2 Feb 7 5 3 1/ })).toBeInTheDocument()
  })

  it('draw an empty range as zeros, not a crash', () => {
    renderApp(<BarChart points={[]} metric="visits" grain="day" label="Visits" />)
    expect(screen.getByRole('img', { name: /0 in total/ })).toBeInTheDocument()
  })

  it('write the numbers next to every funnel and split bar', () => {
    renderApp(
      <>
        <FunnelChart steps={funnelSteps(analytics().funnel)} />
        <SplitBars label="Sources" rows={[{ label: 'QR code', value: 5 }, { label: 'Link', value: 5 }]} />
      </>,
    )
    const funnel = screen.getByRole('list', { name: 'Engagement funnel' })
    expect(within(funnel).getAllByRole('listitem')).toHaveLength(5)
    expect(within(funnel).getByText('Downloaded').parentElement).toHaveTextContent('4')
    expect(within(screen.getByRole('list', { name: 'Sources' })).getAllByText('50%')).toHaveLength(2)
  })
})

describe('engagement sections', () => {
  it('show totals, keep registrations apart and list no people', () => {
    renderApp(<Engagement a={analytics()} />)
    expect(screen.getByText('Unique visitors (estimate)')).toBeInTheDocument()
    const reg = screen.getByRole('heading', { name: 'Registrations' }).parentElement!
    expect(within(reg).getByText('Agreed to face matching').nextElementSibling).toHaveTextContent('7')
    expect(within(reg).getByText('Consent-based leads').nextElementSibling).toHaveTextContent('3')
    expect(within(reg).getByText('Invitation replies').nextElementSibling).toHaveTextContent('4')
    expect(screen.getByText(/never used for statistics/)).toBeInTheDocument()
    expect(screen.queryByText(/@example\.com/)).toBeNull()
    // the share that found nothing is withheld until there are enough searches
    expect(screen.getByText(/appears after 20 searches/)).toBeInTheDocument()
  })

  it('say so when earlier visits cannot be told apart', () => {
    renderApp(<Engagement a={analytics({ unclassified_visits: 4 })} />)
    expect(screen.getByText(/4 visits in this range are from before visitors were told apart/)).toBeInTheDocument()
  })
})

describe('the Analytics tab', () => {
  it('loads the numbers, offers the CSV and a printable report, and pauses guests only after a confirmation', async () => {
    const { calls } = mockFetch({
      'GET /api/events/e1/analytics': { body: analytics() },
      'GET /api/events/e1/operations': { body: OPS },
      'GET /api/events/e1/report-link': { body: { enabled: false, path: null } },
      'POST /api/events/e1/operations/pause': { body: { ...OPS, paused: true, paused_at: '2030-02-01T10:05:00Z', pause_note: 'Back in 10 minutes' } },
    })
    renderApp(asStudio(<EventAnalytics />))
    expect(await screen.findByText('Lobby QR')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /Export CSV/ })).toHaveAttribute('href', expect.stringContaining('/api/events/e1/analytics/export.csv'))
    expect(screen.getByRole('link', { name: /Printable report/ })).toHaveAttribute('href', expect.stringContaining('report?'))
    expect(screen.getByRole('link', { name: /Export CSV/ }).getAttribute('href')).not.toMatch(/token|session/i)
    expect(await screen.findByText('Guests browsing now')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Pause guest access' }))
    expect(calls.some((c) => c.key === 'POST /api/events/e1/operations/pause')).toBe(false) // asked first
    const dialog = await screen.findByRole('dialog')
    await userEvent.type(within(dialog).getByLabelText(/Message for guests/), 'Back in 10 minutes')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Pause guests' }))
    await waitFor(() => expect(calls.some((c) => c.key === 'POST /api/events/e1/operations/pause')).toBe(true))
    expect(JSON.parse(String(calls.find((c) => c.key === 'POST /api/events/e1/operations/pause')!.body))).toEqual({ note: 'Back in 10 minutes' })
    expect(await screen.findByRole('button', { name: 'Let guests back in' })).toBeInTheDocument()
  })

  it('hides pausing and the report link from someone who may only view', async () => {
    mockFetch({ 'GET /api/events/e1/analytics': { body: analytics() } })
    renderApp(asStudio(<EventAnalytics />, { ...EV, access: ['analytics.view'] } as EventItem))
    expect(await screen.findByText('Lobby QR')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Pause guest access' })).toBeNull()
    expect(screen.queryByText(/Report link for clients/)).toBeNull()
  })

  it('shows a refused request in words', async () => {
    mockFetch({ 'GET /api/events/e1/analytics': { status: 422, body: { detail: 'Choose at most 400 days' } } })
    renderApp(asStudio(<EventAnalytics />))
    expect(await screen.findByText('Choose at most 400 days')).toBeInTheDocument()
  })
})

describe('the public report', () => {
  it('shows engagement only and asks search engines to skip it', async () => {
    const a = analytics()
    mockFetch({
      'GET /api/report/tok.1': {
        body: { event_name: 'Summit', event_date: '2030-02-01', first: a.first, last: a.last, tz: a.tz, grain: a.grain, visits: a.visits, unique_visitors: a.unique_visitors, sources: a.sources, registrations: a.registrations, discovery: a.discovery, downloads: a.downloads, funnel: a.funnel, series: a.series, definitions: a.definitions },
      },
    })
    renderApp(<Routes><Route path="r/:token" element={<ReportPage />} /></Routes>, '/r/tok.1')
    expect(await screen.findByRole('heading', { name: 'Summit' })).toBeInTheDocument()
    expect(document.head.querySelector('meta[name="robots"]')?.getAttribute('content')).toContain('noindex')
    expect(screen.queryByText('Lobby QR')).toBeNull() // no links, photographers or processing details
    expect(screen.queryByText('Asha')).toBeNull()
  })

  it('says a replaced link is not working, without hinting why', async () => {
    mockFetch({ 'GET /api/report/old.1': { status: 404, body: { detail: 'This report is not available' } } })
    renderApp(<Routes><Route path="r/:token" element={<ReportPage />} /></Routes>, '/r/old.1')
    expect(await screen.findByText('This report link is not working')).toBeInTheDocument()
  })
})

const corporate = (over: Partial<GuestCorporate> = {}): GuestCorporate => ({
  sponsors: [],
  lead: { headline: 'Stay in touch', notice: 'I agree that Acme may contact me at the e-mail address I give here. My details are kept for at most 90 days after the event.', notice_version: 3, ask_name: true, ask_company: false, recipient: 'Acme', shared_with: null, verification: 'email', preview: false },
  ...over,
})

describe('the lead card a guest sees', () => {
  it('shows nothing when the host has not turned it on', async () => {
    mockFetch({ 'GET /api/guest/corporate': { body: corporate({ lead: null }) } })
    const { fn } = { fn: vi.mocked(fetch) }
    renderApp(<LeadCard />)
    await waitFor(() => expect(fn).toHaveBeenCalled())
    await new Promise((r) => setTimeout(r, 50))
    expect(screen.queryByLabelText('Your e-mail address')).toBeNull()
    expect(screen.queryByRole('checkbox')).toBeNull()
  })

  it('starts unticked, cannot be sent until the box is ticked, and sends the version the guest read', async () => {
    const { calls } = mockFetch({
      'GET /api/guest/corporate': { body: corporate() },
      'POST /api/guest/lead': { status: 201, body: { received: true, verification: 'email' } },
    })
    renderApp(<LeadCard />)
    const box = await screen.findByRole('checkbox', { name: /I agree that Acme may contact me/ })
    expect(box).not.toBeChecked()
    await userEvent.type(screen.getByLabelText('Your e-mail address'), 'visitor@example.com')
    const send = screen.getByRole('button', { name: 'Send my details' })
    expect(send).toBeDisabled()
    await userEvent.click(box)
    expect(send).toBeEnabled()
    await userEvent.type(screen.getByLabelText(/Your name/), 'Visitor One')
    expect(screen.queryByLabelText(/Your company/)).toBeNull() // the host did not ask for it
    await userEvent.click(send)
    expect(await screen.findByText(/We sent a message to/)).toBeInTheDocument()
    const body = JSON.parse(String(calls.find((c) => c.key === 'POST /api/guest/lead')!.body))
    expect(body).toEqual({ email: 'visitor@example.com', name: 'Visitor One', company: null, consent: true, notice_version: 3 })
  })

  it('says plainly when the address could not be confirmed by e-mail', async () => {
    mockFetch({
      'GET /api/guest/corporate': { body: corporate({ lead: { ...corporate().lead!, verification: 'none' } }) },
      'POST /api/guest/lead': { status: 201, body: { received: true, verification: 'none' } },
    })
    renderApp(<LeadCard />)
    await userEvent.type(await screen.findByLabelText('Your e-mail address'), 'v@example.com')
    await userEvent.click(screen.getByRole('checkbox'))
    await userEvent.click(screen.getByRole('button', { name: 'Send my details' }))
    expect(await screen.findByText(/was not confirmed/)).toBeInTheDocument()
  })

  it('cannot be sent from a staff preview', async () => {
    mockFetch({ 'GET /api/guest/corporate': { body: corporate({ lead: { ...corporate().lead!, preview: true } }) } })
    renderApp(<LeadCard />)
    await userEvent.type(await screen.findByLabelText('Your e-mail address'), 'v@example.com')
    await userEvent.click(screen.getByRole('checkbox'))
    expect(screen.getByRole('button', { name: 'Send my details' })).toBeDisabled()
    expect(screen.getByText(/Preview: the card is shown as guests see it/)).toBeInTheDocument()
  })

  it('asks the guest to read changed wording again', async () => {
    let served = 0
    mockFetch({
      'GET /api/guest/corporate': () => ({ body: corporate({ lead: { ...corporate().lead!, notice_version: ++served + 2 } }) }),
      'POST /api/guest/lead': { status: 409, body: { detail: { code: 'notice_changed', message: 'The wording changed' } } },
    })
    renderApp(<LeadCard />)
    await userEvent.type(await screen.findByLabelText('Your e-mail address'), 'v@example.com')
    await userEvent.click(screen.getByRole('checkbox'))
    await userEvent.click(screen.getByRole('button', { name: 'Send my details' }))
    expect(await screen.findByText(/The wording was just updated/)).toBeInTheDocument()
  })
})

describe('the sponsor band', () => {
  it('thanks sponsors with safe links only', async () => {
    mockFetch({
      'GET /api/guest/corporate': {
        body: corporate({
          sponsors: [
            { id: 's1', name: 'Globex', url: 'https://globex.example.com', logo_url: '/api/guest/sponsors/s1/logo' },
            { id: 's2', name: 'Initech', url: 'javascript:alert(1)', logo_url: null },
          ],
        }),
      },
    })
    renderApp(<SponsorBand />)
    const link = await screen.findByRole('link', { name: /Globex/ })
    expect(link).toHaveAttribute('href', 'https://globex.example.com')
    expect(link.getAttribute('rel')).toContain('sponsored')
    expect(link.getAttribute('rel')).toContain('noopener')
    expect(screen.getByText('Initech')).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: /Initech/ })).toBeNull() // a non-https address is never a link
  })

  it('shows nothing without sponsors', async () => {
    mockFetch({ 'GET /api/guest/corporate': { body: corporate() } })
    renderApp(<SponsorBand />)
    await waitFor(() => expect(screen.queryByLabelText('Sponsors')).toBeNull())
  })
})

describe('the paused page and the mail pages', () => {
  it('recognises the paused answer and shows the host’s note', () => {
    expect(isPaused(new ApiError(503, 'x', null, 'guest_paused'))).toBe(true)
    expect(isPaused(new ApiError(503, 'x', null, 'other'))).toBe(false)
    expect(isPaused(new ApiError(401, 'x', null, 'guest_paused'))).toBe(false)
    const retry = vi.fn()
    renderApp(<PausedNotice note="Back in 10 minutes" onRetry={retry} />)
    expect(screen.getByText('Back in 10 minutes')).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: /paused for a moment/ })).toBeInTheDocument()
  })

  it('confirm only on a button press, never when the link is opened', async () => {
    const { calls } = mockFetch({ 'POST /api/lead/mail/confirm': { body: { event_name: 'Summit', recipient: 'Acme' } } })
    renderApp(<Routes><Route path="l/mail/confirm" element={<LeadMailConfirm />} /></Routes>, '/l/mail/confirm?t=abc.def')
    expect(await screen.findByRole('heading', { name: 'Confirm it’s you?' })).toBeInTheDocument()
    expect(calls).toHaveLength(0)
    await userEvent.click(screen.getByRole('button', { name: 'Yes, that was me' }))
    expect(await screen.findByText(/you’re confirmed/)).toBeInTheDocument()
    expect(JSON.parse(String(calls[0]!.body))).toEqual({ token: 'abc.def' })
  })

  it('withdraw deletes only on a button press', async () => {
    const { calls } = mockFetch({ 'POST /api/lead/mail/withdraw': { status: 204 } })
    renderApp(<Routes><Route path="l/mail/withdraw" element={<LeadMailWithdraw />} /></Routes>, '/l/mail/withdraw?t=abc.def')
    expect(await screen.findByRole('heading', { name: 'Delete your details?' })).toBeInTheDocument()
    expect(calls).toHaveLength(0)
    await userEvent.click(screen.getByRole('button', { name: 'Delete my details' }))
    expect(await screen.findByText('Your details are deleted')).toBeInTheDocument()
  })

  it('tells an expired confirmation link apart from a glitch', async () => {
    mockFetch({ 'POST /api/lead/mail/confirm': { status: 404, body: { detail: 'This link is not valid any more' } } })
    renderApp(<Routes><Route path="l/mail/confirm" element={<LeadMailConfirm />} /></Routes>, '/l/mail/confirm?t=abc.def')
    await userEvent.click(await screen.findByRole('button', { name: 'Yes, that was me' }))
    expect(await screen.findByText(/isn’t working any more/)).toBeInTheDocument()
  })
})

describe('conference look and sessions layout', () => {
  it('offers the conference theme and the sessions layout as ordinary choices', () => {
    expect(THEMES.map((t) => t.id)).toContain('conference')
    expect(PHOTO_LAYOUTS.map((l) => l.id)).toContain('sessions')
  })

  const photo = (id: string, album: string | null): GuestAsset => ({ id, album_id: album, width: 4, height: 3, captured_at: null, thumb_url: '', preview_url: '', download_url: null, favorite: false })

  it('groups photos by album in the photographer’s order, unfiled photos last', () => {
    const items = [photo('1', 'b'), photo('2', 'a'), photo('3', null), photo('4', 'a'), photo('5', 'gone')]
    const s = sessionSections(items, [{ id: 'a', title: 'Keynote' }, { id: 'b', title: 'Workshop' }])
    expect(s.map((x) => x.title)).toEqual(['Keynote', 'Workshop', 'More photos'])
    expect(s.map((x) => x.items.map((i) => i.id))).toEqual([['2', '4'], ['1'], ['3', '5']])
    expect(s.map((x) => x.start)).toEqual([0, 2, 3]) // positions in the flattened list the viewer uses
  })

  it('needs no headings for one album or none', () => {
    expect(sessionSections([photo('1', 'a')], [{ id: 'a', title: 'Keynote' }])[0]!.title).toBeNull()
    expect(sessionSections([], [{ id: 'a', title: 'Keynote' }])).toEqual([])
  })
})

describe('activity labels', () => {
  const line = (action: string, details: Record<string, unknown> = {}) => describeActivity({ action, decision: 'allow', details })
  it('describe the new actions in plain words and never show an address', () => {
    expect(line('event.guest_pause')).toBe('Paused guest access')
    expect(line('report_link.replace')).toMatch(/old one stopped working/)
    expect(line('analytics.export', { rows: 1 })).toBe('Exported the analytics (1 row)')
    expect(line('leads.export', { rows: 3 })).toBe('Exported the leads (3 rows)')
    expect(line('guest.lead')).toMatch(/consent given/)
    expect(line('sponsor.logo_set')).toBe('Set a sponsor logo')
  })
})

describe('event tabs and the paused banner', () => {
  const layout = (ev: EventItem) => {
    mockFetch({ 'GET /api/events/e1': { body: ev }, 'GET /api/events/e1/assets': { body: { total: 0, items: [] } }, 'GET /api/events/e1/removal-requests': { body: { open: 0, items: [] } } } as never)
    renderApp(<Routes><Route path="app/events/:eventId" element={<EventLayout />}><Route index element={<p>overview</p>} /></Route></Routes>, '/app/events/e1')
  }

  it('shows each new tab only to someone the server allows', async () => {
    layout({ ...EV, access: ['analytics.view'] } as EventItem)
    expect(await screen.findByRole('link', { name: /Analytics/ })).toHaveAttribute('href', '/app/events/e1/analytics')
    expect(screen.queryByRole('link', { name: /Sponsors/ })).toBeNull()
    expect(screen.queryByRole('link', { name: /Leads/ })).toBeNull()
  })

  it('shows Sponsors and Leads to those who manage them', async () => {
    layout({ ...EV, access: ['analytics.view', 'sponsors.manage', 'leads.manage'] } as EventItem)
    expect(await screen.findByRole('link', { name: /Sponsors & branding/ })).toHaveAttribute('href', '/app/events/e1/sponsors')
    expect(screen.getByRole('link', { name: /Leads/ })).toHaveAttribute('href', '/app/events/e1/leads')
  })

  it('warns on every tab while guests are paused, with the way back for those who can resume', async () => {
    layout({ ...EV, guest_paused: true, guest_pause_note: 'Back in 10 minutes' } as EventItem)
    expect(await screen.findByText('Guest access is paused.')).toBeInTheDocument()
    expect(screen.getByText(/Back in 10 minutes/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Resume from Analytics' })).toBeInTheDocument()
  })

  it('shows no warning when guests are not paused', async () => {
    layout(EV)
    await screen.findByRole('link', { name: /Overview/ })
    expect(screen.queryByText('Guest access is paused.')).toBeNull()
  })
})

describe('entering a gallery', () => {
  const enter = (url: string) => renderApp(<Routes><Route path="g/:token" element={<GuestEnter />} /><Route path="guest" element={<p>inside</p>} /></Routes>, url)

  it('says it came from a QR code only when the address carries the QR mark', async () => {
    const { calls } = mockFetch({ 'POST /api/guest/enter': { body: { event: { id: 'e1', name: 'Summit' } } } })
    enter('/g/tok.1?s=qr')
    expect(await screen.findByText('inside')).toBeInTheDocument()
    expect(JSON.parse(String(calls[0]!.body))).toMatchObject({ token: 'tok.1', src: 'qr' })
  })

  it('sends no source for a plain link or an unknown mark', async () => {
    const { calls } = mockFetch({ 'POST /api/guest/enter': { body: { event: { id: 'e1', name: 'Summit' } } } })
    enter('/g/tok.1?s=banner')
    expect(await screen.findByText('inside')).toBeInTheDocument()
    expect(JSON.parse(String(calls[0]!.body))).not.toHaveProperty('src')
  })

  it('shows the host’s note instead of an error while the gallery is paused', async () => {
    mockFetch({ 'POST /api/guest/enter': { status: 503, body: { detail: { code: 'guest_paused', message: 'Back in 10 minutes' } } } })
    enter('/g/tok.1')
    expect(await screen.findByRole('heading', { name: /paused for a moment/ })).toBeInTheDocument()
    expect(screen.getByText('Back in 10 minutes')).toBeInTheDocument()
  })
})
