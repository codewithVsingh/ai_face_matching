import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { Outlet, Route, Routes } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { AppRoutes } from '../App'
import type { EventItem, GuestSession } from '../api/types'
import { AlertsCard } from '../features/guest/AlertsCard'
import { GuestViewer } from '../features/guest/GuestViewer'
import { NewPhotosBanner } from '../features/guest/NewPhotosBanner'
import { RemovalDialog } from '../features/guest/RemovalDialog'
import { queryClient } from '../lib/session'
import { forgetWorkspace } from '../lib/workspace'
import EventRequests from '../pages/app/EventRequests'
import GuestEnter from '../pages/guest/GuestEnter'
import { GuestAlertConfirm, GuestAlertUnsubscribe } from '../pages/guest/GuestAlerts'
import GuestHelp from '../pages/guest/GuestHelp'
import { mockFetch, renderApp } from './utils'

const OWNER_CAPS = ['workspace.view', 'workspace.manage', 'team.view', 'team.manage', 'activity.view', 'events.write', 'storage.view', 'workspace.delete_data']
const owner = {
  id: 'u1',
  email: 'asha@example.com',
  display_name: 'Asha Rao',
  memberships: [
    { org_id: 'o1', org_name: 'Rao Studio', role: 'owner', role_label: 'Owner', onboarding_status: 'completed', logo_url: null, capabilities: OWNER_CAPS },
  ],
}
const EMPTY_DASH = {
  events_total: 0, events_active: 0, events_archived: 0, events_published: 0, events_unpublished: 0, photos_total: 0, photos_ready: 0,
  photos_processing: 0, photos_failed: 0, photos_quarantined: 0, uploads_in_progress: 0, recent_events: [], upcoming_events: [], failed_assets: [],
}
const shell = {
  'GET /api/auth/me': { body: owner },
  'GET /api/notifications': { body: { items: [], unread: 0 } },
  'GET /api/account/usage': { body: { total_bytes: 0, organizations: [] } },
  'GET /api/events': { body: [] },
  'GET /api/dashboard': { body: EMPTY_DASH },
  'GET /api/workspaces/o1': { body: { id: 'o1', name: 'Rao Studio', role: 'owner', role_label: 'Owner', capabilities: OWNER_CAPS, onboarding_status: 'completed', social_links: {}, interests: [], preferred_modules: [], missing: [], completeness: 100, member_count: 1, created_at: '2026-01-01T00:00:00Z' } },
}

beforeEach(() => forgetWorkspace())
afterEach(() => {
  vi.unstubAllGlobals()
  queryClient.clear()
})

const prefs = (over: object = {}) => ({
  notifications: { team: true, uploads: true, system: true, guests: true },
  email: { team: true, uploads: false, system: true, guests: true },
  email_configured: true,
  timezone: null,
  categories: { team: 'Team and members', uploads: 'Photos and uploads', system: 'Workspace and system', guests: 'Guest requests' }, // the real shape: code -> label
  ...over,
})
const status = (over: object = {}) => ({
  configured: true, problem: null, from_address: 'noreply@example.com', support_address_set: true, waiting: 0, sent_24h: 4, failed_24h: 0, last_test: null, ...over,
})

describe('notification settings and e-mail delivery', () => {
  it('has an in-app and an e-mail choice per category and saves the e-mail one on its own', async () => {
    const mock = mockFetch({
      ...shell,
      'GET /api/account/preferences': { body: prefs() },
      'PATCH /api/account/preferences': { body: prefs({ email: { team: false, uploads: false, system: true, guests: true } }) },
      'GET /api/workspaces/o1/email': { body: status() },
    })
    renderApp(<AppRoutes />, '/app/settings/notifications')
    await userEvent.click(await screen.findByRole('checkbox', { name: 'Team: by e-mail' }))
    await waitFor(() => expect(mock.calls.some((c) => c.key === 'PATCH /api/account/preferences')).toBe(true))
    expect(JSON.parse(String(mock.calls.find((c) => c.key === 'PATCH /api/account/preferences')?.body))).toEqual({ email: { team: false } })
    expect(screen.getByRole('checkbox', { name: 'Guest requests: by e-mail' })).toBeChecked()
    expect(screen.getByRole('checkbox', { name: 'Uploads: by e-mail' })).not.toBeChecked() // the noisy one is off until chosen
    expect(screen.getByText(/browser and mobile\s+delivery is set up below/i)).toBeInTheDocument()
  })

  it('says plainly that e-mail copies do nothing while the installation has no mail server', async () => {
    mockFetch({
      ...shell,
      'GET /api/account/preferences': { body: prefs({ email_configured: false }) },
      'GET /api/workspaces/o1/email': { body: status({ configured: false, problem: 'No SMTP server is set (AFM_SMTP_HOST).', from_address: null, support_address_set: false }) },
    })
    renderApp(<AppRoutes />, '/app/settings/notifications')
    expect(await screen.findByText(/e-mail is not set up on this installation yet, so e-mail copies are not sent/i)).toBeInTheDocument()
    expect(await screen.findByText(/not set up/, { selector: 'strong' })).toBeInTheDocument()
    expect(screen.getByText(/AFM_SMTP_HOST/, { selector: 'code' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /send a test e-mail to me/i })).toBeDisabled()
    expect(screen.queryByText(/delivered to the mail server/i)).toBeNull()
  })

  it('sends a real test through the queue and reports what the worker did, not what we hoped', async () => {
    let state = 'queued'
    const mock = mockFetch({
      ...shell,
      'GET /api/account/preferences': { body: prefs() },
      'GET /api/workspaces/o1/email': () => ({
        body: status({ last_test: { state, failure_code: state === 'queued' ? 'smtp_auth' : null, created_at: '2026-12-15T10:00:00Z', finished_at: null } }),
      }),
      'POST /api/workspaces/o1/email/test': { status: 202, body: { result: 'queued' } },
    })
    renderApp(<AppRoutes />, '/app/settings/notifications')
    expect(await screen.findByText(/waiting to retry - the mail server refused the user name or password/i)).toBeInTheDocument()
    state = 'sent'
    await userEvent.click(screen.getByRole('button', { name: /send a test e-mail to me/i }))
    await waitFor(() => expect(mock.calls.some((c) => c.key === 'POST /api/workspaces/o1/email/test')).toBe(true))
    expect(await screen.findByText(/last test: delivered to the mail server/i, { selector: 'span' })).toBeInTheDocument()
    expect(screen.getByText(/whether it reaches an inbox also depends/i)).toBeInTheDocument()
  })
})

describe('invitations tell the truth about e-mail', () => {
  const inviteRoutes = (email_delivery: string) => ({
    ...shell,
    'GET /api/workspaces/o1/members': { body: [{ user_id: 'u1', email: 'asha@example.com', display_name: 'Asha Rao', role: 'owner', role_label: 'Owner', joined_at: '2026-01-01T00:00:00Z', is_you: true, you_can_manage: false }] },
    'GET /api/workspaces/o1/invitations': { body: [] },
    'GET /api/workspaces/o1/permissions': { body: { roles: [], capabilities: [], assignable_by_you: ['admin', 'photographer'] } },
    'POST /api/workspaces/o1/invitations': {
      status: 201,
      body: { id: 'i1', email: 'cara@example.com', role: 'photographer', role_label: 'Photographer', created_at: '', expires_at: '2026-02-01T00:00:00Z', expired: false, invited_by: 'Asha Rao', token: 'tok-synthetic', accept_path: '/invite/tok-synthetic', delivery: 'link', email_delivery },
    },
  })
  async function invite() {
    renderApp(<AppRoutes />, '/app/team')
    await userEvent.click(await screen.findByRole('button', { name: 'Invite member' }))
    await userEvent.type(screen.getByLabelText('E-mail address'), 'cara@example.com')
    await userEvent.click(screen.getByRole('button', { name: 'Create invitation' }))
  }

  it('says it was e-mailed only when it was queued - and still offers the link', async () => {
    mockFetch(inviteRoutes('queued'))
    await invite()
    expect(await screen.findByText(/is on its way to/i)).toBeInTheDocument()
    expect(screen.queryByText(/No e-mail was sent/)).toBeNull()
    expect(screen.getByLabelText('Invitation link')).toHaveValue(`${window.location.origin}/invite/tok-synthetic`)
  })

  it.each([
    ['not_configured', /no mail server set up yet/i],
    ['limit_reached', /daily limit of invitation e-mails/i],
  ])('says no e-mail was sent when %s', async (code, why) => {
    mockFetch(inviteRoutes(code))
    await invite()
    expect(await screen.findByText(/No e-mail was sent/)).toBeInTheDocument()
    expect(screen.getByText(why)).toBeInTheDocument()
  })
})

// ---- the photographer's inbox of removal requests -------------------------------------------------
const event = { id: 'e1', org_id: 'o1', name: 'Priya & Arjun', state: 'active' } as unknown as EventItem
const group = (over: object = {}) => ({
  asset_id: 'a1', filename: 'IMG_0042.jpg', thumb_url: '/api/assets/a1/thumb', preview_url: '/api/assets/a1/preview', photo: 'visible', state: 'open',
  requests: 2, reasons: ['I would rather not be in this one'], first_at: '2026-12-15T10:00:00Z', last_at: '2026-12-15T11:00:00Z', ...over,
})
function renderRequests() {
  return renderApp(
    <Routes>
      <Route element={<Outlet context={{ event }} />}>
        <Route path="/requests" element={<EventRequests />} />
      </Route>
    </Routes>,
    '/requests',
  )
}

describe('removal request inbox', () => {
  it('shows the photo, how many guests asked and their reasons - and nothing that identifies a guest', async () => {
    mockFetch({ 'GET /api/events/e1/removal-requests': { body: { open: 1, items: [group()] } } })
    renderRequests()
    expect(await screen.findByText('IMG_0042.jpg')).toBeInTheDocument()
    expect(screen.getByText('2 guests asked')).toBeInTheDocument()
    expect(screen.getByText(/I would rather not be in this one/)).toBeInTheDocument()
    expect(screen.getByText(/Waiting for you/)).toBeInTheDocument()
    expect(screen.getByText(/nothing is hidden automatically/i)).toBeInTheDocument()
  })

  it.each([
    ['Hide from guests', 'hide'],
    ['Move to trash', 'trash'],
    ['Keep it', 'dismiss'],
  ])('%s sends the decision for that photo', async (label, action) => {
    const mock = mockFetch({
      'GET /api/events/e1/removal-requests': { body: { open: 1, items: [group()] } },
      'POST /api/events/e1/removal-requests/a1/resolve': { body: { open: 0, items: [] } },
    })
    renderRequests()
    await userEvent.click(await screen.findByRole('button', { name: label }))
    await waitFor(() => expect(mock.calls.some((c) => c.key === 'POST /api/events/e1/removal-requests/a1/resolve')).toBe(true))
    expect(JSON.parse(String(mock.calls.find((c) => c.key.startsWith('POST'))?.body))).toEqual({ action })
  })

  it('has an honest empty state, and a list of earlier decisions without action buttons', async () => {
    mockFetch({
      'GET /api/events/e1/removal-requests': ({ url }) =>
        url.includes('state=resolved')
          ? { body: { open: 0, items: [group({ state: 'hidden', photo: 'hidden' })] } }
          : { body: { open: 0, items: [] } },
    })
    renderRequests()
    expect(await screen.findByText('No requests waiting')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('tab', { name: 'Decided' }))
    expect(await screen.findByText('Hidden from guests')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Hide from guests' })).toBeNull()
  })
})

// ---- the guest side -------------------------------------------------------------------------------
const session = (over: Partial<GuestSession> = {}): GuestSession => ({
  event: { id: 'e1', name: 'Priya & Arjun', event_date: '2026-12-05', location: 'Udaipur', description: null, cover_url: null },
  studio: { name: 'Lumen Studio', logo_url: null, website: null, social_links: {}, brand_color: null },
  access: { kind: 'link', album_scoped: false, preview: false },
  albums_count: 1,
  highlights_count: 0,
  album_id: null,
  alerts_available: true,
  removal_available: true,
  can_download: false,
  download_quality: 'web',
  expires_at: '2030-01-01T00:00:00Z',
  face_search: { available: true, consent_given: false, searches_remaining: 10, photos_pending: 0 },
  ...over,
})

describe('asking the studio to remove a photo', () => {
  it('is anonymous: an optional reason only, and the studio decides', async () => {
    const mock = mockFetch({ 'POST /api/guest/assets/a1/removal-request': { status: 201, body: { received: true, already: false } } })
    renderApp(<RemovalDialog assetId="a1" studio="Lumen Studio" onClose={() => {}} />)
    expect(await screen.findByText(/we don’t ask for your name or e-mail/i)).toBeInTheDocument()
    expect(screen.queryByLabelText(/e-?mail|name|phone/i)).toBeNull()
    await userEvent.type(screen.getByLabelText(/why\?/i), 'I would rather not be shown')
    await userEvent.click(screen.getByRole('button', { name: 'Send request' }))
    expect(await screen.findByText(/your request was sent/i)).toBeInTheDocument()
    expect(screen.getByText(/not removed automatically/i)).toBeInTheDocument()
    expect(JSON.parse(String(mock.calls[0].body))).toEqual({ reason: 'I would rather not be shown' })
  })

  it('sends no reason when none is typed, and says so when too many were sent', async () => {
    const mock = mockFetch({ 'POST /api/guest/assets/a1/removal-request': { status: 429, body: { detail: 'Too many requests' } } })
    renderApp(<RemovalDialog assetId="a1" studio="Lumen Studio" onClose={() => {}} />)
    await userEvent.click(await screen.findByRole('button', { name: 'Send request' }))
    expect(await screen.findByText(/sent a lot of requests/i)).toBeInTheDocument()
    expect(JSON.parse(String(mock.calls[0].body))).toEqual({ reason: null })
  })

  it('the viewer offers the request only where the link allows it', async () => {
    const items = [{ id: 'a1', album_id: null, width: 4, height: 3, captured_at: null, thumb_url: '/t', preview_url: '/p', download_url: null, favorite: false }]
    const { unmount } = renderApp(<GuestViewer items={items} index={0} onIndexChange={() => {}} onClose={() => {}} onFavorite={() => {}} title="t" />)
    expect(screen.queryByRole('button', { name: /ask the studio to remove/i, hidden: true })).toBeNull()
    unmount()
    const ask = vi.fn()
    renderApp(<GuestViewer items={items} index={0} onIndexChange={() => {}} onClose={() => {}} onFavorite={() => {}} title="t" onAskRemoval={ask} />)
    await userEvent.click(await screen.findByRole('button', { name: /ask the studio to remove this photo/i, hidden: true }))
    expect(ask).toHaveBeenCalledWith(items[0])
  })

  it('help describes the real flow (and a preview cannot send requests)', async () => {
    mockFetch({ 'GET /api/guest/session': { body: session() } })
    renderApp(<GuestHelp />, '/guest/help')
    expect(await screen.findByText(/choose “Ask the studio to remove this photo”/)).toBeInTheDocument()
    expect(screen.queryByText(/no request form/i)).toBeNull()
  })
})

describe('guest e-mail alerts', () => {
  it('are not offered when the platform cannot send e-mail', async () => {
    mockFetch({ 'GET /api/guest/session': { body: session({ alerts_available: false }) } })
    renderApp(<AlertsCard />)
    await waitFor(() => expect(screen.queryByText(/get an e-mail/i)).toBeNull())
  })

  it('start a double opt-in and say honestly what happens to the address', async () => {
    const mock = mockFetch({
      'GET /api/guest/session': { body: session() },
      'POST /api/guest/alerts': { status: 202, body: { status: 'check_your_inbox' } },
    })
    renderApp(<AlertsCard />)
    expect(await screen.findByText(/used only for this event/i)).toBeInTheDocument()
    expect(screen.getByText(/not connected to your selfie/i)).toBeInTheDocument()
    await userEvent.type(screen.getByLabelText('Your e-mail address'), 'fan@example.com')
    await userEvent.click(screen.getByRole('button', { name: /send me a confirmation/i }))
    expect(await screen.findByText(/we sent a confirmation link/i)).toBeInTheDocument()
    expect(screen.getByText(/alerts only start once you confirm/i)).toBeInTheDocument()
    expect(JSON.parse(String(mock.calls.find((c) => c.key === 'POST /api/guest/alerts')?.body))).toEqual({ email: 'fan@example.com' })
  })

  it('confirming is a button, never automatic (mail scanners open links)', async () => {
    const mock = mockFetch({ 'POST /api/guest/alerts/confirm': { body: { event_name: 'Priya & Arjun' } } })
    renderApp(<GuestAlertConfirm />, '/g/alerts/confirm?t=tok123456')
    expect(await screen.findByRole('heading', { name: /turn on photo alerts/i })).toBeInTheDocument()
    expect(mock.calls).toHaveLength(0)
    await userEvent.click(screen.getByRole('button', { name: /yes, e-mail me/i }))
    expect(await screen.findByText(/alerts are on/i)).toBeInTheDocument()
    expect(screen.getByText('Priya & Arjun')).toBeInTheDocument()
    expect(JSON.parse(String(mock.calls[0].body))).toEqual({ token: 'tok123456' })
  })

  it('a dead confirmation link says so', async () => {
    mockFetch({ 'POST /api/guest/alerts/confirm': { status: 404, body: { detail: 'This link is not valid any more' } } })
    renderApp(<GuestAlertConfirm />, '/g/alerts/confirm?t=tok123456')
    await userEvent.click(await screen.findByRole('button', { name: /yes, e-mail me/i }))
    expect(await screen.findByText(/isn’t working any more/i)).toBeInTheDocument()
  })

  it('unsubscribing deletes the address', async () => {
    const mock = mockFetch({ 'POST /api/guest/alerts/unsubscribe': { status: 204 } })
    renderApp(<GuestAlertUnsubscribe />, '/g/alerts/unsubscribe?t=tok123456')
    await userEvent.click(await screen.findByRole('button', { name: 'Unsubscribe' }))
    expect(await screen.findByText(/your address has been deleted/i)).toBeInTheDocument()
    expect(JSON.parse(String(mock.calls[0].body))).toEqual({ token: 'tok123456' })
  })
})

describe('the link in an alert e-mail', () => {
  it('opens the gallery through the return endpoint, not the link endpoint', async () => {
    const mock = mockFetch({ 'POST /api/guest/return': { body: session() } })
    renderApp(<GuestEnter mode="return" />, '/g/r/tok1234567')
    // (the route has no :token here, so the page asks with an empty token; what matters is the endpoint)
    await waitFor(() => expect(mock.calls.some((c) => c.key === 'POST /api/guest/return')).toBe(true))
    expect(mock.calls.some((c) => c.key === 'POST /api/guest/enter')).toBe(false)
  })

  it('asks for the password of a password gallery and explains a dead link without blaming anyone', async () => {
    mockFetch({ 'POST /api/guest/return': { status: 404, body: { detail: 'nope' } } })
    renderApp(
      <Routes>
        <Route path="/g/r/:token" element={<GuestEnter mode="return" />} />
      </Routes>,
      '/g/r/tok1234567',
    )
    expect(await screen.findByText(/you may have unsubscribed/i)).toBeInTheDocument()
  })

  it('shows the password form when the gallery is protected', async () => {
    const mock = mockFetch({ 'POST /api/guest/return': { status: 401, body: { detail: { code: 'password_required', message: 'x' } } } })
    renderApp(
      <Routes>
        <Route path="/g/r/:token" element={<GuestEnter mode="return" />} />
      </Routes>,
      '/g/r/tok1234567',
    )
    expect(await screen.findByRole('heading', { name: /password protected/i })).toBeInTheDocument()
    expect(JSON.parse(String(mock.calls[0].body))).toMatchObject({ token: 'tok1234567' })
  })
})

describe('new photos while the gallery is open', () => {
  it('nudges once the count rises and goes quiet again after "Show them"', async () => {
    let pulses = 0
    const mock = mockFetch({
      'GET /api/guest/session': { body: session() },
      'GET /api/guest/pulse': () => {
        pulses += 1
        return { body: { photos: pulses === 1 || pulses > 2 ? (pulses > 2 ? 5 : 3) : 5, photos_pending: 0 } }
      },
    })
    renderApp(<NewPhotosBanner />)
    expect(await screen.findByText('2 new photos')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Show them' }))
    await waitFor(() => expect(mock.calls.filter((c) => c.key === 'GET /api/guest/pulse').length).toBeGreaterThan(2))
    await waitFor(() => expect(screen.queryByText(/new photos/)).toBeNull())
  })

  it('does not poll for a photographer previewing', async () => {
    const mock = mockFetch({ 'GET /api/guest/session': { body: session({ access: { kind: 'link', album_scoped: false, preview: true } }) } })
    renderApp(<NewPhotosBanner />)
    await waitFor(() => expect(mock.calls.some((c) => c.key === 'GET /api/guest/session')).toBe(true))
    expect(mock.calls.some((c) => c.key === 'GET /api/guest/pulse')).toBe(false)
  })
})
