/** 22.7 (platform items): unsaved-work guard, time-limited and bulk assignment, hidden studio details, notification browsers. */
import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { Link, Outlet, Route, Routes } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { MessagingCard } from '../features/account/MessagingCards'
import { GuestVisibilityFields, patchFrom } from '../features/workspace/ProfileFields'
import type { ProfileDraft } from '../features/workspace/ProfileFields'
import { useUnsavedGuard } from '../lib/unsavedGuard'
import { queryClient } from '../lib/session'
import EventTeamPage from '../pages/app/EventTeam'
import { BulkAssignDialog } from '../pages/app/Team'
import { mockFetch, renderApp } from './utils'

afterEach(() => {
  vi.unstubAllGlobals()
  queryClient.clear()
})

function Editor({ dirty }: { dirty: boolean }) {
  const guard = useUnsavedGuard(dirty)
  return (
    <div>
      {guard}
      <Link to="/elsewhere">Other page</Link>
    </div>
  )
}

describe('the unsaved-work guard', () => {
  it('asks before a link throws unsaved work away, and lets you stay', async () => {
    const user = userEvent.setup()
    renderApp(
      <Routes>
        <Route path="/" element={<Editor dirty />} />
        <Route path="/elsewhere" element={<p>Elsewhere</p>} />
      </Routes>,
    )
    await user.click(screen.getByRole('link', { name: 'Other page' }))
    expect(await screen.findByText('Leave without saving?')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Stay here' }))
    expect(screen.queryByText('Elsewhere')).toBeNull()
  })

  it('leaves when you confirm', async () => {
    const user = userEvent.setup()
    renderApp(
      <Routes>
        <Route path="/" element={<Editor dirty />} />
        <Route path="/elsewhere" element={<p>Elsewhere</p>} />
      </Routes>,
    )
    await user.click(screen.getByRole('link', { name: 'Other page' }))
    await user.click(await screen.findByRole('button', { name: /Leave/ }))
    expect(await screen.findByText('Elsewhere')).toBeInTheDocument()
  })

  it('does not interfere when nothing is unsaved', async () => {
    const user = userEvent.setup()
    renderApp(
      <Routes>
        <Route path="/" element={<Editor dirty={false} />} />
        <Route path="/elsewhere" element={<p>Elsewhere</p>} />
      </Routes>,
    )
    await user.click(screen.getByRole('link', { name: 'Other page' }))
    expect(await screen.findByText('Elsewhere')).toBeInTheDocument()
  })
})

const team = (over: object = {}) => ({
  can_manage: true,
  members: [
    { user_id: 'u9', display_name: 'Dev', email: 'dev@example.com', role: 'collaborator', role_label: 'Collaborator', access: 'assigned', assigned: true, until: '2027-01-10T18:29:59Z', is_you: false },
  ],
  candidates: [
    { user_id: 'u8', display_name: 'Meera', email: 'meera@example.com', role: 'collaborator', role_label: 'Collaborator', access: 'workspace', assigned: false, is_you: false },
  ],
  ...over,
})

function Ctx() {
  return <Outlet context={{ event: { id: 'e1', name: 'Wedding', capabilities: [] } }} />
}

describe('time-limited assignment on one event', () => {
  it('shows when access ends and sends the end date with the assignment', async () => {
    const user = userEvent.setup()
    const net = mockFetch({
      'GET /api/events/e1/team': { body: team() },
      'POST /api/events/e1/team': { status: 201, body: {} },
    })
    renderApp(
      <Routes>
        <Route element={<Ctx />}>
          <Route path="/" element={<EventTeamPage />} />
        </Route>
      </Routes>,
    )
    expect(await screen.findByText(/Assigned to this event until/)).toBeInTheDocument()
    await user.type(screen.getByLabelText(/Only until/), '2099-05-20')
    await user.click(screen.getByRole('button', { name: 'Assign' }))
    await waitFor(() => expect(net.calls.some((c) => c.key === 'POST /api/events/e1/team')).toBe(true))
    const sent = JSON.parse(String(net.calls.find((c) => c.key === 'POST /api/events/e1/team')!.body))
    expect(sent.user_id).toBe('u8')
    expect(new Date(sent.expires_at).getFullYear()).toBe(2099)
  })

  it('sends no end date when none is chosen', async () => {
    const user = userEvent.setup()
    const net = mockFetch({
      'GET /api/events/e1/team': { body: team() },
      'POST /api/events/e1/team': { status: 201, body: {} },
    })
    renderApp(
      <Routes>
        <Route element={<Ctx />}>
          <Route path="/" element={<EventTeamPage />} />
        </Route>
      </Routes>,
    )
    await user.click(await screen.findByRole('button', { name: 'Assign' }))
    await waitFor(() => expect(net.calls.some((c) => c.key === 'POST /api/events/e1/team')).toBe(true))
    expect(JSON.parse(String(net.calls.find((c) => c.key === 'POST /api/events/e1/team')!.body))).toEqual({ user_id: 'u8' })
  })
})

describe('giving several people access to several events', () => {
  it('lists only people who need assigning and sends one request', async () => {
    const user = userEvent.setup()
    const net = mockFetch({
      'GET /api/events': { body: [{ id: 'e1', name: 'Wedding' }, { id: 'e2', name: 'Birthday' }] },
      'POST /api/event-assignments': { status: 201, body: { created: 2, already_assigned: 0 } },
    })
    const members = [
      { user_id: 'a', display_name: 'Owner One', email: 'o@example.com', role: 'owner', role_label: 'Owner', joined_at: '', is_you: true, you_can_manage: false },
      { user_id: 'b', display_name: 'Dev', email: 'd@example.com', role: 'collaborator', role_label: 'Collaborator', joined_at: '', is_you: false, you_can_manage: true },
    ]
    renderApp(<BulkAssignDialog orgId="o1" members={members as never} open onClose={() => {}} />)
    expect(screen.queryByRole('checkbox', { name: /Owner One/ })).toBeNull()
    await user.click(await screen.findByRole('checkbox', { name: /Dev/ }))
    expect(screen.getByRole('button', { name: 'Give access' })).toBeDisabled()
    await user.click(await screen.findByRole('checkbox', { name: 'Wedding' }))
    await user.click(screen.getByRole('checkbox', { name: 'Birthday' }))
    await user.click(screen.getByRole('button', { name: 'Give access' }))
    await waitFor(() => expect(net.calls.some((c) => c.key === 'POST /api/event-assignments')).toBe(true))
    expect(JSON.parse(String(net.calls.find((c) => c.key === 'POST /api/event-assignments')!.body))).toEqual({ user_ids: ['b'], event_ids: ['e1', 'e2'] })
  })
})

const draft = (over: Partial<ProfileDraft> = {}): ProfileDraft => ({
  name: 'Rao Studio', business_type: '', description: '', contact_email: '', contact_phone: '', website: 'www.example.com', location: '',
  brand_color: '', timezone: '', social_links: { instagram: 'https://example.com/rao' }, guest_hidden: [], interests: [], preferred_modules: [], ...over,
})

describe('which studio details guests see', () => {
  it('lists the website and every filled-in social link, and records what is switched off', async () => {
    const user = userEvent.setup()
    const changes: Partial<ProfileDraft>[] = []
    renderApp(<GuestVisibilityFields draft={draft()} onChange={(p) => changes.push(p)} />)
    expect(screen.getByRole('checkbox', { name: /Show my website/ })).toBeChecked()
    expect(screen.getByRole('checkbox', { name: /Show my Instagram link/ })).toBeChecked()
    expect(screen.queryByRole('checkbox', { name: /Facebook/ })).toBeNull()
    await user.click(screen.getByRole('checkbox', { name: /Show my Instagram link/ }))
    expect(changes).toEqual([{ guest_hidden: ['social:instagram'] }])
  })

  it('shows an unchecked box for a hidden detail and sends the list when saving', () => {
    renderApp(<GuestVisibilityFields draft={draft({ guest_hidden: ['website'] })} onChange={() => {}} />)
    expect(screen.getByRole('checkbox', { name: /Show my website/ })).not.toBeChecked()
    expect(patchFrom(draft({ guest_hidden: ['website'] }), ['guest_hidden'])).toEqual({ guest_hidden: ['website'] })
  })
})

describe('browsers that get notifications', () => {
  it('lists them and removes one', async () => {
    const user = userEvent.setup()
    let rows = [{ id: 'b1', label: 'Chrome on Windows', added: '2026-12-01T10:00:00Z' }]
    const net = mockFetch({
      'GET /api/account/messaging': { body: { sms: { available: false, problem: null }, whatsapp: { available: false, problem: null }, push_key: 'k', browsers: 1, phone: null, phone_verified: false, channels: { sms: false, whatsapp: false } } },
      'GET /api/account/push/browsers': () => ({ body: rows }),
      'DELETE /api/account/push/browsers/b1': () => ((rows = []), { status: 204 }),
    })
    renderApp(<MessagingCard />)
    expect(await screen.findByText(/Chrome on Windows/)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Remove' }))
    await waitFor(() => expect(net.calls.some((c) => c.key === 'DELETE /api/account/push/browsers/b1')).toBe(true))
    await waitFor(() => expect(screen.queryByText(/Chrome on Windows/)).toBeNull())
  })
})
