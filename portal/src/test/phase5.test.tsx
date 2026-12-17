import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { Outlet, Route, Routes } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { EventItem, ExportItem } from '../api/types'
import { describeActivity } from '../lib/activity'
import Activity from '../pages/app/Activity'
import EventPeople from '../pages/app/EventPeople'
import EventSettings from '../pages/app/EventSettings'
import EventSharing from '../pages/app/EventSharing'
import GuestFavorites from '../pages/guest/GuestFavorites'
import GuestFind from '../pages/guest/GuestFind'
import { mockFetch, renderApp } from './utils'

afterEach(() => vi.unstubAllGlobals())

const event = (over: Partial<EventItem> = {}): EventItem => ({
  id: 'e1',
  org_id: 'o1',
  name: 'Wedding 2026',
  event_date: null,
  state: 'active',
  face_search_enabled: true,
  watermark_text: null,
  created_at: '2026-12-01T00:00:00Z',
  asset_count: 3,
  ...over,
})
const me = (role: 'owner' | 'photographer' = 'owner') => ({
  id: 'u1',
  email: 'a@b.c',
  display_name: 'Asha',
  memberships: [{ org_id: 'o1', org_name: 'Studio', role }],
})
const body = (m: ReturnType<typeof mockFetch>, key: string) => {
  const c = m.calls.find((x) => x.key === key)
  return c ? JSON.parse(String(c.body)) : undefined
}

function withEvent(ev: EventItem, page: React.ReactElement) {
  return (
    <Routes>
      <Route element={<Outlet context={{ event: ev }} />}>
        <Route index element={page} />
      </Route>
      <Route path="/app/events" element={<p>THE EVENTS LIST</p>} />
    </Routes>
  )
}

// ---- share links: what a download contains ----------------------------------------------------
describe('download quality on a share link', () => {
  const setup = () => {
    const m = mockFetch({
      'GET /api/events/e1/grants': { body: [] },
      'GET /api/events/e1/albums': { body: [] },
      'GET /api/events/e1/guest-activity': {
        body: {
          guest_sessions: 0,
          active_guest_sessions: 0,
          searches: 0,
          consents_active: 0,
          consents_withdrawn: 0,
        },
      },
      'POST /api/events/e1/grants': {
        status: 201,
        body: {
          id: 'g',
          event_id: 'e1',
          kind: 'invite',
          label: null,
          album_id: null,
          can_download: true,
          download_quality: 'original',
          expires_at: null,
          revoked_at: null,
          created_at: '2026-12-01T00:00:00Z',
          active_sessions: 0,
          token: 't',
          path: '/g/t',
          url: 'u',
        },
      },
    })
    renderApp(withEvent(event(), <EventSharing />))
    return m
  }

  it('is only offered once downloads are allowed, and starts on web size', async () => {
    setup()
    await userEvent.click(await screen.findByRole('button', { name: 'Create your first link' }))
    expect(screen.queryByRole('combobox', { name: /what a download contains/i })).not.toBeInTheDocument()
    await userEvent.click(screen.getByRole('checkbox', { name: /allow downloads/i }))
    expect(screen.getByRole('combobox', { name: /what a download contains/i })).toHaveTextContent('Web size')
  })

  it('sends the chosen quality', async () => {
    const m = setup()
    await userEvent.click(await screen.findByRole('button', { name: 'Create your first link' }))
    await userEvent.click(screen.getByRole('checkbox', { name: /allow downloads/i }))
    await userEvent.click(screen.getByRole('combobox', { name: /what a download contains/i }))
    await userEvent.click(screen.getByRole('option', { name: /Full-size original/ }))
    expect(screen.getByText(/location, camera and other hidden details removed/i)).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Create link' }))
    await waitFor(() =>
      expect(body(m, 'POST /api/events/e1/grants')).toMatchObject({
        can_download: true,
        download_quality: 'original',
      }),
    )
  })

  it('does not send a stale "original" when downloads are switched off again', async () => {
    const m = setup()
    await userEvent.click(await screen.findByRole('button', { name: 'Create your first link' }))
    await userEvent.click(screen.getByRole('checkbox', { name: /allow downloads/i }))
    await userEvent.click(screen.getByRole('combobox', { name: /what a download contains/i }))
    await userEvent.click(screen.getByRole('option', { name: /Full-size original/ }))
    await userEvent.click(screen.getByRole('checkbox', { name: /allow downloads/i }))
    await userEvent.click(screen.getByRole('button', { name: 'Create link' }))
    await waitFor(() =>
      expect(body(m, 'POST /api/events/e1/grants')).toMatchObject({
        can_download: false,
        download_quality: 'web',
      }),
    )
  })
})

// ---- settings: watermark and deleting for good ------------------------------------------------
describe('event settings', () => {
  const setup = (
    ev: EventItem,
    role: 'owner' | 'photographer' = 'owner',
    extra: Record<string, never | object> = {},
  ) => {
    const m = mockFetch({
      'GET /api/auth/me': { body: me(role) },
      'GET /api/events/e1/processing': {
        body: { assets: {}, jobs: {}, faces_indexed: 0, face_search_enabled: true },
      },
      'PATCH /api/events/e1': ({ body: b }) => ({ body: { ...ev, ...JSON.parse(String(b)) } }),
      ...extra,
    })
    renderApp(withEvent(ev, <EventSettings />))
    return m
  }

  it('saves, then removes, the watermark text', async () => {
    const m = setup(event())
    const field = await screen.findByRole('textbox', { name: 'Watermark text' })
    expect(screen.getByRole('button', { name: 'Save' })).toBeDisabled()
    await userEvent.type(field, '  © Studio Rao ')
    await userEvent.click(screen.getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(body(m, 'PATCH /api/events/e1')).toEqual({ watermark_text: '© Studio Rao' }))
  })

  it('shows the server’s reason when the text cannot be used', async () => {
    mockFetch({
      'GET /api/auth/me': { body: me() },
      'GET /api/events/e1/processing': {
        body: { assets: {}, jobs: {}, faces_indexed: 0, face_search_enabled: true },
      },
      'PATCH /api/events/e1': {
        status: 422,
        body: { detail: 'Use letters, digits and common punctuation.' },
      },
    })
    renderApp(withEvent(event(), <EventSettings />))
    await userEvent.type(await screen.findByRole('textbox', { name: 'Watermark text' }), 'नमस्ते')
    await userEvent.click(screen.getByRole('button', { name: 'Save' }))
    expect(await screen.findByText('Use letters, digits and common punctuation.')).toBeInTheDocument()
  })

  it('turns an existing watermark off via toggle switch with one click', async () => {
    const m = setup(event({ watermark_text: 'Studio' }))
    expect(screen.queryByRole('button', { name: 'Remove' })).not.toBeInTheDocument()
    await userEvent.click(await screen.findByRole('switch', { name: 'Toggle watermark' }))
    await waitFor(() => expect(body(m, 'PATCH /api/events/e1')).toEqual({ watermark_text: null }))
  })

  it('toggles watermark and face matching via smooth switches and lets an event creator enable face matching', async () => {
    const m = setup(event({ watermark_text: 'Studio', can_manage_face_search: true, face_search_enabled: false }), 'photographer')
    const toggle = await screen.findByRole('switch', { name: 'Toggle watermark' })
    expect(toggle).toHaveAttribute('aria-checked', 'true')
    await userEvent.click(toggle)
    await waitFor(() => expect(body(m, 'PATCH /api/events/e1')).toEqual({ watermark_text: null }))

    const faceSwitch = screen.getByRole('switch', { name: 'Toggle face matching' })
    expect(faceSwitch).toHaveAttribute('aria-checked', 'false')
    await userEvent.click(faceSwitch)
    expect(await screen.findByRole('dialog', { name: 'Turn on face matching?' })).toBeInTheDocument()
  })

  it('names workspace owners when a non-creator photographer cannot toggle face matching', async () => {
    setup(event({ can_manage_face_search: false, owner_names: ['Asha Rao'] }), 'photographer')
    expect(await screen.findByText(/Only a workspace owner \(Asha Rao\) or the event creator can change face matching\./)).toBeInTheDocument()
  })

  it('asks to archive before an event can be deleted', async () => {
    setup(event())
    expect(await screen.findByRole('heading', { name: 'Delete event' })).toBeInTheDocument()
    expect(screen.getByText(/archive the event first/i)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /delete this event/i })).not.toBeInTheDocument()
  })

  it('does not offer deletion to people who are not owners', async () => {
    setup(event({ state: 'archived' }), 'photographer')
    await screen.findByRole('heading', { name: 'Archived event' })
    expect(screen.queryByRole('heading', { name: 'Delete event' })).not.toBeInTheDocument()
  })

  it('needs the exact name typed before the final button works, then goes back to the list', async () => {
    const m = setup(event({ state: 'archived' }), 'owner', { 'POST /api/events/e1/delete': { status: 204 } })
    await userEvent.click(await screen.findByRole('button', { name: /delete this event/i }))
    const dialog = await screen.findByRole('dialog')
    const confirm = within(dialog).getByRole('button', { name: 'Delete for good' })
    expect(confirm).toBeDisabled()
    await userEvent.type(within(dialog).getByRole('textbox'), 'wedding 2026')
    expect(confirm).toBeDisabled() // case matters
    await userEvent.clear(within(dialog).getByRole('textbox'))
    await userEvent.type(within(dialog).getByRole('textbox'), 'Wedding 2026')
    expect(confirm).toBeEnabled()
    await userEvent.click(confirm)
    expect(await screen.findByText('THE EVENTS LIST')).toBeInTheDocument()
    expect(body(m, 'POST /api/events/e1/delete')).toEqual({ confirm_name: 'Wedding 2026' })
  })

  it('starts every delete dialog empty', async () => {
    setup(event({ state: 'archived' }))
    await userEvent.click(await screen.findByRole('button', { name: /delete this event/i }))
    await userEvent.type(within(await screen.findByRole('dialog')).getByRole('textbox'), 'Wedding')
    await userEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Cancel' }))
    await userEvent.click(screen.getByRole('button', { name: /delete this event/i }))
    expect(within(await screen.findByRole('dialog')).getByRole('textbox')).toHaveValue('')
  })
})

// ---- guest downloads --------------------------------------------------------------------------
const gSession = (over: object = {}, faces: object = {}) => ({
  event: { id: 'e1', name: 'Wedding', event_date: null, location: null, description: null, cover_url: null },
  studio: { name: 'Test Studio', logo_url: null, website: null, social_links: {}, brand_color: null },
  access: { kind: 'link', album_scoped: false, preview: false },
  albums_count: 1,
  highlights_count: 0,
  album_id: null,
  can_download: true,
  download_quality: 'web',
  expires_at: '2030-01-01T00:00:00Z',
  face_search: { available: true, consent_given: true, searches_remaining: 5, photos_pending: 0, ...faces },
  ...over,
})
const gAsset = (id: string) => ({
  id,
  album_id: null,
  width: 100,
  height: 100,
  captured_at: null,
  thumb_url: `/t/${id}`,
  preview_url: `/p/${id}`,
  download_url: `/d/${id}`,
  favorite: true,
})
const zip = (over: Partial<ExportItem> = {}): ExportItem => ({
  id: 'x1',
  scope: 'favorites',
  quality: 'web',
  state: 'queued',
  photo_count: 2,
  file_count: 0,
  byte_size: null,
  created_at: '2026-12-01T00:00:00Z',
  expires_at: '2030-01-01T00:00:00Z',
  error: null,
  download_url: null,
  ...over,
})

describe('guest ZIP downloads', () => {
  const favs = { 'GET /api/guest/favorites': { body: { total: 2, items: [gAsset('a'), gAsset('b')] } } }

  it('is not offered when the link does not allow downloads', async () => {
    mockFetch({ 'GET /api/guest/session': { body: gSession({ can_download: false }) }, ...favs })
    renderApp(<GuestFavorites />)
    await screen.findByText(/kept only for this visit/i)
    expect(screen.queryByRole('button', { name: /as zip/i })).not.toBeInTheDocument()
  })

  it('asks for the ZIP of favourites and tells the guest it is being prepared', async () => {
    let created = false
    const m = mockFetch({
      'GET /api/guest/session': { body: gSession() },
      'GET /api/guest/exports': () => ({ body: created ? [zip()] : [] }),
      'POST /api/guest/exports': () => {
        created = true
        return { status: 202, body: zip() }
      },
      ...favs,
    })
    renderApp(<GuestFavorites />)
    await userEvent.click(await screen.findByRole('button', { name: 'Download 2 favourites as ZIP' }))
    expect(await screen.findByText(/preparing your download/i)).toBeInTheDocument()
    expect(body(m, 'POST /api/guest/exports')).toEqual({ scope: 'favorites' })
  })

  it('offers the finished ZIP as a link, with its size and expiry', async () => {
    mockFetch({
      'GET /api/guest/session': { body: gSession() },
      'GET /api/guest/exports': {
        body: [
          zip({
            state: 'ready',
            file_count: 2,
            byte_size: 3_500_000,
            download_url: '/api/guest/exports/x1/download',
          }),
        ],
      },
      ...favs,
    })
    renderApp(<GuestFavorites />)
    const link = await screen.findByRole('link', { name: 'Download ZIP' })
    expect(link).toHaveAttribute('href', '/api/guest/exports/x1/download')
    expect(screen.getByText(/3\.3 MB, 2 files/)).toBeInTheDocument()
  })

  it('explains in plain words when the server refuses', async () => {
    mockFetch({
      'GET /api/guest/session': { body: gSession() },
      'GET /api/guest/exports': { body: [] },
      'POST /api/guest/exports': {
        status: 422,
        body: {
          detail: {
            code: 'too_many_photos',
            message: 'That is more than 1000 photos. Pick an album or your favourites instead.',
          },
        },
      },
      ...favs,
    })
    renderApp(<GuestFavorites />)
    await userEvent.click(await screen.findByRole('button', { name: /as zip/i }))
    expect(await screen.findByText(/more than 1000 photos/)).toBeInTheDocument()
  })

  it('says whether the ZIP holds web-size or full-size photos', async () => {
    mockFetch({
      'GET /api/guest/session': { body: gSession({ download_quality: 'original' }) },
      'GET /api/guest/exports': { body: [] },
      ...favs,
    })
    renderApp(<GuestFavorites />)
    expect(await screen.findByText(/location and camera details removed/i)).toBeInTheDocument()
  })

  it('removes a download when asked', async () => {
    const m = mockFetch({
      'GET /api/guest/session': { body: gSession() },
      'GET /api/guest/exports': {
        body: [zip({ state: 'ready', file_count: 2, byte_size: 10, download_url: '/x' })],
      },
      'DELETE /api/guest/exports/x1': { status: 204 },
      ...favs,
    })
    renderApp(<GuestFavorites />)
    await userEvent.click(await screen.findByRole('button', { name: /remove this download/i }))
    await waitFor(() => expect(m.calls.some((c) => c.key === 'DELETE /api/guest/exports/x1')).toBe(true))
  })
})

describe('guest "photos still being prepared" note', () => {
  const find = (pending: number) =>
    mockFetch({
      'GET /api/guest/session': { body: gSession({}, { photos_pending: pending }) },
      'GET /api/guest/matches': { body: { count: 0, matches: [] } },
      'GET /api/guest/consent-notice': {
        body: { version: 'v1', purpose: 'selfie_search', text: 'We compare.' },
      },
    })

  it('appears while photos are still being scanned', async () => {
    find(3)
    renderApp(<GuestFind />)
    expect(await screen.findByText(/3 photos are still being prepared/i)).toBeInTheDocument()
  })

  it('is singular for one photo and absent when everything is ready', async () => {
    find(1)
    const { unmount } = renderApp(<GuestFind />)
    expect(await screen.findByText(/1 photo is still being prepared/i)).toBeInTheDocument()
    unmount()
    vi.unstubAllGlobals()
    find(0)
    renderApp(<GuestFind />)
    await screen.findByRole('heading', { name: 'Find my photos' })
    expect(screen.queryByText(/still being prepared/i)).not.toBeInTheDocument()
  })
})

// ---- people -----------------------------------------------------------------------------------
describe('People', () => {
  const group = (first: number, n: number) => ({
    face_count: n,
    photo_count: n,
    truncated: false,
    faces: Array.from({ length: n }, (_, i) => ({ id: first + i, asset_id: `a${first + i}` })),
  })
  const listing = {
    threshold: 0.45,
    faces: 7,
    people: 3,
    seen_once: 1,
    offset: 0,
    limit: 24,
    items: [group(1, 4), group(10, 2)],
  }

  it('explains why it is empty when face matching is off or the event is archived', async () => {
    mockFetch({})
    const { unmount } = renderApp(withEvent(event({ face_search_enabled: false }), <EventPeople />))
    expect(await screen.findByText('Face matching is off')).toBeInTheDocument()
    unmount()
    renderApp(withEvent(event({ state: 'archived' }), <EventPeople />))
    expect(await screen.findByText('This event is archived')).toBeInTheDocument()
  })

  it('lists people with their face pictures and counts', async () => {
    mockFetch({ 'GET /api/events/e1/people': { body: listing } })
    renderApp(withEvent(event(), <EventPeople />))
    expect(await screen.findByText('7 faces found · 1 seen only once')).toBeInTheDocument()
    const people = within(screen.getByRole('list', { name: 'People' })).getAllByRole('listitem')
    expect(people).toHaveLength(2)
    expect(within(people[0]!).getByText(/4 photos/)).toBeInTheDocument()
    expect(people[0]!.querySelectorAll('img')).toHaveLength(4)
    expect(people[0]!.querySelector('img')!.getAttribute('src')).toBe('/api/events/e1/faces/1/crop?size=96')
  })

  it('deletes a person’s face data only after confirming, then says what was done', async () => {
    const m = mockFetch({
      'GET /api/events/e1/people': { body: listing },
      'POST /api/events/e1/people/remove': { body: { faces_removed: 4, photos_affected: 4 } },
    })
    renderApp(withEvent(event(), <EventPeople />))
    await userEvent.click(await screen.findByRole('button', { name: 'Delete the face data of person 1' }))
    expect(m.calls.some((c) => c.key === 'POST /api/events/e1/people/remove')).toBe(false) // not yet
    await userEvent.click(
      within(await screen.findByRole('dialog')).getByRole('button', { name: 'Delete face data' }),
    )
    expect(await screen.findByText('Deleted 4 face templates from 4 photos.')).toBeInTheDocument()
    expect(body(m, 'POST /api/events/e1/people/remove')).toEqual({ face_ids: [1, 2, 3, 4] })
  })

  it('hides a person’s photos from guests', async () => {
    const m = mockFetch({
      'GET /api/events/e1/people': { body: listing },
      'POST /api/events/e1/people/hide': { body: { photos_hidden: 2 } },
    })
    renderApp(withEvent(event(), <EventPeople />))
    await userEvent.click(
      await screen.findByRole('button', { name: 'Hide the photos of person 2 from guests' }),
    )
    await userEvent.click(
      within(await screen.findByRole('dialog')).getByRole('button', { name: 'Hide photos' }),
    )
    expect(await screen.findByText('Hid 2 photos from guests.')).toBeInTheDocument()
    expect(body(m, 'POST /api/events/e1/people/hide')).toEqual({ face_ids: [10, 11] })
  })

  it('lets the photographer look at the photos first', async () => {
    mockFetch({ 'GET /api/events/e1/people': { body: listing } })
    renderApp(withEvent(event(), <EventPeople />))
    await userEvent.click(await screen.findByRole('button', { name: 'See the photos of person 2' }))
    const dialog = await screen.findByRole('dialog')
    expect(dialog.querySelectorAll('img')).toHaveLength(2)
    expect(dialog.querySelector('img')!.getAttribute('src')).toBe('/api/assets/a10/thumb')
  })
})

// ---- activity ---------------------------------------------------------------------------------
describe('Activity', () => {
  const page = {
    items: [
      {
        id: 3,
        created_at: '2026-12-14T10:00:00Z',
        action: 'event.delete',
        actor: 'Asha',
        event_id: 'e9',
        event_name: null,
        object_type: 'event',
        decision: 'allow',
        details: { assets: 12 },
      },
      {
        id: 2,
        created_at: '2026-12-14T09:00:00Z',
        action: 'guest.enter',
        actor: null,
        event_id: 'e1',
        event_name: 'Wedding',
        object_type: 'grant',
        decision: 'deny',
        details: { reason: 'revoked' },
      },
    ],
    next_before: null,
  }
  const deletions = [
    {
      id: 'd1',
      kind: 'event',
      event_id: 'e9',
      event_name: null,
      deleted_by: 'Asha',
      asset_count: 12,
      created_at: '2026-12-14T10:00:00Z',
      completed_at: null,
      files_remaining: 5,
      attempts: 2,
    },
    {
      id: 'd2',
      kind: 'asset',
      event_id: 'e1',
      event_name: 'Wedding',
      deleted_by: 'Asha',
      asset_count: 1,
      created_at: '2026-12-13T10:00:00Z',
      completed_at: '2026-12-13T10:00:01Z',
      files_remaining: 0,
      attempts: 0,
    },
  ]
  const routes = (role: 'owner' | 'photographer') => ({
    'GET /api/auth/me': { body: me(role) },
    'GET /api/events': { body: [event()] },
    'GET /api/activity': { body: page },
    'GET /api/deletions': { body: deletions },
  })

  it('shows readable lines, who did it, refusals, and where deleted files stand', async () => {
    mockFetch(routes('owner'))
    renderApp(<Activity />)
    expect(await screen.findByText('Deleted the event for good (12 photos)')).toBeInTheDocument()
    expect(screen.getByText('Refused: a guest opened a link')).toBeInTheDocument()
    expect(screen.getByText('A guest')).toBeInTheDocument() // anonymous guests are not named
    expect(await screen.findByText('5 waiting · retry 2')).toBeInTheDocument()
    expect(screen.getByText('Removed')).toBeInTheDocument()
  })

  it('filters by kind through the server', async () => {
    const m = mockFetch(routes('owner'))
    renderApp(<Activity />)
    await userEvent.click(await screen.findByRole('button', { name: 'Share links' }))
    await waitFor(() =>
      expect(m.fn.mock.calls.some(([u]) => String(u).includes('category=sharing'))).toBe(true),
    )
  })

  it('sends non-owners back to the dashboard without asking for the log', async () => {
    const m = mockFetch(routes('photographer'))
    renderApp(
      <Routes>
        <Route path="/" element={<Activity />} />
        <Route path="/app" element={<p>THE EVENTS LIST</p>} />
      </Routes>,
    )
    expect(await screen.findByText('THE EVENTS LIST')).toBeInTheDocument()
    expect(m.calls.some((c) => c.key === 'GET /api/activity')).toBe(false)
  })
})

describe('describeActivity', () => {
  it('writes plain sentences and falls back to the raw name for unknown actions', () => {
    expect(
      describeActivity({ action: 'people.remove', decision: 'allow', details: { faces: 3, photos: 1 } }),
    ).toBe('Deleted the face data of 3 faces (1 photo)')
    expect(
      describeActivity({ action: 'guest.export.request', decision: 'allow', details: { photos: 1 } }),
    ).toBe('A guest asked for a ZIP of 1 photo')
    expect(
      describeActivity({ action: 'guest.search', decision: 'allow', details: { result_count: 5 } }),
    ).toBe('A guest searched for their photos (5 matches)')
    expect(
      describeActivity({ action: 'guest.search', decision: 'allow', details: { result_count: 1 } }),
    ).toBe('A guest searched for their photos (1 match)')
    expect(describeActivity({ action: 'user.register', decision: 'allow', details: {} })).toBe(
      'Created the account',
    )
    expect(describeActivity({ action: 'something.new', decision: 'allow', details: {} })).toBe(
      'something.new',
    )
    expect(describeActivity({ action: 'guest.enter', decision: 'deny', details: {} })).toBe(
      'Refused: a guest opened a link',
    )
  })
})
