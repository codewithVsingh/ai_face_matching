import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { AppRoutes } from '../App'
import { breadcrumbs } from '../components/layout/AppLayout'
import { queryClient } from '../lib/session'
import { forgetWorkspace } from '../lib/workspace'
import { mockFetch, renderApp } from './utils'

const CAPS = {
  owner: ['workspace.view', 'workspace.manage', 'team.view', 'team.manage', 'team.permissions', 'activity.view', 'events.create', 'galleries.create', 'events.write', 'storage.view', 'workspace.delete_data'],
  admin: ['workspace.view', 'workspace.manage', 'team.view', 'team.manage', 'activity.view', 'events.create', 'galleries.create', 'events.write', 'storage.view'],
  photographer: ['workspace.view', 'events.create', 'galleries.create', 'events.write', 'assets.upload', 'storage.view'],
  collaborator: ['workspace.view'],
} as const
type R = keyof typeof CAPS
const m = (id: string, name: string, role: R, extra: Record<string, unknown> = {}) => ({
  org_id: id,
  org_name: name,
  role,
  role_label: role[0].toUpperCase() + role.slice(1),
  onboarding_status: 'completed',
  logo_url: null,
  capabilities: [...CAPS[role]],
  ...extra,
})
const meOf = (...memberships: ReturnType<typeof m>[]) => ({
  id: 'u1',
  email: 'asha@example.com',
  display_name: 'Asha Rao',
  account_type: 'studio' as const,
  can_create_workspace: true,
  memberships,
})
const unauth = { status: 401, body: { detail: 'Not authenticated' } }
const profile = (id: string, name: string, extra: Record<string, unknown> = {}) => ({
  id, name, role: 'owner', role_label: 'Owner', capabilities: [...CAPS.owner], onboarding_status: 'completed', business_type: null,
  description: null, contact_email: null, contact_phone: null, website: null, location: null, social_links: {}, brand_color: null,
  timezone: null, interests: [], preferred_modules: [], logo_url: null, completeness: 25, missing: ['Logo', 'Website'], member_count: 2,
  created_at: '2026-01-01T00:00:00Z', ...extra,
})
const EMPTY_DASH = {
  events_total: 0, events_active: 0, events_archived: 0, events_published: 0, events_unpublished: 0, photos_total: 0, photos_ready: 0,
  photos_processing: 0, photos_failed: 0, photos_quarantined: 0, uploads_in_progress: 0, recent_events: [], upcoming_events: [], failed_assets: [],
}
/** requests every signed-in page makes; individual tests add or override */
const shellRoutes = (me: unknown) => ({
  'GET /api/auth/me': { body: me },
  'GET /api/notifications': { body: { items: [], unread: 0 } },
  'GET /api/account/usage': { body: { total_bytes: 0, organizations: [] } },
  'GET /api/events': { body: [] },
  'GET /api/dashboard': { body: EMPTY_DASH },
  'GET /api/activity': { body: { items: [], next_before: null } },
})

beforeEach(() => forgetWorkspace())
afterEach(() => {
  vi.unstubAllGlobals()
  queryClient.clear()
})

describe('application shell', () => {
  it('shows management items only to roles that may use them, and marks planned modules as not available', async () => {
    mockFetch({ ...shellRoutes(meOf(m('o1', 'Rao Studio', 'photographer'))), 'GET /api/workspaces/o1': { body: profile('o1', 'Rao Studio') } })
    renderApp(<AppRoutes />, '/app')
    const nav = await screen.findByRole('navigation', { name: 'Main' })
    expect(within(nav).getByRole('link', { name: 'Events' })).toBeInTheDocument()
    expect(within(nav).getByRole('link', { name: 'Storage' })).toBeInTheDocument()
    expect(within(nav).queryByRole('link', { name: 'Team' })).not.toBeInTheDocument()
    expect(within(nav).queryByRole('link', { name: 'Activity' })).not.toBeInTheDocument()
    // Galleries became real in Phase 15; later-phase modules are listed but are not links
    expect(within(nav).getByRole('link', { name: 'Galleries' })).toHaveAttribute('href', '/app/galleries')
    expect(within(nav).queryByRole('link', { name: /Studio CRM/ })).not.toBeInTheDocument()
    expect(within(nav).getByText('Studio CRM').closest('[aria-disabled="true"]')).not.toBeNull()
  })

  it('gives owners the team, brand and activity entries', async () => {
    mockFetch({ ...shellRoutes(meOf(m('o1', 'Rao Studio', 'owner'))), 'GET /api/workspaces/o1': { body: profile('o1', 'Rao Studio') } })
    renderApp(<AppRoutes />, '/app')
    const nav = await screen.findByRole('navigation', { name: 'Main' })
    for (const name of ['Home', 'Events', 'Team', 'Storage', 'Brand', 'Activity', 'Subscription', 'Settings', 'Help & Support'])
      expect(within(nav).getByRole('link', { name })).toBeInTheDocument()
  })

  it('tells collaborators honestly when no event is assigned to them yet', async () => {
    mockFetch(shellRoutes(meOf(m('o1', 'Rao Studio', 'collaborator'))))
    renderApp(<AppRoutes />, '/app')
    expect(await screen.findByText(/No events are assigned to you yet/)).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: /Create event/ })).not.toBeInTheDocument()
  })

  it('builds breadcrumbs from the address', () => {
    expect(breadcrumbs('/app/settings/security').map((c) => c.label)).toEqual(['Home', 'Settings', 'Security'])
    expect(breadcrumbs('/app/events/abc-123/albums').map((c) => c.label)).toEqual(['Home', 'Events', 'Event'])
  })

  it('keeps the brand visible in the header when collapsing the sidebar from its edge arrow', async () => {
    mockFetch({ ...shellRoutes(meOf(m('o1', 'Rao Studio', 'owner'))), 'GET /api/workspaces/o1': { body: profile('o1', 'Rao Studio') } })
    renderApp(<AppRoutes />, '/app')
    const header = await screen.findByRole('banner')
    expect(within(header).getByText('EventLens')).toBeInTheDocument()
    const sidebar = screen.getByRole('complementary', { name: 'Workspace sidebar' })
    const toggle = within(sidebar).getByRole('button', { name: 'Collapse sidebar' })
    await userEvent.click(toggle)
    expect(within(sidebar).getByRole('button', { name: 'Expand sidebar' })).toHaveAttribute('aria-pressed', 'true')
    expect(within(header).getByText('EventLens')).toBeVisible()
  })
})

describe('workspaces', () => {
  it('switching sends the new workspace id and shows none of the previous workspace data', async () => {
    const me = meOf(m('o1', 'Rao Studio', 'owner'), m('o2', 'Second Studio', 'owner'))
    const mock = mockFetch({
      ...shellRoutes(me),
      'GET /api/events': ({ headers }) => ({
        body: headers['X-Workspace-Id'] === 'o2'
          ? [{ id: 'e2', org_id: 'o2', name: 'Second wedding', event_date: null, state: 'active', face_search_enabled: false, watermark_text: null, created_at: '', asset_count: 0 }]
          : [{ id: 'e1', org_id: 'o1', name: 'First wedding', event_date: null, state: 'active', face_search_enabled: false, watermark_text: null, created_at: '', asset_count: 0 }],
      }),
    })
    renderApp(<AppRoutes />, '/app/events')
    expect(await screen.findByText('First wedding')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: /Workspace: Rao Studio/ }))
    await userEvent.click(screen.getByRole('button', { name: /Second Studio/ }))
    await userEvent.click(await screen.findByRole('link', { name: 'Events' }))
    expect(await screen.findByText('Second wedding')).toBeInTheDocument()
    expect(screen.queryByText('First wedding')).not.toBeInTheDocument()
    expect(mock.calls.some((c) => c.key === 'GET /api/events' && c.headers['X-Workspace-Id'] === 'o2')).toBe(true)
  })

  it('creates a workspace from the switcher and starts its set-up', async () => {
    const me = meOf(m('o1', 'Rao Studio', 'owner'))
    const created = profile('o3', 'New Studio', { onboarding_status: 'pending' })
    let signed = me
    const mock = mockFetch({
      ...shellRoutes(me),
      'GET /api/auth/me': () => ({ body: signed }),
      'POST /api/workspaces': () => {
        signed = meOf(m('o1', 'Rao Studio', 'owner'), m('o3', 'New Studio', 'owner', { onboarding_status: 'pending' }))
        return { status: 201, body: created }
      },
      'GET /api/workspaces/o3': { body: created },
    })
    renderApp(<AppRoutes />, '/app')
    await userEvent.click(await screen.findByRole('button', { name: /Workspace: Rao Studio/ }))
    await userEvent.click(screen.getByRole('button', { name: 'Create workspace' }))
    await userEvent.type(await screen.findByLabelText('Workspace name'), 'New Studio')
    await userEvent.click(screen.getByRole('button', { name: 'Create workspace', hidden: false }))
    expect(await screen.findByRole('heading', { name: 'About your business' })).toBeInTheDocument()
    expect(JSON.parse(String(mock.calls.find((c) => c.key === 'POST /api/workspaces')?.body))).toMatchObject({ name: 'New Studio' })
  })

  it('locks Create workspace for individual photographers and shows the upgrade prompt', async () => {
    const me = { ...meOf(m('o1', 'Rao Studio', 'owner')), account_type: 'photographer' as const, can_create_workspace: false }
    mockFetch(shellRoutes(me))
    renderApp(<AppRoutes />, '/app')
    await userEvent.click(await screen.findByRole('button', { name: /Workspace: Rao Studio/ }))
    const createBtn = screen.getByRole('button', { name: /Create workspace/i })
    expect(createBtn).toHaveAttribute('aria-disabled', 'true')
    await userEvent.click(createBtn)
    expect(await screen.findByRole('heading', { name: 'Additional workspaces require an upgrade' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'View subscription' })).toBeInTheDocument()
  })
})

describe('onboarding', () => {
  const pending = meOf(m('o1', 'Rao Studio', 'owner', { onboarding_status: 'pending' }))

  it('sends a new owner to the short set-up, saves a step, and lets them skip for good', async () => {
    let status = 'pending'
    const mock = mockFetch({
      ...shellRoutes(pending),
      'GET /api/auth/me': () => ({ body: meOf(m('o1', 'Rao Studio', 'owner', { onboarding_status: status })) }),
      'GET /api/workspaces/o1': () => ({ body: profile('o1', 'Rao Studio', { onboarding_status: status }) }),
      'PATCH /api/workspaces/o1': ({ body }) => ({ body: profile('o1', JSON.parse(String(body)).name ?? 'Rao Studio') }),
      'POST /api/workspaces/o1/onboarding': () => {
        status = 'skipped'
        return { body: profile('o1', 'Rao Studio', { onboarding_status: 'skipped' }) }
      },
    })
    renderApp(<AppRoutes />, '/app')
    expect(await screen.findByRole('heading', { name: 'About your business' })).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Continue' }))
    expect(await screen.findByRole('heading', { name: 'Contact details' })).toBeInTheDocument()
    expect(mock.calls.some((c) => c.key === 'PATCH /api/workspaces/o1')).toBe(true)
    await userEvent.click(screen.getByRole('button', { name: 'Skip for now' }))
    expect(await screen.findByRole('heading', { name: /^Welcome back/ })).toBeInTheDocument()
    expect(JSON.parse(String(mock.calls.find((c) => c.key === 'POST /api/workspaces/o1/onboarding')?.body))).toEqual({ status: 'skipped' })
  })

  it('is never shown again once it is done, and never forced on existing accounts', async () => {
    mockFetch({ ...shellRoutes(meOf(m('o1', 'Rao Studio', 'owner'))), 'GET /api/workspaces/o1': { body: profile('o1', 'Rao Studio') } })
    renderApp(<AppRoutes />, '/welcome')
    expect(await screen.findByRole('heading', { name: /^Welcome back/ })).toBeInTheDocument()
  })
})

describe('team', () => {
  const owner = meOf(m('o1', 'Rao Studio', 'owner'))
  const matrix = {
    you: 'owner',
    roles: [
      { role: 'owner', label: 'Owner', summary: 'Everything.', capabilities: [] },
      { role: 'photographer', label: 'Photographer', summary: 'Events and photos.', capabilities: [] },
    ],
    assignable_by_you: ['admin', 'photographer', 'collaborator', 'organizer'],
  }
  const members = [
    { user_id: 'u1', email: 'asha@example.com', display_name: 'Asha Rao', role: 'owner', role_label: 'Owner', joined_at: '2026-01-01T00:00:00Z', is_you: true, you_can_manage: false },
    { user_id: 'u2', email: 'ben@example.com', display_name: 'Ben Lee', role: 'photographer', role_label: 'Photographer', joined_at: '2026-01-02T00:00:00Z', is_you: false, you_can_manage: true },
  ]

  it('lets an owner invite someone and shows the one-time link without claiming an e-mail was sent', async () => {
    const mock = mockFetch({
      ...shellRoutes(owner),
      'GET /api/workspaces/o1/members': { body: members },
      'GET /api/workspaces/o1/invitations': { body: [] },
      'GET /api/workspaces/o1/permissions': { body: matrix },
      'POST /api/workspaces/o1/invitations': {
        status: 201,
        body: { id: 'i1', email: 'cara@example.com', role: 'photographer', role_label: 'Photographer', created_at: '', expires_at: '2026-02-01T00:00:00Z', expired: false, invited_by: 'Asha Rao', token: 'tok-synthetic', accept_path: '/invite/tok-synthetic', delivery: 'link' },
      },
    })
    renderApp(<AppRoutes />, '/app/team')
    expect((await screen.findAllByText('Ben Lee')).length).toBeGreaterThan(0)
    await userEvent.click(await screen.findByRole('button', { name: 'Invite member' }))
    await userEvent.type(screen.getByLabelText('E-mail address'), 'cara@example.com')
    await userEvent.click(screen.getByRole('button', { name: 'Create invitation' }))
    expect(await screen.findByText(/No e-mail was sent/)).toBeInTheDocument()
    expect(screen.getByLabelText('Invitation link')).toHaveValue(`${window.location.origin}/invite/tok-synthetic`)
    expect(JSON.parse(String(mock.calls.find((c) => c.key === 'POST /api/workspaces/o1/invitations')?.body))).toEqual({ email: 'cara@example.com', role: 'photographer' })
  })

  it('removes a member only after confirmation', async () => {
    const mock = mockFetch({
      ...shellRoutes(owner),
      'GET /api/workspaces/o1/members': { body: members },
      'GET /api/workspaces/o1/invitations': { body: [] },
      'GET /api/workspaces/o1/permissions': { body: matrix },
      'DELETE /api/workspaces/o1/members/u2': { status: 204 },
    })
    renderApp(<AppRoutes />, '/app/team')
    await userEvent.click(await screen.findByRole('button', { name: /Remove\s*Ben Lee/ }))
    expect(mock.calls.some((c) => c.key.startsWith('DELETE'))).toBe(false)
    await userEvent.click(await screen.findByRole('button', { name: 'Remove from workspace' }))
    await waitFor(() => expect(mock.calls.some((c) => c.key === 'DELETE /api/workspaces/o1/members/u2')).toBe(true))
  })

  it('shows a permission message, and asks the server for nothing, to roles without team access', async () => {
    const mock = mockFetch({ ...shellRoutes(meOf(m('o1', 'Rao Studio', 'photographer'))), 'GET /api/workspaces/o1/permissions': { body: { ...matrix, you: 'photographer', assignable_by_you: [] } } })
    renderApp(<AppRoutes />, '/app/team')
    expect(await screen.findByText(/Team management is not part of your role/)).toBeInTheDocument()
    expect(mock.calls.some((c) => c.key.includes('/members') || c.key.includes('/invitations'))).toBe(false)
  })

  it('lets a Studio owner edit granular member feature permissions', async () => {
    const groups = [
      {
        id: 'photos',
        label: 'Photos & Albums',
        items: [{ key: 'assets.upload', label: 'Upload photos', description: 'Upload new photos.' }],
      },
    ]
    const mock = mockFetch({
      ...shellRoutes(owner),
      'GET /api/workspaces/o1/members': { body: members.map((x) => ({ ...x, permissions: [] })) },
      'GET /api/workspaces/o1/invitations': { body: [] },
      'GET /api/workspaces/o1/permissions': { body: { ...matrix, can_edit_permissions: true, groups } },
      'PATCH /api/workspaces/o1/members/u2/permissions': { body: { ...members[1], permissions: ['assets.upload'] } },
    })
    renderApp(<AppRoutes />, '/app/team')
    await userEvent.click(await screen.findByRole('button', { name: 'Permissions' }))
    const dialog = await screen.findByRole('dialog', { name: /Feature permissions · Ben Lee/ })
    await userEvent.click(within(dialog).getByRole('switch', { name: 'Upload photos permission' }))
    await userEvent.click(within(dialog).getByRole('button', { name: /Save permissions \(1 enabled\)/ }))
    await waitFor(() =>
      expect(JSON.parse(String(mock.calls.find((c) => c.key === 'PATCH /api/workspaces/o1/members/u2/permissions')?.body))).toEqual({
        permissions: ['assets.upload'],
      }),
    )
  })
})

describe('invitation page', () => {
  const preview = { workspace_name: 'Rao Studio', role: 'photographer', role_label: 'Photographer', email_hint: 'c**a@example.com', expires_at: '2026-02-01T00:00:00Z', account_exists: false }

  it('offers sign-in or registration to a signed-out visitor', async () => {
    mockFetch({ 'GET /api/auth/me': unauth, 'GET /api/invitations/tok': { body: preview } })
    renderApp(<AppRoutes />, '/invite/tok')
    expect(await screen.findByText(/invited to join/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Create an account' })).toHaveAttribute('href', '/register?invite=tok')
    expect(screen.queryByRole('button', { name: /Accept/ })).not.toBeInTheDocument()
  })

  it('accepts as the signed-in person and opens the joined workspace', async () => {
    let me = meOf(m('o1', 'My Studio', 'owner'))
    const mock = mockFetch({
      ...shellRoutes(me),
      'GET /api/auth/me': () => ({ body: me }),
      'GET /api/invitations/tok': { body: preview },
      'POST /api/invitations/tok/accept': () => {
        me = meOf(m('o1', 'My Studio', 'owner'), m('o9', 'Rao Studio', 'photographer'))
        return { body: profile('o9', 'Rao Studio', { role: 'photographer' }) }
      },
      'GET /api/workspaces/o9': { body: profile('o9', 'Rao Studio', { role: 'photographer' }) },
    })
    renderApp(<AppRoutes />, '/invite/tok')
    await userEvent.click(await screen.findByRole('button', { name: /Accept and join Rao Studio/ }))
    expect(await screen.findByRole('button', { name: /Workspace: Rao Studio/ })).toBeInTheDocument()
    expect(mock.calls.some((c) => c.key === 'POST /api/invitations/tok/accept')).toBe(true)
  })

  it('explains a used, cancelled or expired link without revealing which', async () => {
    mockFetch({ 'GET /api/auth/me': unauth, 'GET /api/invitations/old': { status: 410, body: { detail: 'gone' } } })
    renderApp(<AppRoutes />, '/invite/old')
    expect(await screen.findByText(/already been used, was cancelled, or has expired/)).toBeInTheDocument()
  })
})

describe('registration', () => {
  it('sends the chosen account type', async () => {
    const mock = mockFetch({ 'GET /api/auth/me': unauth, 'POST /api/auth/register': { status: 201, body: meOf(m('o1', 'Rao Studio', 'owner', { onboarding_status: 'pending' })) } })
    renderApp(<AppRoutes />, '/register')
    await userEvent.click(await screen.findByRole('radio', { name: /Photography studio/ }))
    await userEvent.type(screen.getByLabelText('Your name'), 'Asha Rao')
    await userEvent.type(screen.getByLabelText(/Studio or organisation/), 'Rao Studio')
    await userEvent.type(screen.getByLabelText('Email'), 'asha@example.com')
    await userEvent.type(screen.getByLabelText('Password'), 'a long enough passphrase')
    await userEvent.click(screen.getByRole('button', { name: 'Create account' }))
    await waitFor(() => expect(mock.calls.some((c) => c.key === 'POST /api/auth/register')).toBe(true))
    expect(JSON.parse(String(mock.calls.find((c) => c.key === 'POST /api/auth/register')?.body))).toMatchObject({ account_type: 'studio', org_name: 'Rao Studio' })
  })

  it('registers through an invitation without asking for a studio', async () => {
    const mock = mockFetch({
      'GET /api/auth/me': unauth,
      'GET /api/invitations/tok': { body: { workspace_name: 'Rao Studio', role: 'photographer', role_label: 'Photographer', email_hint: 'c**a@example.com', expires_at: '', account_exists: false } },
      'POST /api/auth/register': { status: 201, body: meOf(m('o1', 'Rao Studio', 'photographer')) },
    })
    renderApp(<AppRoutes />, '/register?invite=tok')
    expect(await screen.findByText(/Joining/)).toBeInTheDocument()
    expect(screen.queryByLabelText(/Studio or organisation/)).not.toBeInTheDocument()
    await userEvent.type(screen.getByLabelText('Your name'), 'Cara')
    await userEvent.type(screen.getByLabelText('Email'), 'cara@example.com')
    await userEvent.type(screen.getByLabelText('Password'), 'a long enough passphrase')
    await userEvent.click(screen.getByRole('button', { name: 'Create account' }))
    await waitFor(() => expect(mock.calls.some((c) => c.key === 'POST /api/auth/register')).toBe(true))
    const sent = JSON.parse(String(mock.calls.find((c) => c.key === 'POST /api/auth/register')?.body))
    expect(sent.invite_token).toBe('tok')
    expect(sent.account_type).toBeUndefined()
  })
})

describe('settings and notifications', () => {
  const owner = meOf(m('o1', 'Rao Studio', 'owner'))

  it('lists sessions, signs one out, and shows the current browser as such', async () => {
    const sessions = [
      { id: 's1', label: 'Chrome on Windows', created_at: '2026-01-01T00:00:00Z', expires_at: '2026-02-01T00:00:00Z', current: true },
      { id: 's2', label: 'Safari on iPhone', created_at: '2026-01-02T00:00:00Z', expires_at: '2026-02-01T00:00:00Z', current: false },
    ]
    const mock = mockFetch({ ...shellRoutes(owner), 'GET /api/account/sessions': { body: sessions }, 'DELETE /api/account/sessions/s2': { status: 204 } })
    renderApp(<AppRoutes />, '/app/settings/security')
    expect(await screen.findByText('This browser')).toBeInTheDocument()
    await userEvent.click(await screen.findByRole('button', { name: /Sign out\s*Safari on iPhone/ }))
    await waitFor(() => expect(mock.calls.some((c) => c.key === 'DELETE /api/account/sessions/s2')).toBe(true))
  })

  it('saves a notification preference', async () => {
    const mock = mockFetch({
      ...shellRoutes(owner),
      'GET /api/account/preferences': { body: { notifications: { team: true, uploads: true, system: true }, email: { team: true, uploads: false, system: true }, email_configured: false, timezone: null, categories: { team: 'Team and members', uploads: 'Photos and uploads', system: 'Workspace and system' } } },
      'PATCH /api/account/preferences': { body: { notifications: { team: true, uploads: false, system: true }, email: { team: true, uploads: false, system: true }, email_configured: false, timezone: null, categories: { team: 'Team and members', uploads: 'Photos and uploads', system: 'Workspace and system' } } },
    })
    renderApp(<AppRoutes />, '/app/settings/notifications')
    await userEvent.click(await screen.findByRole('checkbox', { name: /Uploads: in the app/ }))
    await waitFor(() => expect(mock.calls.some((c) => c.key === 'PATCH /api/account/preferences')).toBe(true))
    expect(JSON.parse(String(mock.calls.find((c) => c.key === 'PATCH /api/account/preferences')?.body))).toEqual({ notifications: { uploads: false } })
  })

  it('shows the unread count on the bell and marks a notification read when it is opened', async () => {
    const item = { id: 'n1', org_id: 'o1', org_name: 'Rao Studio', kind: 'team.joined', title: 'Ben joined the team', body: null, link: '/app/team', created_at: '2026-01-01T00:00:00Z', read: false }
    const mock = mockFetch({
      ...shellRoutes(owner),
      'GET /api/notifications': { body: { items: [item], unread: 1 } },
      'POST /api/notifications/n1/read': { status: 204 },
      'GET /api/workspaces/o1/members': { body: [] },
      'GET /api/workspaces/o1/invitations': { body: [] },
      'GET /api/workspaces/o1/permissions': { body: { you: 'owner', roles: [], assignable_by_you: [] } },
    })
    renderApp(<AppRoutes />, '/app')
    await userEvent.click(await screen.findByRole('button', { name: 'Notifications, 1 unread' }))
    await userEvent.click(await screen.findByRole('button', { name: /Ben joined the team/ }))
    await waitFor(() => expect(mock.calls.some((c) => c.key === 'POST /api/notifications/n1/read')).toBe(true))
    expect(await screen.findByRole('heading', { name: 'Team' })).toBeInTheDocument()
  })

  it('is honest that no support contact is configured', async () => {
    mockFetch({ ...shellRoutes(owner), 'GET /api/support': { body: { configured: false, email: null, message: 'No support e-mail is configured for this installation yet.' } } })
    renderApp(<AppRoutes />, '/app/help')
    expect(await screen.findByText(/No support e-mail is configured/)).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: /@/ })).not.toBeInTheDocument()
  })
})

describe('brand', () => {
  it('saves the studio profile, and is read-only for roles that may not edit it', async () => {
    const ws = profile('o1', 'Rao Studio')
    const mock = mockFetch({
      ...shellRoutes(meOf(m('o1', 'Rao Studio', 'owner'))),
      'GET /api/workspaces/o1': { body: ws },
      'PATCH /api/workspaces/o1': ({ body }) => ({ body: { ...ws, ...JSON.parse(String(body)) } }),
    })
    renderApp(<AppRoutes />, '/app/brand')
    const about = await screen.findByLabelText('About your studio')
    await userEvent.type(about, 'Weddings and portraits')
    await userEvent.click(screen.getByRole('button', { name: 'Save studio profile' }))
    expect(await screen.findByText('Studio profile saved.')).toBeInTheDocument()
    expect(JSON.parse(String(mock.calls.find((c) => c.key === 'PATCH /api/workspaces/o1')?.body))).toMatchObject({ description: 'Weddings and portraits' })
  })

  it('does not offer saving to a photographer', async () => {
    mockFetch({ ...shellRoutes(meOf(m('o1', 'Rao Studio', 'photographer'))), 'GET /api/workspaces/o1': { body: profile('o1', 'Rao Studio', { role: 'photographer' }) } })
    renderApp(<AppRoutes />, '/app/brand')
    expect(await screen.findByLabelText('About your studio')).toBeDisabled()
    expect(screen.queryByRole('button', { name: 'Save studio profile' })).not.toBeInTheDocument()
  })
})
