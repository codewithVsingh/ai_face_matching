/** 22.7: proofing (shared selection, preview as a client, earlier rounds), the invitation guest list, a "No" when full, a collection ZIP. */
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { Outlet, Route, Routes } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { guestExports } from '../api/guest'
import type { EventItem, InvitationGuestsPage, ProofClient, Proofing, PublicRsvpRules } from '../api/types'
import { GuestList } from '../features/invitation/GuestList'
import { RsvpForm } from '../features/invitation/RsvpForm'
import { queryClient } from '../lib/session'
import ProofingDetail from '../pages/app/ProofingDetail'
import { mockFetch, renderApp } from './utils'

afterEach(() => {
  vi.unstubAllGlobals()
  queryClient.clear()
})

const EV = { id: 'e1', org_id: 'o1', name: 'Wedding', event_date: '2026-12-05', state: 'active', created_at: '2026-12-01T00:00:00Z' } as unknown as EventItem
const none = { selected: 0, maybe: 0, rejected: 0, favorites: 0, noted: 0 }
const client = (over: Partial<ProofClient> = {}): ProofClient => ({
  id: 'k1', proofing_id: 'p1', name: 'Asha Mehta', email: null, state: 'open', display_state: 'in_progress', round: 1, lock_reason: null,
  grant_id: 'g1', link: 'active', counts: { ...none, selected: 2 }, needed: 1, percent: 66, opened_at: null, last_activity_at: null,
  submitted_at: null, approved_at: null, reopened_at: null, reopen_note: null, client_note: null, ...over,
})
const proofing = (clients: ProofClient[]): Proofing =>
  ({
    id: 'p1', event_id: 'e1', title: 'Album selection', instructions: null, album_id: null, album_title: null, collection_id: null, collection_title: null,
    min_select: 3, max_select: 5, deadline_at: null, deadline_passed: false, can_download: false, download_quality: 'web', link_expires_at: null,
    created_at: '2026-12-01T00:00:00Z', total_photos: 8, clients, completion_percent: 0,
  }) as unknown as Proofing
const studio = (el: React.ReactElement) => (
  <Routes>
    <Route element={<Outlet context={{ event: EV }} />}>
      <Route path="proofing/:proofingId" element={el} />
    </Route>
  </Routes>
)

describe('proofing: a couple on one selection', () => {
  it('marks the second person and lets the studio add someone to a first person’s selection', async () => {
    const user = userEvent.setup()
    const sent: unknown[] = []
    mockFetch({
      'GET /api/auth/me': { body: { id: 'u1', email: 'a@example.com', display_name: 'A', memberships: [{ org_id: 'o1', org_name: 'Rao', role: 'owner' }] } },
      'GET /api/proofings/p1': { body: proofing([client(), client({ id: 'k2', name: 'Ravi', joint_with: 'k1', joint_with_name: 'Asha Mehta', grant_id: 'g2' })]) },
      'POST /api/proofings/p1/clients': ({ body }: { body: unknown }) => (sent.push(JSON.parse(String(body))), { status: 201, body: { ...client({ id: 'k3', name: 'Mira', joint_with: 'k1' }), token: 't', path: '/g/t', url: 'http://x/g/t' } }),
    } as never)
    renderApp(studio(<ProofingDetail />), '/proofing/p1')
    expect(await screen.findByText('Shares Asha Mehta’s selection')).toBeInTheDocument()
    // a second person has no earlier-rounds button of their own
    expect(screen.queryByRole('button', { name: 'Earlier rounds of Ravi' })).toBeNull()
    await user.click(screen.getByRole('button', { name: 'Add client' }))
    const dialog = await screen.findByRole('dialog')
    await user.type(within(dialog).getByLabelText('Name'), 'Mira')
    const pick = within(dialog).getByRole('combobox', { name: /Shares a selection with/ })
    await user.click(pick)
    // only people who own a selection are offered (not Ravi, who shares Asha's)
    expect((await screen.findAllByRole('option')).map((o) => o.textContent)).toEqual(['Nobody: their own selection', 'Asha Mehta'])
    await user.click(screen.getByRole('option', { name: 'Asha Mehta' }))
    await user.click(within(dialog).getByRole('button', { name: 'Create private link' }))
    await waitFor(() => expect(sent).toHaveLength(1))
    expect(sent[0]).toMatchObject({ name: 'Mira', joint_with: 'k1' })
  })
})

describe('proofing: preview as a client and earlier rounds', () => {
  it('opens the client’s page read-only', async () => {
    const user = userEvent.setup()
    const sent: unknown[] = []
    const win = { location: { href: '' }, close: vi.fn() }
    vi.spyOn(window, 'open').mockReturnValue(win as never)
    mockFetch({
      'GET /api/auth/me': { body: { id: 'u1', email: 'a@example.com', display_name: 'A', memberships: [{ org_id: 'o1', org_name: 'Rao', role: 'owner' }] } },
      'GET /api/proofings/p1': { body: proofing([client()]) },
      'POST /api/events/e1/guest-preview': ({ body }: { body: unknown }) => (sent.push(JSON.parse(String(body))), { status: 201, body: { path: '/guest', expires_at: '2030-01-01T00:00:00Z' } }),
    } as never)
    renderApp(studio(<ProofingDetail />), '/proofing/p1')
    await user.click(await screen.findByRole('button', { name: 'Preview as Asha Mehta' }))
    await waitFor(() => expect(win.location.href).toBe('/guest'))
    expect(sent).toEqual([{ proof_client_id: 'k1' }])
  })

  it('lists what was submitted in each round, flagging a photo that is gone', async () => {
    const user = userEvent.setup()
    mockFetch({
      'GET /api/auth/me': { body: { id: 'u1', email: 'a@example.com', display_name: 'A', memberships: [{ org_id: 'o1', org_name: 'Rao', role: 'owner' }] } },
      'GET /api/proofings/p1': { body: proofing([client({ round: 2, submitted_at: '2026-12-02T09:30:00Z' })]) },
      'GET /api/proofings/p1/clients/k1/rounds': {
        body: [
          { round: 2, submitted_at: '2026-12-04T10:00:00Z', selected_count: 1, client_note: 'second', resolution: null, resolved_at: null, photos: [{ asset_id: 'a1', filename: 'IMG_001.jpg', current_filename: 'IMG_001.jpg', available: true, renamed_since_submission: false, note: null, thumb_url: '/api/assets/a1/thumb' }] },
          { round: 1, submitted_at: '2026-12-02T10:00:00Z', selected_count: 2, client_note: 'first', resolution: 'reopened', resolved_at: '2026-12-03T10:00:00Z', photos: [{ asset_id: 'a2', filename: 'IMG_002.jpg', current_filename: null, available: false, renamed_since_submission: false, note: null, thumb_url: null }, { asset_id: 'a3', filename: 'IMG_003.jpg', current_filename: 'IMG_003b.jpg', available: true, renamed_since_submission: true, note: null, thumb_url: '/api/assets/a3/thumb' }] },
        ],
      },
    } as never)
    renderApp(studio(<ProofingDetail />), '/proofing/p1')
    await user.click(await screen.findByRole('button', { name: 'Earlier rounds of Asha Mehta' }))
    const dialog = await screen.findByRole('dialog')
    expect(await within(dialog).findByText(/Round 2/)).toBeInTheDocument()
    expect(within(dialog).getByText('Waiting for you')).toBeInTheDocument()
    expect(within(dialog).getByText(/Reopened/)).toBeInTheDocument()
    expect(within(dialog).getByText('“first”')).toBeInTheDocument()
    expect(within(dialog).getByText('No longer available')).toBeInTheDocument()
    expect(within(dialog).getByText('now IMG_003b.jpg')).toBeInTheDocument()
  })
})

const guestsPage = (over: Partial<InvitationGuestsPage> = {}): InvitationGuestsPage => ({
  total: 2,
  items: [
    { id: 'g1', name: 'Asha Mehta', email: 'asha@example.com', phone: null, plus_ones: 2, status: 'yes', reply_people: 3, companions: ['Ravi', 'Mira'], invited_at: '2026-12-01T10:00:00Z', invited_via: 'email', last_sent_at: '2026-12-01T10:00:00Z', link: '/i/tok?g=sig' },
    { id: 'g2', name: 'Bimal', email: null, phone: '+919800000011', plus_ones: 0, status: 'not_invited', reply_people: null, companions: [], invited_at: null, invited_via: null, last_sent_at: null, link: '/i/tok?g=sig2' },
  ],
  counts: { yes: 1, not_invited: 1 },
  channels: { email: false, sms: true, whatsapp: false },
  ...over,
})

describe('the invitation guest list', () => {
  it('shows each person’s answer and sends by a channel that is set up', async () => {
    const user = userEvent.setup()
    const sent: unknown[] = []
    mockFetch({
      'GET /api/events/e1/invitation/guests': { body: guestsPage() },
      'GET /api/events/e1/invitation/reminders': { body: [{ id: 'l1', kind: 'invite', channel: 'sms', sent: 1, skipped: 1, at: '2026-12-02T10:00:00Z' }] },
      'POST /api/events/e1/invitation/guests/send': ({ body }: { body: unknown }) => (sent.push(JSON.parse(String(body))), { body: { queued: 1, skipped: { no_address: 1 } } }),
    } as never)
    renderApp(<GuestList eventId="e1" canManage live />)
    expect(await screen.findByText('Asha Mehta')).toBeInTheDocument()
    expect(screen.getByText('Coming')).toBeInTheDocument()
    expect(screen.getByText('Not invited yet')).toBeInTheDocument()
    expect(screen.getByText(/Ravi, Mira/)).toBeInTheDocument()
    // e-mail and WhatsApp are not set up on this server, so those buttons are off
    expect(screen.getByRole('button', { name: /Send the invitation by E-mail/ })).toBeDisabled()
    expect(screen.getByRole('button', { name: /Send the invitation by WhatsApp/ })).toBeDisabled()
    await user.click(screen.getByRole('button', { name: /Send the invitation by SMS/ }))
    await waitFor(() => expect(sent).toEqual([{ channel: 'sms', kind: 'invite' }]))
    expect(await screen.findByText(/1 message on the way. Not sent: 1 no address or number\./)).toBeInTheDocument()
    expect(await screen.findByText(/Invitations/)).toBeInTheDocument() // the log
  })

  it('lists the lines of a pasted list that could not be used', async () => {
    const user = userEvent.setup()
    mockFetch({
      'GET /api/events/e1/invitation/guests': { body: guestsPage({ total: 0, items: [], counts: {} }) },
      'GET /api/events/e1/invitation/reminders': { body: [] },
      'POST /api/events/e1/invitation/guests/import': { body: { added: 1, problems: ['Line 2: no name'] } },
    } as never)
    renderApp(<GuestList eventId="e1" canManage live={false} />)
    await user.click(await screen.findByRole('button', { name: 'Paste a list' }))
    await user.type(screen.getByLabelText('One person per line'), 'Asha{enter}, x@example.com')
    await user.click(screen.getByRole('button', { name: 'Add these people' }))
    expect(await screen.findByText('Line 2: no name')).toBeInTheDocument()
    expect(screen.getByText(/Publish the invitation first/)).toBeInTheDocument()
  })

  it('hides contact details and actions from someone who may only look', async () => {
    mockFetch({
      'GET /api/events/e1/invitation/guests': { body: guestsPage({ items: [{ ...guestsPage().items[0], email: null, link: null }] }) },
      'GET /api/events/e1/invitation/reminders': { body: [] },
    } as never)
    renderApp(<GuestList eventId="e1" canManage={false} live />)
    expect(await screen.findByText('Asha Mehta')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Copy/ })).toBeNull()
    expect(screen.queryByRole('button', { name: 'Add' })).toBeNull()
  })
})

const rules = (over: Partial<PublicRsvpRules> = {}): PublicRsvpRules => ({ open: true, reason: null, deadline_at: null, max_guests: 4, spots_left: 5, ...over })

describe('the guest’s reply page', () => {
  it('offers only “No” when the invitation is full', async () => {
    mockFetch({})
    renderApp(<RsvpForm token="tok" pass={null} rules={rules({ open: false, reason: 'full', spots_left: 0, can_decline: true })} mailAvailable={false} onChanged={() => {}} />)
    expect(await screen.findByText(/Every place is taken/)).toBeInTheDocument()
    const radios = screen.getAllByRole('radio')
    expect(radios).toHaveLength(1)
    expect(radios[0].closest('label')).toHaveTextContent(/can’t make it/)
  })

  it('shows a plain “full” notice when a No is not possible', () => {
    mockFetch({})
    renderApp(<RsvpForm token="tok" pass={null} rules={rules({ open: false, reason: 'full', spots_left: 0 })} mailAvailable={false} onChanged={() => {}} />)
    expect(screen.getByText(/no places left/)).toBeInTheDocument()
    expect(screen.queryByRole('radio')).toBeNull()
  })

  it('greets a person from the guest list, limits their people and asks for the plus-ones’ names', async () => {
    const user = userEvent.setup()
    const sent: unknown[] = []
    mockFetch({
      'POST /api/invite/tok/rsvp': ({ body }: { body: unknown }) => (sent.push(JSON.parse(String(body))), { status: 201, body: { edit_token: 'e', reply: { name: 'Asha Mehta', attending: 'yes', guests: 3, note: null, email_hint: null, email_state: 'none', companions: ['Ravi', 'Mira'] }, email: 'none' } }),
    } as never)
    renderApp(<RsvpForm token="tok" pass={null} rules={rules()} mailAvailable={false} guest={{ name: 'Asha Mehta', max_people: 3, replied: false }} guestSig="sig" onChanged={() => {}} />)
    expect(await screen.findByText('Will you come, Asha Mehta?')).toBeInTheDocument()
    expect(screen.getByLabelText('Your name')).toHaveValue('Asha Mehta')
    await user.click(screen.getByRole('radio', { name: /Yes/ }))
    const more = screen.getByRole('button', { name: 'One person more' })
    await user.click(more)
    await user.click(more)
    expect(more).toBeDisabled() // the host allowed this person three, not four
    await user.type(screen.getByLabelText('Name of guest 2'), 'Ravi')
    await user.type(screen.getByLabelText('Name of guest 3'), 'Mira')
    await user.click(screen.getByRole('button', { name: 'Send my reply' }))
    await waitFor(() => expect(sent).toHaveLength(1))
    expect(sent[0]).toMatchObject({ name: 'Asha Mehta', attending: 'yes', guests: 3, companions: ['Ravi', 'Mira'], guest: 'sig' })
  })
})

describe('a collection as one ZIP', () => {
  it('asks the server for just that collection', async () => {
    const sent: unknown[] = []
    mockFetch({ 'POST /api/guest/exports': ({ body }: { body: unknown }) => (sent.push(JSON.parse(String(body))), { status: 202, body: { id: 'x1' } }) } as never)
    await guestExports.create('all', undefined, undefined, 'c1')
    expect(sent).toEqual([{ scope: 'all', collection_id: 'c1' }])
  })
})
