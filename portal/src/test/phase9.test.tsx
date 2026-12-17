import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { AppRoutes } from '../App'
import { queryClient } from '../lib/session'
import { forgetWorkspace } from '../lib/workspace'
import { mockFetch, renderApp } from './utils'

const CAPS = {
  owner: ['workspace.view', 'workspace.manage', 'team.view', 'team.manage', 'team.permissions', 'activity.view', 'events.create', 'galleries.create', 'events.write', 'assets.upload', 'storage.view', 'workspace.delete_data'],
  collaborator: ['workspace.view'],
  organizer: ['workspace.view'],
} as const
type R = keyof typeof CAPS
const me = (role: R) => ({
  id: 'u1',
  email: 'asha@example.com',
  display_name: 'Asha Rao',
  memberships: [{ org_id: 'o1', org_name: 'Rao Studio', role, role_label: role, onboarding_status: 'completed', logo_url: null, capabilities: [...CAPS[role]] }],
})
const FULL = ['event.view', 'event.edit', 'assets.read', 'assets.upload', 'assets.write', 'assets.visibility', 'assets.trash', 'albums.write', 'design.manage', 'sharing.manage', 'links.create', 'links.qr', 'people.manage', 'ai.rescan', 'ai.face_toggle', 'exports', 'settings.manage', 'team.manage', 'activity.view', 'event.delete']
const COLLAB = ['event.view', 'assets.read', 'assets.write', 'albums.write']
const ev = (id: string, name: string, extra: Record<string, unknown> = {}) => ({
  id, org_id: 'o1', name, event_date: '2027-02-10', state: 'active', face_search_enabled: false, watermark_text: null,
  created_at: '2026-12-01T00:00:00Z', asset_count: 0, album_count: 0, published: false, last_activity_at: '2026-12-02T00:00:00Z',
  event_type: 'wedding', end_date: null, location: 'Jaipur', description: null, cover_url: null, cover_asset_id: null, my_role: 'owner', access: FULL, ...extra,
})
const DASH = {
  events_total: 3, events_active: 2, events_archived: 1, events_published: 1, events_unpublished: 1, photos_total: 12, photos_ready: 10,
  photos_processing: 1, photos_failed: 1, photos_quarantined: 0, uploads_in_progress: 2, recent_events: [ev('e1', 'Priya & Arjun', { published: true, asset_count: 12 })],
  upcoming_events: [ev('e1', 'Priya & Arjun', { end_date: '2027-02-12' })],
  failed_assets: [{ id: 'a9', event_id: 'e1', event_name: 'Priya & Arjun', filename: 'broken.jpg', reason: 'image_too_large', created_at: '2026-12-03T00:00:00Z' }],
}
const base = (role: R = 'owner') => ({
  'GET /api/auth/me': { body: me(role) },
  'GET /api/notifications': { body: { items: [], unread: 0 } },
  'GET /api/account/usage': { body: { total_bytes: 2048, organizations: [{ org_id: 'o1', total_bytes: 2048, quota_bytes: null }] } },
  'GET /api/workspaces/o1': { body: { id: 'o1', completeness: 100, missing: [], capabilities: [...CAPS[role]] } },
  'GET /api/activity': { body: { items: [], next_before: null } },
})

beforeEach(() => {
  forgetWorkspace()
  localStorage.clear()
})
afterEach(() => {
  vi.unstubAllGlobals()
  queryClient.clear()
})

describe('dashboard', () => {
  it('shows only numbers the server reports, and lists photos that failed', async () => {
    mockFetch({ ...base(), 'GET /api/dashboard': { body: DASH } })
    renderApp(<AppRoutes />, '/app')
    expect(await screen.findByRole('heading', { name: 'Welcome back, Asha' })).toBeInTheDocument()
    const overview = await screen.findByRole('region', { name: 'Overview' })
    expect(within(overview).getByText('12')).toBeInTheDocument()
    expect(within(overview).getByText('2 active · 1 archived')).toBeInTheDocument()
    expect(within(overview).getByText('1 not published yet')).toBeInTheDocument()
    expect(screen.getByText(/2 uploads in progress/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'broken.jpg' })).toHaveAttribute('href', '/app/events/e1/processing')
    expect(screen.queryByText(/revenue|views|downloads/i)).not.toBeInTheDocument() // nothing from later phases
    const storage = screen.getByRole('link', { name: 'Storage summary' })
    expect(storage).toHaveAttribute('href', '/app/storage')
    expect(within(storage).getByText('TOTAL STORAGE:')).toBeInTheDocument()
    expect(within(storage).getByText('No limit set')).toBeInTheDocument()
    expect(within(storage).getByText('MEDIA USED:')).toBeInTheDocument()
    expect(within(storage).getByText('2 KB')).toBeInTheDocument()
    expect(within(storage).getByText('FREE SPACE:')).toBeInTheDocument()
    expect(within(storage).getByText('Unlimited')).toBeInTheDocument()
  })

  it('shows total storage, media used percentage, and free space percentage when a quota is set', async () => {
    mockFetch({
      ...base(),
      'GET /api/dashboard': { body: DASH },
      'GET /api/account/usage': {
        body: { total_bytes: 641, organizations: [{ org_id: 'o1', total_bytes: 641, quota_bytes: 1000 }] },
      },
    })
    renderApp(<AppRoutes />, '/app')
    const storage = await screen.findByRole('link', { name: 'Storage summary' })
    expect(await within(storage).findByText('1000 B')).toBeInTheDocument()
    expect(within(storage).getByText('641 B (64.1%)')).toBeInTheDocument()
    expect(within(storage).getByText('359 B (35.9%)')).toBeInTheDocument()
  })
})

describe('event creation wizard', () => {
  it('needs only a name and goes to the new event’s control center', async () => {
    const user = userEvent.setup()
    const { calls } = mockFetch({
      ...base(),
      'POST /api/events': ({ body }: { body: unknown }) => ({ status: 201, body: ev('e5', JSON.parse(body as string).name) }),
      'GET /api/events/e5': { body: ev('e5', 'Quick shoot') },
      'GET /api/events/e5/team': { body: { members: [], candidates: [], can_manage: true } },
      'GET /api/events/e5/albums': { body: [] },
      'GET /api/events/e5/processing': { body: { assets: {}, jobs: {}, faces_indexed: 0, face_search_enabled: false } },
      'GET /api/events/e5/assets': { body: { total: 0, items: [] } },
      'GET /api/events': { body: [] },
    })
    renderApp(<AppRoutes />, '/app/events/new')
    const next = await screen.findByRole('button', { name: 'Next' })
    expect(next).toBeDisabled()
    await user.type(screen.getByLabelText('Event name'), 'Quick shoot')
    expect(next).toBeEnabled()
    await user.click(screen.getByRole('button', { name: 'Create without client details' }))
    expect(await screen.findByText('EVENT CONTROL CENTER')).toBeInTheDocument()
    const post = calls.find((c) => c.key === 'POST /api/events')!
    const sent = JSON.parse(post.body as string)
    expect(sent.name).toBe('Quick shoot')
    expect(sent.client_name).toBeUndefined() // optional fields are left out, not sent blank
    expect(calls.some((c) => c.key.includes('/api/ai/'))).toBe(false) // no AI request during creation
  })

  it('takes optional client details and team members in step 2', async () => {
    const user = userEvent.setup()
    const { calls } = mockFetch({
      ...base(),
      'GET /api/workspaces/o1/members': { body: [
        { user_id: 'u1', email: 'asha@example.com', display_name: 'Asha Rao', role: 'owner', role_label: 'Owner', is_you: true, joined_at: '', you_can_manage: false },
        { user_id: 'u7', email: 'ben@example.com', display_name: 'Ben Lee', role: 'collaborator', role_label: 'Collaborator', is_you: false, joined_at: '', you_can_manage: true },
      ] },
      'POST /api/events': { status: 201, body: ev('e6', 'Gala') },
      'GET /api/events/e6': { body: ev('e6', 'Gala') },
      'GET /api/events/e6/team': { body: { members: [], candidates: [], can_manage: true } },
      'GET /api/events/e6/albums': { body: [] },
      'GET /api/events/e6/processing': { body: { assets: {}, jobs: {}, faces_indexed: 0, face_search_enabled: false } },
      'GET /api/events/e6/assets': { body: { total: 0, items: [] } },
    })
    renderApp(<AppRoutes />, '/app/events/new')
    await user.type(await screen.findByLabelText('Event name'), 'Gala')
    await user.click(screen.getByRole('button', { name: 'Next' }))
    await user.type(await screen.findByLabelText('Client or organiser name'), 'Priya')
    expect(await screen.findByRole('checkbox', { name: /Ben Lee/ })).toBeInTheDocument()
    expect(screen.queryByRole('checkbox', { name: /Asha Rao/ })).not.toBeInTheDocument() // you are always on your own event
    await user.click(screen.getByRole('checkbox', { name: /Ben Lee/ }))
    await user.click(screen.getByRole('button', { name: 'Create event' }))
    await screen.findByText('EVENT CONTROL CENTER')
    const sent = JSON.parse(calls.find((c) => c.key === 'POST /api/events')!.body as string)
    expect(sent).toMatchObject({ name: 'Gala', client_name: 'Priya', assign_user_ids: ['u7'] })
  })

  it('offers a description template when AI is not available, and saves nothing until used', async () => {
    const user = userEvent.setup()
    const { calls } = mockFetch({
      ...base(),
      'POST /api/ai/event-description': {
        body: { description: 'Relive the wedding through the photographs.', source: 'template', notice: 'AI assistance is not set up on this installation, so a ready-made template is shown.' },
      },
    })
    renderApp(<AppRoutes />, '/app/events/new')
    await user.type(await screen.findByLabelText('Event name'), 'Wedding')
    await user.click(screen.getByText('Help me write this'))
    await user.click(screen.getByRole('button', { name: 'Suggest a description' }))
    expect(await screen.findByText(/ready-made template is shown/)).toBeInTheDocument()
    expect(screen.getByLabelText('Description (optional)')).toHaveValue('') // not applied automatically
    await user.click(screen.getByRole('button', { name: 'Use this text' }))
    expect(screen.getByLabelText('Description (optional)')).toHaveValue('Relive the wedding through the photographs.')
    expect(calls.some((c) => c.key === 'POST /api/events')).toBe(false)
  })
})

describe('events list', () => {
  const list = [
    ev('e1', 'Priya & Arjun', { published: true, asset_count: 12, album_count: 3, event_date: '2027-02-10' }),
    ev('e2', 'Kabir birthday', { event_type: 'birthday', location: 'Pune', event_date: '2027-05-01', last_activity_at: '2026-12-09T00:00:00Z' }),
    ev('e3', 'Old gala', { state: 'archived', event_date: '2025-01-01', event_type: 'corporate' }),
  ]
  it('tells archived, not published and published apart, filters, sorts and switches layout', async () => {
    const user = userEvent.setup()
    mockFetch({ ...base(), 'GET /api/events': { body: list } })
    renderApp(<AppRoutes />, '/app/events')
    await screen.findByRole('heading', { name: 'Kabir birthday' })
    const cards = () => screen.getAllByRole('heading', { level: 2 }).map((h) => h.textContent)
    expect(cards()).toEqual(['Kabir birthday', 'Priya & Arjun', 'Old gala']) // most recent activity first
    expect(screen.getAllByText('Published').length).toBeGreaterThan(0)
    expect(screen.getAllByText('Not published').length).toBeGreaterThan(0)
    expect(screen.getAllByText('Archived').length).toBeGreaterThan(0)
    await user.click(screen.getByRole('combobox', { name: 'Status' }))
    await user.click(screen.getByRole('option', { name: 'Not published' }))
    expect(cards()).toEqual(['Kabir birthday'])
    await user.click(screen.getByRole('combobox', { name: 'Status' }))
    await user.click(screen.getByRole('option', { name: 'All events' }))
    await user.type(screen.getByLabelText('Search events'), 'pune') // matches the place, not the name
    expect(cards()).toEqual(['Kabir birthday'])
    await user.clear(screen.getByLabelText('Search events'))
    await user.click(screen.getByRole('button', { name: 'List' }))
    expect(screen.getByRole('button', { name: 'List' })).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getAllByRole('button', { name: /^Archive…|^Restore/ }).length).toBe(3)
  })

  it('archives only after confirmation, and restoring says it is not published again', async () => {
    const user = userEvent.setup()
    const { calls } = mockFetch({
      ...base(),
      'GET /api/events': { body: [ev('e2', 'Kabir birthday'), ev('e3', 'Old gala', { state: 'archived' })] },
      'PATCH /api/events/e2': { body: ev('e2', 'Kabir birthday', { state: 'archived' }) },
      'PATCH /api/events/e3': { body: ev('e3', 'Old gala') },
    })
    const patches = (id: string) => calls.filter((c) => c.key === `PATCH /api/events/${id}`).map((c) => JSON.parse(c.body as string))
    renderApp(<AppRoutes />, '/app/events')
    await user.click(await screen.findByRole('button', { name: 'Actions for Kabir birthday' }))
    await user.click(screen.getByRole('button', { name: 'Archive…' }))
    const dialog = await screen.findByRole('dialog')
    expect(patches('e2')).toEqual([]) // asking is not doing
    await user.click(within(dialog).getByRole('button', { name: 'Archive event' }))
    await waitFor(() => expect(patches('e2')).toEqual([{ state: 'archived' }]))
    await user.click(await screen.findByRole('button', { name: 'Actions for Old gala' }))
    await user.click(screen.getByRole('button', { name: 'Restore' }))
    await waitFor(() => expect(patches('e3')).toEqual([{ state: 'active' }]))
    expect(await screen.findByText(/It is not published until you share a link/)).toBeInTheDocument()
  })

  it('shows an assigned collaborator only the events they were given, with no create button', async () => {
    mockFetch({ ...base('collaborator'), 'GET /api/events': { body: [ev('e1', 'Assigned one', { my_role: 'collaborator', access: COLLAB })] } })
    renderApp(<AppRoutes />, '/app/events')
    expect(await screen.findByRole('heading', { name: 'Assigned one' })).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: /New event/ })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Archive/ })).not.toBeInTheDocument()
  })
})

describe('event control center', () => {
  const eventRoutes = (event: ReturnType<typeof ev>, role: R = 'owner', extra = {}) => ({
    ...base(role),
    [`GET /api/events/${event.id}`]: { body: event },
    [`GET /api/events/${event.id}/team`]: { body: { members: [], candidates: [], can_manage: role === 'owner' } },
    [`GET /api/events/${event.id}/albums`]: { body: [] },
    [`GET /api/events/${event.id}/processing`]: { body: { assets: { ready: 1 }, jobs: {}, faces_indexed: 0, face_search_enabled: false } },
    [`GET /api/events/${event.id}/assets`]: { body: { total: 0, items: [] } },
    ...extra,
  })
  it('gives an owner every section and a setup checklist that never blocks', async () => {
    mockFetch(eventRoutes(ev('e1', 'Priya & Arjun', { asset_count: 1 })))
    renderApp(<AppRoutes />, '/app/events/e1')
    const nav = await screen.findByRole('navigation', { name: 'Event sections' })
    for (const n of ['Overview', 'Photo Drive', 'Processing', 'AI Delivery', 'Albums', 'Sharing', 'Team & Clients', 'Activity', 'Settings'])
      expect(within(nav).getByRole('link', { name: n })).toBeInTheDocument()
    expect(await screen.findByText(/steps ready\. This is guidance only/)).toBeInTheDocument()
    for (const n of ['Event information', 'Cover photograph', 'Photo folders', 'Team assignment', 'Sharing configuration'])
      expect(screen.getByText(n)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /Upload photographs/ })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /Preview guest experience/ })).toBeInTheDocument()
  })

  it('shows an assigned collaborator only what the server allows', async () => {
    mockFetch(eventRoutes(ev('e1', 'Assigned', { my_role: 'collaborator', access: COLLAB }), 'collaborator'))
    renderApp(<AppRoutes />, '/app/events/e1')
    const nav = await screen.findByRole('navigation', { name: 'Event sections' })
    expect(within(nav).getAllByRole('link').map((a) => a.textContent)).toEqual(['Overview', 'Photo Drive', 'Processing', 'Albums', 'Collections', 'Team & Clients'])
    expect(screen.queryByRole('link', { name: /Share gallery/ })).not.toBeInTheDocument()
  })

  it('assigns and removes people on Team & Clients', async () => {
    const user = userEvent.setup()
    const person = (id: string, name: string, extra = {}) => ({ user_id: id, display_name: name, email: `${name.split(' ')[0].toLowerCase()}@example.com`, role: 'collaborator', role_label: 'Collaborator', access: 'assigned', assigned: false, is_you: false, ...extra })
    const { calls } = mockFetch(eventRoutes(ev('e1', 'Priya & Arjun'), 'owner', {
      'GET /api/events/e1/team': { body: { members: [person('u2', 'Dev Rao', { assigned: true })], candidates: [person('u3', 'Ben Lee')], can_manage: true } },
      'POST /api/events/e1/team': { status: 201, body: { assigned: true, created: true } },
      'DELETE /api/events/e1/team/u2': { status: 204 },
    }))
    renderApp(<AppRoutes />, '/app/events/e1/team')
    await user.click(await screen.findByRole('button', { name: 'Assign' }))
    await waitFor(() => expect(calls.find((c) => c.key === 'POST /api/events/e1/team')).toBeTruthy())
    expect(JSON.parse(calls.find((c) => c.key === 'POST /api/events/e1/team')!.body as string)).toEqual({ user_id: 'u3' })
    await user.click(screen.getByRole('button', { name: 'Remove' }))
    await waitFor(() => expect(calls.some((c) => c.key === 'DELETE /api/events/e1/team/u2')).toBe(true))
  })

  it('saves edited details, and hides archive/face matching from an organiser', async () => {
    const user = userEvent.setup()
    const org = ev('e1', 'Priya & Arjun', { my_role: 'organizer', access: ['event.view', 'assets.read', 'event.edit', 'sharing.manage'] })
    const { calls } = mockFetch(eventRoutes(org, 'organizer', { 'PATCH /api/events/e1': { body: { ...org, location: 'Goa' } } }))
    renderApp(<AppRoutes />, '/app/events/e1/settings')
    const loc = await screen.findByLabelText('Location')
    await user.clear(loc)
    await user.type(loc, 'Goa')
    await user.click(screen.getByRole('button', { name: 'Save changes' }))
    await waitFor(() => expect(calls.some((c) => c.key === 'PATCH /api/events/e1')).toBe(true))
    expect(JSON.parse(calls.find((c) => c.key === 'PATCH /api/events/e1')!.body as string)).toMatchObject({ location: 'Goa', name: 'Priya & Arjun' })
    expect(screen.queryByText(/Archive event/)).not.toBeInTheDocument()
    expect(screen.queryByText(/Face matching/)).not.toBeInTheDocument()
    expect(screen.queryByText(/Delete event/)).not.toBeInTheDocument()
  })

  it('creates only the suggested albums that were ticked, after review', async () => {
    const user = userEvent.setup()
    const { calls } = mockFetch(eventRoutes(ev('e1', 'Priya & Arjun'), 'owner', {
      'POST /api/ai/album-suggestions': { body: { albums: ['Haldi', 'Mehendi', 'Sangeet'], source: 'template', notice: 'AI assistance is not set up on this installation, so a ready-made template is shown.' } },
      'POST /api/events/e1/albums': ({ body }: { body: unknown }) => ({ status: 201, body: { id: 'a1', event_id: 'e1', title: JSON.parse(body as string).title, position: 1, asset_count: 0 } }),
    }))
    renderApp(<AppRoutes />, '/app/events/e1')
    await user.click(await screen.findByRole('button', { name: /Suggest albums/ }))
    const dialog = await screen.findByRole('dialog')
    await user.click(within(dialog).getByRole('button', { name: 'Suggest albums' }))
    await within(dialog).findByText(/ready-made template is shown/)
    expect(calls.some((c) => c.key === 'POST /api/events/e1/albums')).toBe(false) // nothing created yet
    await user.click(within(dialog).getByLabelText('Create “Mehendi”')) // untick one
    await user.click(within(dialog).getByRole('button', { name: /Create 2 albums/ }))
    await waitFor(() => expect(calls.filter((c) => c.key === 'POST /api/events/e1/albums').length).toBe(2))
    const titles = calls.filter((c) => c.key === 'POST /api/events/e1/albums').map((c) => JSON.parse(c.body as string).title)
    expect(titles).toEqual(['Haldi', 'Sangeet'])
  })

  it('defaults contact phone to India (+91), strips alphabets, refines descriptions within 3/day event limit, and shows success popup', async () => {
    const user = userEvent.setup()
    const baseEv = ev('e1', 'Anchetty BRM', { event_type: 'sports', location: 'Anchetty' })
    const { calls } = mockFetch(eventRoutes(baseEv, 'owner', {
      'GET /api/ai/status': { body: { configured: false, model: null, workspace_used_today: 0, workspace_limit_today: 10, message: null, event_desc_used_today: 1, event_desc_limit_today: 3, event_desc_remaining_today: 2 } },
      'POST /api/ai/event-description': { body: { description: 'Refined outdoor 10K community run in Anchetty.', source: 'template', notice: null, used_today: 2, limit_today: 3, remaining_today: 1 } },
      'PATCH /api/events/e1': { body: { ...baseEv, client_phone: '+91 9876543210', description: 'Refined outdoor 10K community run in Anchetty.' } },
    }))
    renderApp(<AppRoutes />, '/app/events/e1/settings')

    expect(await screen.findByText('2 of 3 free uses left today')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Country code' })).toHaveTextContent('+91')

    const phoneInput = screen.getByLabelText('Contact phone')
    await user.type(phoneInput, '98abc76543210xyz')
    expect(phoneInput).toHaveValue('9876543210')

    const desc = screen.getByLabelText('Description')
    await user.type(desc, '10k morning run, 400 runners')
    await user.click(screen.getByRole('button', { name: 'Refine / Rewrite' }))
    expect(await screen.findByText('1 of 3 free uses left today')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Use this text' }))
    expect(desc).toHaveValue('Refined outdoor 10K community run in Anchetty.')

    await user.click(screen.getByRole('button', { name: 'Save changes' }))
    expect(await screen.findByText('Changes saved successfully.')).toBeInTheDocument()
    expect(JSON.parse(calls.find((c) => c.key === 'PATCH /api/events/e1')!.body as string)).toMatchObject({
      client_phone: '+91 9876543210',
      description: 'Refined outdoor 10K community run in Anchetty.',
    })
  })
})
