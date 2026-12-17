import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { Outlet, Route, Routes } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { EventItem, GuestSession } from '../api/types'
import { GuestLayout, guestNav } from '../components/layout/GuestLayout'
import { accentVars } from '../features/guest/theme'
import EventGuestPreview from '../pages/app/EventGuestPreview'
import EventHighlights from '../pages/app/EventHighlights'
import GuestAccess from '../pages/guest/GuestAccess'
import GuestAlbums from '../pages/guest/GuestAlbums'
import GuestDownloadsPage from '../pages/guest/GuestDownloadsPage'
import GuestEnter from '../pages/guest/GuestEnter'
import GuestFind from '../pages/guest/GuestFind'
import GuestHelp from '../pages/guest/GuestHelp'
import GuestHighlights from '../pages/guest/GuestHighlights'
import GuestHome from '../pages/guest/GuestHome'
import manifestRaw from '../../public/manifest.webmanifest?raw'
import sw from '../../public/sw.js?raw'
import { mockFetch, renderApp } from './utils'

afterEach(() => {
  vi.unstubAllGlobals()
  document.head.querySelectorAll('link[rel=manifest]').forEach((n) => n.remove())
})

const session = (over: Partial<GuestSession> = {}): GuestSession => ({
  event: { id: 'e1', name: 'Priya & Arjun', event_date: '2026-12-05', location: 'Udaipur', description: 'Three days of celebration.', cover_url: '/api/guest/cover' },
  studio: { name: 'Lumen Studio', logo_url: null, website: 'https://studio.example.com', social_links: { instagram: 'https://instagram.com/lumen', bad: 'javascript:alert(1)' }, brand_color: '#7a4b2a' },
  access: { kind: 'link', album_scoped: false, preview: false },
  albums_count: 2,
  highlights_count: 0,
  album_id: null,
  alerts_available: false,
  removal_available: true,
  can_download: false,
  download_quality: 'web',
  expires_at: '2030-01-01T00:00:00Z',
  face_search: { available: true, consent_given: false, searches_remaining: 10, photos_pending: 0 },
  ...over,
})
const photo = (id: string, over: object = {}) => ({ id, album_id: 'al1', width: 400, height: 300, captured_at: null, thumb_url: `/api/guest/assets/${id}/thumb`, preview_url: `/api/guest/assets/${id}/preview`, download_url: null, favorite: false, ...over })
const TREE = {
  albums: [
    { id: 'al1', title: 'Haldi', photo_count: 3, cover_url: '/api/guest/assets/p1/thumb', cover_x: 30, cover_y: 15 },
    { id: 'al2', title: 'Mehendi', photo_count: 1, cover_url: null },
  ],
  folders: [
    { id: 'f1', album_id: 'al1', parent_id: null, name: 'Stage', depth: 1, photo_count: 2, cover_url: null },
    { id: 'f2', album_id: 'al1', parent_id: 'f1', name: 'Left', depth: 2, photo_count: 1, cover_url: null },
  ],
  unfiled_count: 0,
}
const guestApi = (s: GuestSession, extra: Record<string, never | object> = {}) => ({
  'GET /api/guest/session': { body: s },
  'GET /api/guest/tree': { body: TREE },
  'GET /api/guest/highlights': { body: { total: 0, items: [] } },
  'GET /api/guest/favorites': { body: { items: [] } },
  'GET /api/guest/matches': { body: { count: 0, matches: [] } },
  'GET /api/guest/exports': { body: [] },
  ...extra,
})

describe('guest event home', () => {
  it('shows only what the event and studio records hold, with Find my photos as the primary action', async () => {
    mockFetch(guestApi(session()))
    renderApp(<GuestHome />, '/guest')
    expect(await screen.findByRole('heading', { name: 'Priya & Arjun' })).toBeInTheDocument()
    expect(screen.getByText('Udaipur')).toBeInTheDocument()
    expect(screen.getByText('Three days of celebration.')).toBeInTheDocument()
    expect(screen.getByText('Lumen Studio', { selector: 'p' })).toBeInTheDocument()
    const find = screen.getByRole('link', { name: /find my photos/i })
    expect(find).toHaveAttribute('href', '/guest/find')
    expect(screen.getByRole('link', { name: /browse albums/i })).toHaveAttribute('href', '/guest/albums')
    expect(screen.getByRole('link', { name: 'Website' })).toHaveAttribute('href', 'https://studio.example.com')
    expect(screen.getByRole('link', { name: 'Instagram' })).toHaveAttribute('rel', 'noopener noreferrer')
    expect(screen.queryByRole('link', { name: 'Bad' })).toBeNull() // only http(s) links are ever rendered
    expect(screen.getByRole('link', { name: /help & privacy/i })).toBeInTheDocument()
  })

  it('offers browsing instead of Find my photos when face matching is off', async () => {
    mockFetch(guestApi(session({ face_search: { available: false, consent_given: false, searches_remaining: 0, photos_pending: 0 } })))
    renderApp(<GuestHome />, '/guest')
    expect(await screen.findByRole('link', { name: /browse photos/i })).toHaveAttribute('href', '/guest/albums/all')
    expect(screen.queryByRole('link', { name: /find my photos/i })).toBeNull()
  })
})

describe('guest navigation', () => {
  it('lists only sections that work on this link', () => {
    const labels = (s: GuestSession) => guestNav(s).map((i) => i.label)
    expect(labels(session())).toEqual(['Event home', 'My photos', 'Albums', 'Favourites', 'Help & privacy'])
    expect(labels(session({ highlights_count: 2, can_download: true }))).toEqual(['Event home', 'My photos', 'Albums', 'Highlights', 'Favourites', 'Downloads', 'Help & privacy'])
    expect(labels(session({ access: { kind: 'password', album_scoped: false, preview: false } }))).toContain('Private access')
    expect(labels(session({ face_search: { available: false, consent_given: false, searches_remaining: 0, photos_pending: 0 } }))).not.toContain('My photos')
    expect(labels(session({ access: { kind: 'link', album_scoped: false, preview: true } }))).not.toContain('My photos')
  })

  it('renders the shell with a preview banner for a photographer preview, and adds the manifest only while mounted', async () => {
    mockFetch(guestApi(session({ access: { kind: 'link', album_scoped: false, preview: true } })))
    const { unmount } = renderApp(
      <Routes>
        <Route path="/guest" element={<GuestLayout />}>
          <Route index element={<p>HOME</p>} />
        </Route>
      </Routes>,
      '/guest',
    )
    expect(await screen.findByText('HOME')).toBeInTheDocument()
    const brandBar = document.querySelector('.guest-brand-bar')!
    expect(brandBar).not.toBeNull()
    expect(brandBar).toHaveTextContent('EventLens')
    expect(within(brandBar as HTMLElement).queryAllByRole('link')).toHaveLength(0)
    expect(within(brandBar as HTMLElement).queryAllByRole('button')).toHaveLength(0)
    expect(screen.queryByText(/private to people with the link/i)).toBeNull()
    expect(screen.queryByText(/powered by eventlens/i)).toBeNull()
    const bar = screen.getByText(/this is how guests see the event/i).closest('[role=status]')
    expect(bar).toHaveTextContent(/nothing you do here counts as guest activity/i)
    expect(document.head.querySelector('link[rel=manifest]')).not.toBeNull()
    expect(screen.getAllByRole('navigation', { name: 'Event sections' }).length).toBeGreaterThan(0)
    unmount()
    expect(document.head.querySelector('link[rel=manifest]')).toBeNull()
  })

  it('keeps button colours readable whatever brand colour the studio chose', () => {
    expect(accentVars('#ffee00')['--g-accent']).not.toBe('#ffee00')
    expect(accentVars(null)).toEqual({})
  })
})

describe('guest albums', () => {
  const ui = (
    <Routes>
      <Route path="/guest/albums" element={<GuestAlbums />} />
      <Route path="/guest/albums/:albumId" element={<GuestAlbums />} />
    </Routes>
  )
  it('shows album cards with visible-only counts and an All photos card', async () => {
    mockFetch(guestApi(session()))
    renderApp(ui, '/guest/albums')
    expect(await screen.findByRole('link', { name: /all photos/i })).toHaveAttribute('href', '/guest/albums/all')
    const haldi = screen.getByRole('link', { name: /haldi/i })
    expect(haldi).toHaveTextContent('3 photos')
    expect(haldi.querySelector('img')).toHaveStyle({ objectPosition: '30% 15%' })
    expect(screen.getByRole('link', { name: /mehendi/i })).toHaveTextContent('1 photo')
  })

  it('walks into nested folders with breadcrumbs and asks the server for that folder only', async () => {
    const seen: string[] = []
    mockFetch(
      guestApi(session(), {
        'GET /api/guest/assets': ({ url }: { url: string }) => {
          seen.push(url)
          return { body: { total: 2, items: [photo('p1'), photo('p2')] } }
        },
      } as never),
    )
    renderApp(ui, '/guest/albums/al1')
    await userEvent.click(await screen.findByRole('button', { name: /stage/i }))
    const crumbs = await screen.findByRole('navigation', { name: 'Breadcrumb' })
    expect(within(crumbs).getByRole('button', { name: 'Haldi' })).toBeInTheDocument()
    expect(within(crumbs).getByRole('button', { name: 'Stage' })).toHaveAttribute('aria-current', 'page')
    await waitFor(() => expect(seen.some((u) => u.includes('folder_id=f1'))).toBe(true))
    expect(await screen.findAllByRole('listitem')).not.toHaveLength(0)
    await userEvent.click(screen.getByRole('button', { name: /left/i }))
    await waitFor(() => expect(seen.some((u) => u.includes('folder_id=f2'))).toBe(true))
  })

  it('keeps photos that are in no album reachable through All photos, even with a single album', async () => {
    mockFetch(guestApi(session(), { 'GET /api/guest/tree': { body: { albums: [TREE.albums[0]], folders: [], unfiled_count: 4 } } }))
    renderApp(ui, '/guest/albums')
    expect(await screen.findByRole('link', { name: /all photos/i })).toHaveTextContent('7 photos')
  })

  it('says so when an album is not part of this link or no longer exists', async () => {
    mockFetch(guestApi(session()))
    renderApp(ui, '/guest/albums/gone')
    expect(await screen.findByText(/this album isn.t available/i)).toBeInTheDocument()
  })

  it('shows an empty state instead of blank space when nothing is published', async () => {
    mockFetch(guestApi(session(), { 'GET /api/guest/tree': { body: { albums: [], folders: [], unfiled_count: 0 } } }))
    renderApp(ui, '/guest/albums')
    expect(await screen.findByText(/no photos here yet/i)).toBeInTheDocument()
  })
})

describe('guest highlights, viewer and downloads', () => {
  it('shows highlights, or an honest empty state', async () => {
    mockFetch(guestApi(session(), { 'GET /api/guest/highlights': { body: { total: 2, items: [photo('h1'), photo('h2')] } } }))
    const { unmount } = renderApp(<GuestHighlights />, '/guest/highlights')
    expect(await screen.findByRole('list', { name: 'Highlight photos' })).toBeInTheDocument()
    unmount()
    mockFetch(guestApi(session()))
    renderApp(<GuestHighlights />, '/guest/highlights')
    expect(await screen.findByText(/no highlights right now/i)).toBeInTheDocument()
  })

  it('opens the viewer, moves between photos, favourites, and offers download only when allowed', async () => {
    const fav: string[] = []
    mockFetch(
      guestApi(session(), {
        'GET /api/guest/highlights': { body: { total: 2, items: [photo('h1'), photo('h2', { download_url: '/api/guest/assets/h2/download' })] } },
        'PUT /api/guest/favorites/h1': () => (fav.push('h1'), { body: {} }),
      } as never),
    )
    renderApp(<GuestHighlights />, '/guest/highlights')
    await userEvent.click(await screen.findByRole('button', { name: /open photo 1/i }))
    const viewer = await screen.findByRole('dialog', { name: 'Photo viewer', hidden: true })
    expect(within(viewer).getByText('1 / 2')).toBeInTheDocument()
    expect(within(viewer).queryByRole('button', { name: /download/i })).toBeNull() // this photo has no download
    await userEvent.click(within(viewer).getByRole('button', { name: 'Next photo' }))
    expect(within(viewer).getByText('2 / 2')).toBeInTheDocument()
    expect(within(viewer).getByRole('button', { name: /download/i })).toBeInTheDocument()
    expect(within(viewer).getByRole('button', { name: 'Next photo' })).toBeDisabled()
    await userEvent.click(within(viewer).getByRole('button', { name: 'Previous photo' }))
    await userEvent.click(within(viewer).getByRole('button', { name: /add to favourites/i }))
    await waitFor(() => expect(fav).toEqual(['h1']))
  })

  it('selected photos become one selected-photo ZIP request, not a new download path', async () => {
    const bodies: unknown[] = []
    mockFetch(
      guestApi(session({ can_download: true }), {
        'GET /api/guest/highlights': { body: { total: 2, items: [photo('h1', { download_url: '/d/1' }), photo('h2', { download_url: '/d/2' })] } },
        'POST /api/guest/exports': ({ body }: { body: unknown }) => (bodies.push(JSON.parse(body as string)), { status: 201, body: { id: 'x1', state: 'queued', scope: 'selected' } }),
      } as never),
    )
    renderApp(<GuestHighlights />, '/guest/highlights')
    await userEvent.click(await screen.findByRole('button', { name: 'Select photos' }))
    await userEvent.click(screen.getByRole('button', { name: 'Select photo 1' }))
    await userEvent.click(screen.getByRole('button', { name: 'Select photo 2' }))
    await userEvent.click(screen.getByRole('button', { name: /^download 2$/i }))
    await waitFor(() => expect(bodies).toHaveLength(1))
    expect(bodies[0]).toMatchObject({ scope: 'selected', asset_ids: ['h1', 'h2'] })
  })

  it('downloads page explains when downloads are off and lists ZIP options when on', async () => {
    mockFetch(guestApi(session()))
    const { unmount } = renderApp(<GuestDownloadsPage />, '/guest/downloads')
    expect(await screen.findByText(/downloads aren.t enabled/i)).toBeInTheDocument()
    unmount()
    mockFetch(guestApi(session({ can_download: true, download_quality: 'original' })))
    renderApp(<GuestDownloadsPage />, '/guest/downloads')
    expect(await screen.findByRole('button', { name: /download all 4 photos/i })).toBeInTheDocument()
    expect(screen.getByText(/full-size photos, with location and camera details removed/i)).toBeInTheDocument()
  })
})

describe('guest private access, help and discovery', () => {
  it('private access states what the link allows and never shows a secret', async () => {
    mockFetch(guestApi(session({ access: { kind: 'password', album_scoped: true, preview: false } })))
    renderApp(<GuestAccess />, '/guest/access')
    expect(await screen.findByText(/protected by a password/i)).toBeInTheDocument()
    expect(screen.getByText(/only the album this link was made for/i)).toBeInTheDocument()
    expect(document.body.textContent).not.toMatch(/token|secret/i)
  })

  it('help covers consent withdrawal and explains the real removal request (the studio decides)', async () => {
    const calls: string[] = []
    mockFetch(guestApi(session({ face_search: { available: true, consent_given: true, searches_remaining: 9, photos_pending: 0 } }), { 'POST /api/guest/consent/withdraw': () => (calls.push('w'), { body: {} }) } as never))
    renderApp(<GuestHelp />, '/guest/help')
    expect(await screen.findByRole('heading', { name: /asking for a photo to be removed/i })).toBeInTheDocument()
    expect(screen.getByText(/Ask the studio to remove this photo/i)).toBeInTheDocument()
    expect(screen.getByText(/nothing is removed automatically/i)).toBeInTheDocument()
    expect(screen.getByText(/pending legal review/i)).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Withdraw consent' }))
    await userEvent.click(await screen.findByRole('button', { name: /withdraw and delete/i }))
    await waitFor(() => expect(calls).toEqual(['w']))
  })

  it('face discovery is unavailable in a preview and says nothing is recorded', async () => {
    mockFetch(guestApi(session({ access: { kind: 'link', album_scoped: false, preview: true } })))
    renderApp(<GuestFind />, '/guest/find')
    expect(await screen.findByText(/face matching isn.t available/i)).toBeInTheDocument()
  })
})

describe('photographer side', () => {
  const ev = { id: 'e1', name: 'Wedding', state: 'active', access: [] } as unknown as EventItem
  const host = (el: React.ReactElement) => (
    <Routes>
      <Route element={<Outlet context={{ event: ev }} />}>
        <Route index element={el} />
      </Route>
    </Routes>
  )
  const items = [
    { asset_id: 'a1', position: 0, thumb_url: '/t/a1', original_filename: 'a1.jpg', visible_to_guests: true, reason: null },
    { asset_id: 'a2', position: 1, thumb_url: '/t/a2', original_filename: 'a2.jpg', visible_to_guests: false, reason: 'Hidden from guests' },
  ]
  it('shows highlights in order, flags ones guests cannot see, and reorders/removes through the server', async () => {
    const sent: unknown[] = []
    mockFetch({
      'GET /api/events/e1/highlights': { body: { items, max: 60 } },
      'PUT /api/events/e1/highlights/order': ({ body }: { body: unknown }) => (sent.push(JSON.parse(body as string)), { body: { items: [items[1], items[0]], max: 60 } }),
      'POST /api/events/e1/highlights/remove': ({ body }: { body: unknown }) => (sent.push(JSON.parse(body as string)), { body: { items: [items[0]], max: 60 } }),
    } as never)
    renderApp(host(<EventHighlights />), '/')
    expect(await screen.findByText('Visible to guests')).toBeInTheDocument()
    expect(screen.getByText('Hidden from guests')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Move highlight 1 later' }))
    await waitFor(() => expect(sent[0]).toEqual({ asset_ids: ['a2', 'a1'] }))
    await userEvent.click((await screen.findAllByRole('button', { name: /^Remove highlight/ }))[0]!)
    await waitFor(() => expect(sent).toHaveLength(2))
  })

  it('starts a preview that matches an existing link and opens it in a window, without ever showing a link secret', async () => {
    const sent: unknown[] = []
    const win = { location: { href: '' }, close: vi.fn() }
    vi.stubGlobal('open', vi.fn(() => win))
    mockFetch({
      'GET /api/events/e1/grants': { body: [{ id: 'g1', event_id: 'e1', kind: 'password', label: 'Family', album_id: null, can_download: true, download_quality: 'web', expires_at: null, revoked_at: null, created_at: '2026-12-01T00:00:00Z', active_sessions: 0 }] },
      'GET /api/events/e1/albums': { body: [] },
      'POST /api/events/e1/guest-preview': ({ body }: { body: unknown }) => (sent.push(JSON.parse(body as string)), { body: { path: '/guest', expires_at: '2026-12-15T20:00:00Z', album_id: null, can_download: true, download_quality: 'web', protected: true } }),
    } as never)
    renderApp(host(<EventGuestPreview />), '/')
    await screen.findByRole('option', { name: /same as the link “family”/i })
    await userEvent.selectOptions(screen.getByLabelText(/what should the preview match/i), 'g1')
    await userEvent.click(screen.getByRole('button', { name: 'Preview on mobile' }))
    await waitFor(() => expect(win.location.href).toBe('/guest'))
    expect(sent[0]).toEqual({ grant_id: 'g1' })
    expect(document.body.textContent).not.toMatch(/\/g\/[A-Za-z0-9_-]{8,}/)
  })
})

describe('installable guest app', () => {
  const manifest = JSON.parse(manifestRaw)
  it('the service worker never caches API responses, pages or anything with a query string', () => {
    expect(sw).toMatch(/pathname\.startsWith\('\/api'\)/)
    expect(sw).toMatch(/req\.mode === 'navigate'/)
    expect(sw).toMatch(/!url\.search/)
    expect(sw).toMatch(/startsWith\('\/assets\/'\)/)
    expect(sw).not.toMatch(/cache\.add|addAll/)
  })
  it('the manifest is scoped to the guest area with its own icons', () => {
    expect(manifest.scope).toBe('/guest')
    expect(manifest.start_url).toBe('/guest')
    expect(manifest.icons.some((i: { purpose: string }) => i.purpose === 'maskable')).toBe(true)
  })
})

describe('guest e-mail code (test mode) & EventLens branding', () => {
  it('shows EventLens branding inside the guest shell', async () => {
    mockFetch(guestApi(session()))
    renderApp(
      <Routes>
        <Route path="/guest/*" element={<GuestLayout />}>
          <Route index element={<GuestHome />} />
        </Route>
      </Routes>,
      '/guest',
    )
    expect((await screen.findAllByText(/EventLens/i)).length).toBeGreaterThanOrEqual(1)
  })

  it('asks for an e-mail address only, shows the test code, and enters the gallery', async () => {
    let enteredWithOtp: unknown = null
    mockFetch({
      'POST /api/guest/enter': ({ body }: { body: unknown }) => {
        const parsed = JSON.parse(String(body))
        if (!parsed.otp_code) {
          return {
            status: 401,
            body: { detail: { code: 'otp_required', message: 'Enter your e-mail address to open this gallery.' } },
          }
        }
        enteredWithOtp = parsed
        return { body: session() }
      },
      'POST /api/guest/otp/request': {
        body: {
          channel: 'email',
          contact: 'asha@example.com',
          challenge_token: 'signed-chal',
          test_otp: '654321',
          expires_in: 600,
        },
      },
    } as never)

    renderApp(
      <Routes>
        <Route path="/g/:token" element={<GuestEnter />} />
        <Route path="/guest" element={<p>Gallery opened</p>} />
      </Routes>,
      '/g/tok123',
    )

    expect(await screen.findByRole('heading', { name: /verify to view this gallery/i })).toBeInTheDocument()
    await userEvent.type(screen.getByLabelText(/e-mail address/i), 'asha@example.com')
    await userEvent.click(screen.getByRole('button', { name: 'Get code' }))

    expect(await screen.findByText('654321')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Use code' }))
    await userEvent.click(screen.getByRole('button', { name: /open gallery/i }))

    expect(await screen.findByText('Gallery opened')).toBeInTheDocument()
    expect(enteredWithOtp).toMatchObject({
      token: 'tok123',
      contact: 'asha@example.com',
      otp_code: '654321',
      challenge_token: 'signed-chal',
    })
  })
})
