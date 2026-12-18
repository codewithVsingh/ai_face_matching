import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { Outlet, Route, Routes } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { EventItem, GuestAsset, GuestProofMark, GuestProofMarkInput, GuestProofState, GuestSession, ProofClient, Proofing } from '../api/types'
import { guestNav } from '../components/layout/GuestLayout'
import { applyPatch, toggledChoice } from '../features/proofing/guestHooks'
import { fromLocalInput, lockText, plural, selectionLine, timeLeft, toLocalInput } from '../features/proofing/proofModel'
import { describeActivity } from '../lib/activity'
import { queryClient } from '../lib/session'
import { forgetWorkspace } from '../lib/workspace'
import EventProofing from '../pages/app/EventProofing'
import EventSharing from '../pages/app/EventSharing'
import ProofingDetail from '../pages/app/ProofingDetail'
import ProofingReview from '../pages/app/ProofingReview'
import GuestHome from '../pages/guest/GuestHome'
import GuestProofing from '../pages/guest/GuestProofing'
import { mockFetch, renderApp } from './utils'

beforeEach(() => {
  forgetWorkspace()
  localStorage.clear()
})
afterEach(() => {
  vi.unstubAllGlobals()
  vi.useRealTimers()
  queryClient.clear()
})

// ---------------------------------------------------------------------------------------------
// fixtures
// ---------------------------------------------------------------------------------------------

const session = (over: Partial<GuestSession> = {}): GuestSession => ({
  event: { id: 'e1', name: 'Priya & Arjun', event_date: '2026-12-05', location: 'Udaipur', description: null, cover_url: null },
  studio: { name: 'Lumen Studio', logo_url: null, website: null, social_links: {}, brand_color: null },
  access: { kind: 'link', album_scoped: false, preview: false },
  albums_count: 1,
  highlights_count: 0,
  album_id: null,
  alerts_available: false,
  removal_available: false,
  can_download: false,
  download_quality: 'web',
  expires_at: '2030-01-01T00:00:00Z',
  face_search: { available: false, consent_given: false, searches_remaining: 0, photos_pending: 0 },
  proofing: { id: 'p1', title: 'Wedding album', state: 'open' },
  ...over,
})
const photo = (id: string): GuestAsset => ({ id, album_id: null, width: 400, height: 300, captured_at: null, thumb_url: `/t/${id}`, preview_url: `/p/${id}`, download_url: null, favorite: false })
const PHOTOS = ['a', 'b', 'c', 'd']

/** A tiny stand-in for the server's selection rules: minimum 3, maximum 5 (here: maximum `max`). */
function clientApi(over: Partial<GuestProofState> = {}, marks: GuestProofMark[] = [], max = 5) {
  let list = [...marks]
  let state: Partial<GuestProofState> = { ...over }
  const progress = () => {
    const sel = list.filter((m) => m.choice === 'selected').length
    const reason = state.lock_reason ?? null
    return {
      counts: { selected: sel, maybe: list.filter((m) => m.choice === 'maybe').length, rejected: list.filter((m) => m.choice === 'rejected').length, favorites: list.filter((m) => m.favorite).length, noted: list.filter((m) => m.note).length },
      needed: Math.max(3 - sel, 0),
      percent: Math.min(100, Math.round((sel * 100) / 3)),
      can_submit: !reason && sel >= 3 && sel <= max,
      lock_reason: reason,
    }
  }
  const calls = { puts: [] as { id: string; body: GuestProofMarkInput }[], submits: [] as unknown[] }
  const routes: Record<string, unknown> = {
    'GET /api/guest/session': { body: session() },
    'GET /api/guest/proofing': () => ({
      body: { ...progress(), id: 'p1', title: 'Wedding album', instructions: 'Choose your favourites.', client_name: 'Asha', state: 'open', round: 1, min_select: 3, max_select: max, deadline_at: null, total_photos: 4, reopen_note: null, submitted_at: null, approved_at: null, can_download: false, ...state },
    }),
    'GET /api/guest/proofing/marks': () => ({ body: list }),
    'GET /api/guest/assets': { body: { total: 4, items: PHOTOS.map(photo) } },
    'POST /api/guest/proofing/submit': ({ body }: { body: unknown }) => {
      calls.submits.push(JSON.parse(String(body)))
      state = { ...state, state: 'submitted', lock_reason: 'submitted' }
      return { body: { ...progress(), id: 'p1', title: 'Wedding album', instructions: null, client_name: 'Asha', state: 'submitted', round: 1, min_select: 3, max_select: max, deadline_at: null, total_photos: 4, reopen_note: null, submitted_at: '2026-12-02T10:00:00Z', approved_at: null, can_download: false } }
    },
  }
  for (const id of PHOTOS)
    routes[`PUT /api/guest/proofing/marks/${id}`] = ({ body }: { body: unknown }) => {
      const patch = JSON.parse(String(body)) as GuestProofMarkInput
      calls.puts.push({ id, body: patch })
      if (patch.choice === 'selected' && list.find((m) => m.asset_id === id)?.choice !== 'selected' && list.filter((m) => m.choice === 'selected').length >= max)
        return { status: 409, body: { detail: { code: 'max_reached', message: `You can select up to ${max} photos. Remove one before you add another.` } } }
      const mark = applyPatch(list.find((m) => m.asset_id === id), id, patch)
      list = list.filter((m) => m.asset_id !== id).concat(mark ? [mark] : [])
      return { body: { mark, progress: progress() } }
    }
  return { routes: routes as never, calls }
}

const EV = { id: 'e1', org_id: 'o1', name: 'Wedding', event_date: '2026-12-05', location: 'Udaipur', state: 'active', face_search_enabled: true, watermark_text: null, created_at: '2026-12-01T00:00:00Z', asset_count: 8 } as unknown as EventItem
const READ_ONLY = { ...EV, access: ['proofing.view', 'assets.read'] } as EventItem

const client = (over: Partial<ProofClient> = {}): ProofClient => ({
  id: 'k1',
  proofing_id: 'p1',
  name: 'Asha Mehta',
  email: null,
  state: 'submitted',
  display_state: 'submitted',
  round: 1,
  lock_reason: 'submitted',
  grant_id: 'g1',
  link: 'active',
  counts: { selected: 3, maybe: 1, rejected: 0, favorites: 2, noted: 1 },
  needed: 0,
  percent: 100,
  opened_at: '2026-12-02T08:00:00Z',
  last_activity_at: '2026-12-02T09:00:00Z',
  submitted_at: '2026-12-02T09:30:00Z',
  approved_at: null,
  reopened_at: null,
  reopen_note: null,
  client_note: 'Thank you!',
  ...over,
})
const proofing = (over: Partial<Proofing> = {}): Proofing => ({
  id: 'p1',
  event_id: 'e1',
  title: 'Album selection',
  instructions: 'Choose your 3 to 5 favourites.',
  album_id: null,
  album_title: null,
  collection_id: null,
  collection_title: null,
  min_select: 3,
  max_select: 5,
  deadline_at: null,
  deadline_passed: false,
  can_download: false,
  download_quality: 'web',
  link_expires_at: null,
  created_at: '2026-12-01T00:00:00Z',
  total_photos: 8,
  clients: [client()],
  completion_percent: 100,
  ...over,
})

function studio(el: React.ReactElement, ev: EventItem = EV, path = 'proofing/:proofingId') {
  return (
    <Routes>
      <Route element={<Outlet context={{ event: ev }} />}>
        <Route index element={el} />
        <Route path={path} element={el} />
        <Route path="proofing/:proofingId/review" element={el} />
      </Route>
    </Routes>
  )
}

// ---------------------------------------------------------------------------------------------
// the rules that are plain functions
// ---------------------------------------------------------------------------------------------

describe('how a selection is described', () => {
  it('says how many more a client needs, like "186 / 250 selected, 64 more selections required"', () => {
    expect(selectionLine(186, 250, null)).toEqual({ main: '186 / 250 selected', sub: '64 more selections required', done: false })
    expect(selectionLine(249, 250, null).sub).toBe('1 more selection required')
    expect(selectionLine(250, 250, null)).toMatchObject({ sub: 'Ready to submit', done: true })
    expect(selectionLine(250, 250, 260).sub).toBe('Ready to submit (up to 260)')
    expect(selectionLine(5, 3, 5)).toMatchObject({ main: '5 / 5 selected', sub: 'Maximum reached (5)' })
    expect(selectionLine(2, 3, 5).main).toBe('2 / 3 selected')
    expect(selectionLine(4, 3, 5).main).toBe('4 / 5 selected')
  })

  it('copes with only a maximum, or no limits at all', () => {
    expect(selectionLine(0, null, 50)).toMatchObject({ main: '0 / 50 selected', sub: 'Up to 50 can be selected', done: false })
    expect(selectionLine(50, null, 50).sub).toBe('Maximum reached (50)')
    expect(selectionLine(0, null, null)).toMatchObject({ main: '0 selected', done: false })
    expect(selectionLine(7, null, null)).toMatchObject({ main: '7 selected', sub: 'Ready to submit', done: true })
  })

  it('explains each reason a client cannot change anything', () => {
    expect(lockText('submitted')).toMatch(/can reopen it/)
    expect(lockText('approved')).toMatch(/approved/)
    expect(lockText('deadline_passed')).toMatch(/deadline has passed/)
    expect(lockText(null)).toBeNull()
  })

  it('counts time left in the largest sensible unit and says when it is over', () => {
    const now = Date.parse('2026-12-01T10:00:00Z')
    expect(timeLeft(null, now)).toBeNull()
    expect(timeLeft('2026-12-01T09:59:00Z', now)).toBe('closed')
    expect(timeLeft('2026-12-05T10:00:00Z', now)).toBe('4 days left')
    expect(timeLeft('2026-12-01T15:00:00Z', now)).toBe('5 hours left')
    expect(timeLeft('2026-12-01T10:01:30Z', now)).toBe('1 minute left')
  })

  it('moves a deadline between the date box and the API without drifting', () => {
    expect(toLocalInput(null)).toBe('')
    expect(fromLocalInput('')).toBeNull()
    const iso = '2026-12-05T10:30:00.000Z'
    expect(fromLocalInput(toLocalInput(iso))).toBe(iso)
    expect(plural(1, 'photo')).toBe('1 photo')
    expect(plural(2, 'photo')).toBe('2 photos')
  })

  it('a mark that says nothing any more is gone, and pressing a choice twice clears it', () => {
    const sel: GuestProofMark = { asset_id: 'a', choice: 'selected', favorite: false, note: null }
    expect(applyPatch(undefined, 'a', { choice: 'maybe' })).toEqual({ asset_id: 'a', choice: 'maybe', favorite: false, note: null })
    expect(applyPatch(sel, 'a', { favorite: true })).toMatchObject({ choice: 'selected', favorite: true })
    expect(applyPatch(sel, 'a', { choice: null })).toBeNull()
    expect(applyPatch({ ...sel, note: 'crop' }, 'a', { choice: null })).toMatchObject({ choice: null, note: 'crop' })
    expect(applyPatch({ ...sel, note: 'crop' }, 'a', { choice: null, note: '  ' })).toBeNull()
    expect(toggledChoice(sel, 'selected')).toBeNull()
    expect(toggledChoice(sel, 'maybe')).toBe('maybe')
    expect(toggledChoice(undefined, 'rejected')).toBe('rejected')
  })

  it('names the proofing events in the activity log without naming a client or a photo', () => {
    expect(describeActivity({ action: 'proofing.submit', decision: 'allow', details: { selected: 12 } })).toBe('A client submitted their selection (12 photos)')
    expect(describeActivity({ action: 'proofing.approve', decision: 'allow', details: {} })).toBe('Approved a client’s selection')
    expect(describeActivity({ action: 'proofing.export', decision: 'allow', details: { format: 'csv' } })).toBe('Exported a client’s selection')
  })
})

describe('a client link is for choosing, not for browsing', () => {
  it('puts the selection first, keeps downloads when allowed and leaves out the session-only favourites', () => {
    const labels = (s: GuestSession) => guestNav(s).map((i) => i.label)
    expect(labels(session())).toEqual(['My selection', 'Help & privacy'])
    expect(labels(session({ can_download: true }))).toEqual(['My selection', 'Downloads', 'Help & privacy'])
    expect(labels(session({ access: { kind: 'password', album_scoped: false, preview: false } }))).toEqual(['My selection', 'Private access', 'Help & privacy'])
    expect(guestNav(session())[0]?.to).toBe('/guest/proofing')
  })

  it('an ordinary link keeps its usual menu', () => {
    const labels = guestNav(session({ proofing: null })).map((i) => i.label)
    expect(labels).toEqual(['Event home', 'Albums', 'Favourites', 'Help & privacy'])
  })

  it('the event home hands a client straight to their selection', async () => {
    mockFetch({ 'GET /api/guest/session': { body: session() } } as never)
    renderApp(
      <Routes>
        <Route path="/guest" element={<GuestHome />} />
        <Route path="/guest/proofing" element={<p>selection page</p>} />
      </Routes>,
      '/guest',
    )
    expect(await screen.findByText('selection page')).toBeInTheDocument()
  })
})

// ---------------------------------------------------------------------------------------------
// the client's page
// ---------------------------------------------------------------------------------------------

describe('choosing photos', () => {
  it('shows the studio’s title and instructions, the progress and a Submit that waits for the minimum', async () => {
    const api = clientApi({}, [{ asset_id: 'a', choice: 'selected', favorite: false, note: null }])
    mockFetch(api.routes)
    renderApp(<GuestProofing />)
    expect(await screen.findByRole('heading', { level: 1, name: 'Wedding album' })).toBeInTheDocument()
    expect(screen.getByText('Choose your favourites.')).toBeInTheDocument()
    expect(await screen.findByText('1 / 3 selected')).toBeInTheDocument()
    expect(screen.getAllByText(/2 more selections required/).length).toBeGreaterThan(0) // on screen, and again for screen readers
    expect(screen.getByRole('button', { name: 'Submit final selection' })).toBeDisabled()
    expect(screen.getByRole('progressbar', { name: 'Selection progress' })).toHaveAttribute('aria-valuenow', '33')
    // photo one is already selected
    expect(screen.getByRole('button', { name: 'Select photo 1' })).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByRole('button', { name: 'Select photo 2' })).toHaveAttribute('aria-pressed', 'false')
  })

  it('selecting, marking Maybe, rejecting and favouriting send only what changed; pressing again clears the choice', async () => {
    const user = userEvent.setup()
    const api = clientApi()
    mockFetch(api.routes)
    renderApp(<GuestProofing />)
    await screen.findByText('0 / 3 selected')
    await user.click(screen.getByRole('button', { name: 'Select photo 1' }))
    expect(await screen.findByText('1 / 3 selected')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Maybe photo 2' }))
    await user.click(screen.getByRole('button', { name: 'Reject photo 3' }))
    await user.click(screen.getByRole('button', { name: 'Favourite photo 4' }))
    await waitFor(() => expect(api.calls.puts).toHaveLength(4))
    expect(api.calls.puts).toEqual([
      { id: 'a', body: { choice: 'selected' } },
      { id: 'b', body: { choice: 'maybe' } },
      { id: 'c', body: { choice: 'rejected' } },
      { id: 'd', body: { favorite: true } },
    ])
    expect(screen.getByRole('button', { name: 'Maybe photo 2' })).toHaveAttribute('aria-pressed', 'true')
    await user.click(screen.getByRole('button', { name: 'Select photo 1' })) // press again: clear
    await waitFor(() => expect(api.calls.puts.at(-1)).toEqual({ id: 'a', body: { choice: null } }))
    expect(await screen.findByText('0 / 3 selected')).toBeInTheDocument()
  })

  it('when the maximum is reached the studio’s message is shown and the photo goes back to unselected', async () => {
    const user = userEvent.setup()
    const api = clientApi({}, ['a', 'b'].map((id) => ({ asset_id: id, choice: 'selected' as const, favorite: false, note: null })), 2)
    mockFetch(api.routes)
    renderApp(<GuestProofing />)
    await screen.findByText('2 / 3 selected')
    await user.click(screen.getByRole('button', { name: 'Select photo 3' }))
    expect(await screen.findByText(/You can select up to 2 photos/)).toBeInTheDocument()
    await waitFor(() => expect(screen.getByRole('button', { name: 'Select photo 3' })).toHaveAttribute('aria-pressed', 'false'))
    expect(screen.getByText('2 / 3 selected')).toBeInTheDocument()
  })

  it('the filters show only what the client asked for, loading every photo first', async () => {
    const user = userEvent.setup()
    const api = clientApi({}, [
      { asset_id: 'a', choice: 'selected', favorite: false, note: null },
      { asset_id: 'b', choice: 'maybe', favorite: true, note: null },
      { asset_id: 'c', choice: null, favorite: false, note: 'brighten' },
    ])
    mockFetch(api.routes)
    renderApp(<GuestProofing />)
    await screen.findByText('1 / 3 selected')
    const chips = within(screen.getByRole('group', { name: 'Show photos' }))
    expect(screen.getAllByRole('listitem')).toHaveLength(4)
    await user.click(chips.getByRole('button', { name: /^Selected/ }))
    expect(screen.getAllByRole('listitem')).toHaveLength(1)
    await user.click(chips.getByRole('button', { name: /^Maybe/ }))
    expect(within(screen.getByRole('list', { name: 'Photos to choose from' })).getByRole('button', { name: 'Maybe photo 1' })).toHaveAttribute('aria-pressed', 'true')
    await user.click(chips.getByRole('button', { name: /^With notes/ }))
    expect(screen.getAllByRole('listitem')).toHaveLength(1)
    await user.click(chips.getByRole('button', { name: /^Not chosen yet/ }))
    expect(screen.getAllByRole('listitem')).toHaveLength(2) // c (a note only) and d: a and b already have a choice
    await user.click(chips.getByRole('button', { name: /^Favourites/ }))
    expect(screen.getAllByRole('listitem')).toHaveLength(1)
    await user.click(chips.getByRole('button', { name: /^All/ }))
    expect(screen.getAllByRole('listitem')).toHaveLength(4)
  })

  it('submitting asks first, sends the optional message once, then shows the selection as submitted and read-only', async () => {
    const user = userEvent.setup()
    const api = clientApi({}, ['a', 'b', 'c'].map((id) => ({ asset_id: id, choice: 'selected' as const, favorite: false, note: null })))
    mockFetch(api.routes)
    renderApp(<GuestProofing />)
    await screen.findByText('3 / 5 selected')
    const submit = screen.getByRole('button', { name: 'Submit final selection' })
    expect(submit).toBeEnabled()
    await user.click(submit)
    const dialog = await screen.findByRole('dialog', { name: 'Submit your final selection' })
    expect(within(dialog).getByText(/3 photos/)).toBeInTheDocument()
    await user.type(within(dialog).getByLabelText(/message for the studio/i), 'Thank you!')
    await user.click(within(dialog).getByRole('button', { name: 'Submit final selection' }))
    await waitFor(() => expect(api.calls.submits).toEqual([{ note: 'Thank you!' }]))
    expect(await screen.findByText('Submitted')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Submit final selection' })).toBeNull()
    expect(await screen.findByText(/You have submitted your selection/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Select photo 4' })).toBeDisabled()
  })

  it('a reopened selection says why and what the studio wrote; a closed deadline explains itself', async () => {
    mockFetch(clientApi({ round: 2, reopen_note: 'Please add two group photos' }, []).routes)
    const first = renderApp(<GuestProofing />)
    expect(await screen.findByText(/The studio reopened your selection/)).toBeInTheDocument()
    expect(screen.getByText(/Please add two group photos/)).toBeInTheDocument()
    first.unmount()
    queryClient.clear()
    mockFetch(clientApi({ lock_reason: 'deadline_passed' }, []).routes)
    renderApp(<GuestProofing />)
    expect(await screen.findByText(/The selection deadline has passed/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Select photo 1' })).toBeDisabled()
    expect(screen.getByText('Closed')).toBeInTheDocument()
  })

  it('in the full-screen viewer S, M, X and F mark the photo, and typing a note does not', async () => {
    const user = userEvent.setup()
    const api = clientApi()
    mockFetch(api.routes)
    renderApp(<GuestProofing />)
    await screen.findByText('0 / 3 selected')
    await user.click(screen.getByRole('button', { name: /^Open photo 1/ }))
    const viewer = await screen.findByRole('dialog', { name: 'Photo viewer', hidden: true })
    fireEvent.keyDown(window, { key: 's' })
    await waitFor(() => expect(api.calls.puts).toEqual([{ id: 'a', body: { choice: 'selected' } }]))
    fireEvent.keyDown(window, { key: 'f' })
    await waitFor(() => expect(api.calls.puts.at(-1)).toEqual({ id: 'a', body: { favorite: true } }))
    fireEvent.keyDown(window, { key: 'x' })
    await waitFor(() => expect(api.calls.puts.at(-1)).toEqual({ id: 'a', body: { choice: 'rejected' } }))
    const before = api.calls.puts.length
    const note = within(viewer).getByLabelText(/Note for the photographer/)
    fireEvent.keyDown(note, { key: 's' }) // typing the letter s in the note box
    fireEvent.keyDown(note, { key: 'x' })
    expect(api.calls.puts).toHaveLength(before)
    await user.type(note, 'please brighten')
    await user.tab() // leaving the box saves the note
    await waitFor(() => expect(api.calls.puts.at(-1)).toEqual({ id: 'a', body: { note: 'please brighten' } }))
    // keys do nothing once the selection is locked
  })

  it('the viewer’s choice buttons and shortcuts are off when the selection is locked', async () => {
    const user = userEvent.setup()
    const api = clientApi({ lock_reason: 'submitted', state: 'submitted' }, [])
    mockFetch(api.routes)
    renderApp(<GuestProofing />)
    await screen.findByText('Submitted')
    await user.click(screen.getByRole('button', { name: /^Open photo 1/ }))
    const viewer = await screen.findByRole('dialog', { name: 'Photo viewer', hidden: true })
    fireEvent.keyDown(window, { key: 's' })
    expect(api.calls.puts).toHaveLength(0)
    expect(within(viewer).getAllByRole('button', { name: /this photo/ }).every((b) => (b as HTMLButtonElement).disabled)).toBe(true)
    expect(within(viewer).queryByText(/Keys:/)).toBeNull()
  })
})

// ---------------------------------------------------------------------------------------------
// the studio's pages
// ---------------------------------------------------------------------------------------------

describe('the proofing list', () => {
  it('shows each proofing with its scope, limits, clients and completion', async () => {
    mockFetch({ 'GET /api/events/e1/proofings': { body: [proofing({ album_title: 'Ceremony', deadline_at: '2026-12-20T10:00:00Z', clients: [client(), client({ id: 'k2', name: 'Bimal', state: 'open', display_state: 'in_progress' })], completion_percent: 50 })] } } as never)
    renderApp(studio(<EventProofing />), '/')
    const link = await screen.findByRole('link', { name: 'Album selection' })
    expect(link).toHaveAttribute('href', '/p1')
    expect(screen.getByText('Album: Ceremony')).toBeInTheDocument()
    expect(screen.getByText(/choose 3–5/)).toBeInTheDocument()
    expect(screen.getByText(/1/, { selector: 'strong' })).toBeInTheDocument()
    expect(screen.getByText(/of 2 clients submitted/)).toBeInTheDocument()
    expect(screen.getByText(/50% complete/)).toBeInTheDocument()
    expect(screen.getByRole('progressbar')).toHaveAttribute('aria-valuenow', '50')
  })

  it('someone who may only look cannot create one', async () => {
    mockFetch({ 'GET /api/events/e1/proofings': { body: [] } } as never)
    renderApp(studio(<EventProofing />, READ_ONLY), '/')
    expect(await screen.findByText('No proofings yet')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'New proofing' })).toBeDisabled()
  })

  it('creates a proofing with its limits, deadline and the album it covers, then opens it', async () => {
    const user = userEvent.setup()
    const sent: unknown[] = []
    mockFetch({
      'GET /api/events/e1/proofings': { body: [] },
      'GET /api/events/e1/albums': { body: [{ id: 'al1', event_id: 'e1', title: 'Ceremony', asset_count: 4 }] },
      'GET /api/events/e1/collections': { body: [] },
      'POST /api/events/e1/proofings': ({ body }: { body: unknown }) => (sent.push(JSON.parse(String(body))), { status: 201, body: proofing({ clients: [], completion_percent: null }) }),
      'GET /api/proofings/p1': { body: proofing({ clients: [], completion_percent: null }) },
    } as never)
    renderApp(studio(<EventProofing />), '/')
    await user.click(await screen.findByRole('button', { name: 'New proofing' }))
    const dialog = await screen.findByRole('dialog', { name: 'New proofing' })
    await user.type(within(dialog).getByLabelText('Name'), 'Album selection')
    await user.type(within(dialog).getByLabelText('At least (optional)'), '60')
    await user.type(within(dialog).getByLabelText('At most (optional)'), '40')
    expect(within(dialog).getByText('The minimum cannot be more than the maximum.')).toBeInTheDocument()
    expect(within(dialog).getByRole('button', { name: 'Create proofing' })).toBeDisabled()
    await user.clear(within(dialog).getByLabelText('At most (optional)'))
    await user.type(within(dialog).getByLabelText('At most (optional)'), '80')
    await user.click(within(dialog).getByRole('combobox', { name: 'Photos they choose from' }))
    await user.click(await screen.findByRole('option', { name: 'Album: Ceremony' }))
    await user.click(within(dialog).getByRole('button', { name: 'Create proofing' }))
    await waitFor(() => expect(sent).toHaveLength(1))
    expect(sent[0]).toMatchObject({ title: 'Album selection', min_select: 60, max_select: 80, album_id: 'al1', collection_id: null, can_download: false, deadline_at: null })
  })
})

describe('one proofing and its clients', () => {
  const base = (clients: ProofClient[]) => ({ 'GET /api/proofings/p1': { body: proofing({ clients }) } })

  it('shows each client’s state, progress and what they said', async () => {
    mockFetch(
      base([
        client(),
        client({ id: 'k2', name: 'Bimal', state: 'open', display_state: 'reopened', round: 2, lock_reason: null, reopen_note: 'add group shots', counts: { selected: 1, maybe: 0, rejected: 0, favorites: 0, noted: 0 }, needed: 2, percent: 33, client_note: null, submitted_at: null }),
        client({ id: 'k3', name: 'Chitra', state: 'open', display_state: 'not_opened', lock_reason: null, link: 'ended', counts: { selected: 0, maybe: 0, rejected: 0, favorites: 0, noted: 0 }, needed: 3, percent: 0, client_note: null, opened_at: null, last_activity_at: null, submitted_at: null }),
      ]) as never,
    )
    renderApp(studio(<ProofingDetail />), '/proofing/p1')
    expect(await screen.findByRole('heading', { name: 'Album selection' })).toBeInTheDocument()
    expect(screen.getByText('3 / 5 selected')).toBeInTheDocument()
    expect(screen.getByText('Submitted')).toBeInTheDocument()
    expect(screen.getByText('“Thank you!”')).toBeInTheDocument()
    expect(screen.getByText('Reopened')).toBeInTheDocument()
    expect(screen.getByText('Round 2')).toBeInTheDocument()
    expect(screen.getByText('1 / 3 selected')).toBeInTheDocument()
    expect(screen.getByText(/Your note to them: “add group shots”/)).toBeInTheDocument()
    expect(screen.getByText('Not opened')).toBeInTheDocument()
    expect(screen.getByText('Link ended')).toBeInTheDocument()
    // only a submitted selection can be approved; an open one cannot be reopened
    expect(screen.getAllByRole('button', { name: /^Approve / })).toHaveLength(1)
    expect(screen.getAllByRole('button', { name: /^Reopen / })).toHaveLength(1)
    expect(screen.getByRole('link', { name: 'Review Asha Mehta’s selection' })).toHaveAttribute('href', '/proofing/p1/review?client=k1')
  })

  it('approves a submitted selection', async () => {
    const user = userEvent.setup()
    const calls: string[] = []
    mockFetch({ ...base([client()]), 'POST /api/proofings/p1/clients/k1/approve': () => (calls.push('approve'), { body: client({ state: 'approved', display_state: 'approved' }) }) } as never)
    renderApp(studio(<ProofingDetail />), '/proofing/p1')
    await user.click(await screen.findByRole('button', { name: 'Approve Asha Mehta’s selection' }))
    await waitFor(() => expect(calls).toEqual(['approve']))
    expect(await screen.findByText('Asha Mehta’s selection is approved.')).toBeInTheDocument()
  })

  it('reopens with a note for the client', async () => {
    const user = userEvent.setup()
    const sent: unknown[] = []
    mockFetch({ ...base([client()]), 'POST /api/proofings/p1/clients/k1/reopen': ({ body }: { body: unknown }) => (sent.push(JSON.parse(String(body))), { body: client({ state: 'open', display_state: 'reopened', round: 2 }) }) } as never)
    renderApp(studio(<ProofingDetail />), '/proofing/p1')
    await user.click(await screen.findByRole('button', { name: 'Reopen Asha Mehta’s selection' }))
    const dialog = await screen.findByRole('dialog', { name: /Reopen Asha Mehta/ })
    await user.type(within(dialog).getByLabelText(/A note for them/), 'Please add two group photos')
    await user.click(within(dialog).getByRole('button', { name: 'Reopen' }))
    await waitFor(() => expect(sent).toEqual([{ note: 'Please add two group photos' }]))
  })

  it('adds a client, shows their private link once and sends nothing by itself', async () => {
    const user = userEvent.setup()
    const sent: unknown[] = []
    const net = mockFetch({
      ...base([]),
      'POST /api/proofings/p1/clients': ({ body }: { body: unknown }) => (sent.push(JSON.parse(String(body))), { status: 201, body: { ...client({ state: 'open', display_state: 'not_opened', lock_reason: null }), token: 'SECRET123', path: '/g/SECRET123', url: 'http://x/g/SECRET123' } }),
    } as never)
    renderApp(studio(<ProofingDetail />), '/proofing/p1')
    await user.click(await screen.findByRole('button', { name: 'Add client' }))
    const dialog = await screen.findByRole('dialog', { name: 'Add a client' })
    await user.type(within(dialog).getByLabelText('Name'), 'Asha Mehta')
    await user.type(within(dialog).getByLabelText(/E-mail/), 'asha@example.com')
    expect(within(dialog).getByText(/Used only if you send the link from here/)).toBeInTheDocument()
    await user.click(within(dialog).getByRole('button', { name: 'Create private link' }))
    await waitFor(() => expect(sent).toEqual([{ name: 'Asha Mehta', email: 'asha@example.com', phone: null, kind: 'invite' }]))
    const ready = await screen.findByRole('dialog', { name: /Asha Mehta’s private link/ })
    expect(within(ready).getByLabelText('Client link')).toHaveValue(`${window.location.origin}/g/SECRET123`)
    expect(within(ready).getByText('only once')).toBeInTheDocument()
    expect(within(ready).getByRole('link', { name: 'Send with WhatsApp' })).toHaveAttribute('href', expect.stringContaining('wa.me'))
    // the platform itself sent nothing anywhere: only the one POST and the loads
    expect(net.calls.filter((c) => c.key.startsWith('POST')).map((c) => c.key)).toEqual(['POST /api/proofings/p1/clients'])
  })

  it('a link with a password needs one of at least eight characters', async () => {
    const user = userEvent.setup()
    mockFetch(base([]) as never)
    renderApp(studio(<ProofingDetail />), '/proofing/p1')
    await user.click(await screen.findByRole('button', { name: 'Add client' }))
    const dialog = await screen.findByRole('dialog', { name: 'Add a client' })
    await user.type(within(dialog).getByLabelText('Name'), 'Chitra')
    await user.click(within(dialog).getByRole('radio', { name: /Link \+ password/ }))
    await user.type(within(dialog).getByLabelText('Password'), 'short')
    expect(within(dialog).getByText('Use at least 8 characters.')).toBeInTheDocument()
    expect(within(dialog).getByRole('button', { name: 'Create private link' })).toBeDisabled()
  })

  it('replacing a link keeps the selection and shows the new link once; removing asks first', async () => {
    const user = userEvent.setup()
    const calls: string[] = []
    mockFetch({
      ...base([client()]),
      'POST /api/grants/g1/replace': () => (calls.push('replace'), { status: 201, body: { id: 'g2', event_id: 'e1', kind: 'invite', label: null, album_id: null, can_download: false, download_quality: 'web', expires_at: null, revoked_at: null, created_at: '2026-12-02T00:00:00Z', active_sessions: 0, visits: 0, searches: 0, last_visit_at: null, token: 'NEWTOKEN', path: '/g/NEWTOKEN', url: 'http://x/g/NEWTOKEN' } }),
      'DELETE /api/proofings/p1/clients/k1': () => (calls.push('remove'), { status: 204 }),
    } as never)
    renderApp(studio(<ProofingDetail />), '/proofing/p1')
    await user.click(await screen.findByRole('button', { name: 'Replace Asha Mehta’s link' }))
    const confirm = await screen.findByRole('dialog', { name: /Replace Asha Mehta/ })
    expect(within(confirm).getByText(/Their selection is kept/)).toBeInTheDocument()
    await user.click(within(confirm).getByRole('button', { name: 'Make a new link' }))
    const ready = await screen.findByRole('dialog', { name: /private link/ })
    expect(within(ready).getByLabelText('Client link')).toHaveValue(`${window.location.origin}/g/NEWTOKEN`)
    await user.click(within(ready).getByRole('button', { name: 'Done' }))
    await user.click(screen.getByRole('button', { name: 'Remove Asha Mehta' }))
    const gone = await screen.findByRole('dialog', { name: 'Remove Asha Mehta?' })
    expect(within(gone).getByText(/selection is deleted/)).toBeInTheDocument()
    expect(calls).toEqual(['replace']) // nothing is removed until it is confirmed
    await user.click(within(gone).getByRole('button', { name: 'Remove client' }))
    await waitFor(() => expect(calls).toEqual(['replace', 'remove']))
  })

  it('the buttons that change things are off for someone who may only look', async () => {
    mockFetch(base([client()]) as never)
    renderApp(studio(<ProofingDetail />, READ_ONLY), '/proofing/p1')
    await screen.findByRole('heading', { name: 'Album selection' })
    expect(screen.getByRole('button', { name: 'Add client' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Settings' })).toBeDisabled()
    expect(screen.queryByRole('button', { name: /^Approve / })).toBeNull()
    expect(screen.queryByRole('button', { name: /^Remove / })).toBeNull()
    expect(screen.getByRole('link', { name: 'Review & export' })).toBeInTheDocument() // looking and exporting stay
  })
})

describe('reviewing and exporting', () => {
  const item = (over: object = {}) => ({ asset_id: 'a1', filename: 'IMG_001.jpg', thumb_url: '/api/assets/a1/thumb', available: true, renamed_since_submission: false, album: 'Ceremony', marks: [{ client_id: 'k1', client_name: 'Asha Mehta', choice: 'selected', favorite: true, note: 'brighten' }], ...over })
  const routes = (items: unknown[], check: object = {}) =>
    ({
      'GET /api/proofings/p1': { body: proofing() },
      'GET /api/proofings/p1/review': { body: { total: items.length, items, clients: [{ id: 'k1', name: 'Asha Mehta' }] } },
      'GET /api/proofings/p1/export/check': { body: { photos: items.length, unavailable: 0, duplicates: [], with_spaces: [], with_commas: [], with_line_breaks: [], long_list: false, extension_included: false, ...check } },
    }) as never

  it('shows a client’s marks and flags a photo that changed or went away since they chose it', async () => {
    mockFetch(routes([item(), item({ asset_id: 'a2', filename: 'IMG_002_edit.jpg', renamed_since_submission: true, marks: [{ client_id: 'k1', client_name: 'Asha Mehta', choice: 'maybe', favorite: false, note: null }] }), item({ asset_id: 'a3', filename: 'IMG_003.jpg', available: false })]))
    renderApp(studio(<ProofingReview />), '/proofing/p1/review?client=k1')
    expect(await screen.findByText('IMG_001.jpg')).toBeInTheDocument()
    expect(screen.getAllByText('brighten').length).toBeGreaterThan(0)
    expect(screen.getAllByText(/♥ favourite/).length).toBeGreaterThan(0)
    expect(screen.getByText('File name changed since submission')).toBeInTheDocument()
    expect(screen.getByText('Hidden or removed since')).toBeInTheDocument()
    expect(screen.getByText('Showing 3 of 3 photos')).toBeInTheDocument()
    // a single client's counts sit on the filters
    expect(screen.getByRole('button', { name: /^Selected/ })).toHaveTextContent('3')
    expect(screen.getByRole('button', { name: /^Favourites/ })).toHaveTextContent('2')
  })

  it('asks the server for the filter that was chosen', async () => {
    const user = userEvent.setup()
    const net = mockFetch(routes([item()]))
    renderApp(studio(<ProofingReview />), '/proofing/p1/review?client=all')
    await screen.findByText('IMG_001.jpg')
    expect(screen.getByRole('button', { name: 'Chosen by everyone' })).toBeInTheDocument() // only in the combined view
    await user.click(screen.getByRole('button', { name: /^With notes/ }))
    await waitFor(() => expect(net.fn.mock.calls.some(([u]) => String(u).includes('/review?') && String(u).includes('choice=noted') && String(u).includes('client=all'))).toBe(true))
  })

  it('builds the download address from the choices and shows the Lightroom caveat honestly', async () => {
    const user = userEvent.setup()
    mockFetch(routes([item()]))
    renderApp(studio(<ProofingReview />), '/proofing/p1/review?client=k1')
    await screen.findByText('IMG_001.jpg')
    const download = screen.getByRole('link', { name: /Download list/ })
    expect(download).toHaveAttribute('href', '/api/proofings/p1/export?format=lightroom&client=k1&include=selected&ext=false')
    expect(await screen.findByText('1 photo will be listed.')).toBeInTheDocument()
    await user.click(screen.getByText('How to use this in Lightroom'))
    expect(screen.getByText(/It has not been tried in Lightroom here/)).toBeInTheDocument()
    expect(screen.getByText(/Contains/, { selector: 'strong' })).toBeInTheDocument()
    await user.click(screen.getByRole('checkbox', { name: /Include the file extension/ }))
    expect(screen.getByRole('link', { name: /Download list/ })).toHaveAttribute('href', expect.stringContaining('ext=true'))
  })

  it('warns about names that could trip up Lightroom before the list is downloaded', async () => {
    mockFetch(routes([item()], { with_spaces: ['Bride and groom'], with_commas: ['Dad, Mum'], duplicates: ['same'], unavailable: 2, long_list: true }))
    renderApp(studio(<ProofingReview />), '/proofing/p1/review?client=k1')
    expect(await screen.findByText(/File names with spaces can be unreliable in Lightroom: Bride and groom/)).toBeInTheDocument()
    expect(screen.getByText(/would split in the list: Dad, Mum/)).toBeInTheDocument()
    expect(screen.getByText(/would read the same in the list: same/)).toBeInTheDocument()
    expect(screen.getByText(/2 chosen photos are hidden or removed and not listed/)).toBeInTheDocument()
    expect(screen.getByText(/long list/)).toBeInTheDocument()
  })

  it('the CSV needs no pre-check and points at the CSV address', async () => {
    const user = userEvent.setup()
    const net = mockFetch(routes([item()]))
    renderApp(studio(<ProofingReview />), '/proofing/p1/review?client=all')
    await screen.findByText('IMG_001.jpg')
    await user.click(screen.getByRole('combobox', { name: 'Format' }))
    await user.click(await screen.findByRole('option', { name: 'Spreadsheet (CSV)' }))
    expect(await screen.findByRole('link', { name: 'Download CSV' })).toHaveAttribute('href', '/api/proofings/p1/export?format=csv&client=all&include=selected')
    expect(screen.queryByText(/will be listed/)).toBeNull()
    void net
  })
})

describe('the Sharing tab', () => {
  it('marks a client’s link so it is not mistaken for an ordinary one', async () => {
    const grant = { id: 'g1', event_id: 'e1', kind: 'invite', label: 'Proofing: Album selection - Asha Mehta', album_id: null, can_download: false, download_quality: 'web', expires_at: null, revoked_at: null, created_at: '2026-12-01T00:00:00Z', active_sessions: 0, visits: 1, searches: 0, last_visit_at: null, proofing_title: 'Album selection', proof_client: 'Asha Mehta' }
    mockFetch({ 'GET /api/events/e1/grants': { body: [grant, { ...grant, id: 'g2', label: 'Wedding guests', proofing_title: null, proof_client: null }] }, 'GET /api/events/e1/albums': { body: [] }, 'GET /api/events/e1/collections': { body: [] } } as never)
    renderApp(studio(<EventSharing />), '/')
    expect(await screen.findByText('Proofing: Album selection')).toBeInTheDocument()
    expect(screen.getAllByText(/^Proofing: /)).toHaveLength(2) // the label of the client link and its badge; the ordinary link has neither
    expect(screen.getByText('Wedding guests')).toBeInTheDocument()
  })
})
