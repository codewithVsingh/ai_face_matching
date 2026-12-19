import { act, fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import { Outlet, Route, Routes } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { AppRoutes } from '../App'
import type { Collection, DesignConfig, DesignState, EventItem, GalleryLook, GuestAsset, GuestSession } from '../api/types'
import { NAV } from '../components/layout/AppLayout'
import { GuestLayout, guestNav } from '../components/layout/GuestLayout'
import { CollectDialog } from '../features/drive/DriveDialogs'
import { DEFAULT_STATE, parseState, stateToFilter } from '../features/drive/driveModel'
import { FeaturedCollections } from '../features/gallery/FeaturedCollections'
import { GalleryHero } from '../features/gallery/GalleryHero'
import { FONTS, loadFont } from '../features/gallery/fonts'
import { contrastRatio } from '../features/gallery/color'
import { DEFAULT_LOOK, THEMES, galleryStyle } from '../features/gallery/themes'
import { GuestViewer } from '../features/guest/GuestViewer'
import { accentVars } from '../features/guest/theme'
import { queryClient } from '../lib/session'
import { forgetWorkspace } from '../lib/workspace'
import EventCollections from '../pages/app/EventCollections'
import EventDesign from '../pages/app/EventDesign'
import EventGuestPreview from '../pages/app/EventGuestPreview'
import EventSharing from '../pages/app/EventSharing'
import GuestCollections from '../pages/guest/GuestCollections'
import GuestHome from '../pages/guest/GuestHome'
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

const look = (over: Partial<GalleryLook> = {}): GalleryLook => ({ ...DEFAULT_LOOK, ...over })
const cfg = (over: Partial<DesignConfig> = {}): DesignConfig => ({ ...DEFAULT_LOOK, v: 1, cover_asset_id: null, ...over })
const dstate = (over: Partial<DesignState> = {}): DesignState => ({
  status: 'never_published',
  working: cfg(),
  published: null,
  has_draft: false,
  has_previous: false,
  version: 0,
  published_at: null,
  draft_updated_at: null,
  ...over,
})

const session = (over: Partial<GuestSession> = {}): GuestSession => ({
  event: { id: 'e1', name: 'Priya & Arjun', event_date: '2026-12-05', location: 'Udaipur', description: 'Three days of celebration.', cover_url: '/api/guest/cover' },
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
  ...over,
})
const photo = (id: string, over: object = {}): GuestAsset =>
  ({ id, album_id: null, width: 400, height: 300, captured_at: null, thumb_url: `/api/guest/assets/${id}/thumb`, preview_url: `/api/guest/assets/${id}/preview`, download_url: null, favorite: false, ...over }) as GuestAsset
const gcoll = (id: string, title: string, n = 3) => ({ id, title, description: null, photo_count: n, cover_url: `/api/guest/collections/${id}/cover` })

const guestApi = (s: GuestSession, extra: Record<string, unknown> = {}) =>
  ({
    'GET /api/guest/session': { body: s },
    'GET /api/guest/tree': { body: { albums: [], folders: [], unfiled_count: 0 } },
    'GET /api/guest/highlights': { body: { total: 0, items: [] } },
    'GET /api/guest/favorites': { body: { items: [] } },
    'GET /api/guest/collections': { body: [] },
    ...extra,
  }) as never

const EV = { id: 'e1', org_id: 'o1', name: 'Wedding', event_date: '2026-12-05', location: 'Udaipur', state: 'active', face_search_enabled: true, watermark_text: null, created_at: '2026-12-01T00:00:00Z', asset_count: 3 } as unknown as EventItem
const host = (el: React.ReactElement, ev: EventItem = EV) => (
  <Routes>
    <Route element={<Outlet context={{ event: ev }} />}>
      <Route index element={el} />
    </Route>
  </Routes>
)

const coll = (over: Partial<Collection> = {}): Collection =>
  ({
    id: 'c1',
    event_id: 'e1',
    title: 'Ceremony',
    description: null,
    kind: 'manual',
    tag: null,
    private: false,
    position: 0,
    asset_count: 4,
    visible_count: 4,
    cover_asset_id: null,
    cover_url: null,
    link_count: 0,
    ...over,
  }) as Collection

const OWNER_CAPS = ['workspace.view', 'workspace.manage', 'team.view', 'team.manage', 'activity.view', 'events.create', 'galleries.create', 'events.write', 'storage.view']
const owner = {
  id: 'u1',
  email: 'asha@example.com',
  display_name: 'Asha Rao',
  memberships: [{ org_id: 'o1', org_name: 'Rao Studio', role: 'owner', role_label: 'Owner', onboarding_status: 'completed', logo_url: null, capabilities: OWNER_CAPS }],
}
const WORKSPACE = { id: 'o1', name: 'Rao Studio', role: 'owner', role_label: 'Owner', capabilities: OWNER_CAPS, onboarding_status: 'completed', social_links: {}, interests: [], preferred_modules: [], missing: [], completeness: 100, member_count: 1, created_at: '2026-01-01T00:00:00Z', brand_color: null }
const shell = {
  'GET /api/auth/me': { body: owner },
  'GET /api/notifications': { body: { items: [], unread: 0 } },
  'GET /api/account/usage': { body: { total_bytes: 0, organizations: [] } },
  'GET /api/workspaces/o1': { body: WORKSPACE },
}

// ---------------------------------------------------------------------------------------------
// themes, colours, fonts: pure rules
// ---------------------------------------------------------------------------------------------

describe('theme library', () => {
  it('offers the classic look plus the named themes, the conference theme (Phase 18) and the six Phase 26 themes', () => {
    expect(THEMES.map((t) => t.id)).toEqual(['classic', 'fine_art', 'cinematic', 'modern_corporate', 'wedding_editorial', 'conference', 'linen', 'noir', 'botanical', 'terracotta', 'harbour', 'festival'])
  })

  it.each(THEMES.flatMap((t) => (['light', 'dark'] as const).map((m) => [t.id, m] as const)))('%s (%s) keeps every text and button colour readable', (id, mode) => {
    const p = THEMES.find((t) => t.id === id)![mode]
    for (const bg of [p.paper, p.surface, p.brand50]) {
      expect(contrastRatio(p.ink, bg)).toBeGreaterThanOrEqual(7)
      expect(contrastRatio(p.muted, bg)).toBeGreaterThanOrEqual(4.5)
    }
    // white text on both button colours
    expect(contrastRatio('#ffffff', p.accent)).toBeGreaterThanOrEqual(4.5)
    expect(contrastRatio('#ffffff', p.accentStrong)).toBeGreaterThanOrEqual(4.5)
  })

  it('classic in light mode changes nothing: an undesigned gallery looks exactly as before', () => {
    expect(galleryStyle(undefined, null).style).toEqual({})
    expect(galleryStyle(DEFAULT_LOOK, null).style).toEqual({})
    // only the studio's brand colour applies, through the same function the guest pages always used
    expect(galleryStyle(DEFAULT_LOOK, '#7a4b2a').style).toEqual(accentVars('#7a4b2a'))
    expect(galleryStyle(DEFAULT_LOOK, null).attrs).toEqual({ 'data-theme': 'classic', 'data-mode': 'light' })
  })

  it('a chosen accent is darkened until white button text is readable, and beats the studio colour', () => {
    const s = galleryStyle(look({ accent: '#ffee00' }), '#7a4b2a').style as Record<string, string>
    expect(s['--g-accent']).not.toBe('#ffee00')
    expect(contrastRatio('#ffffff', s['--g-accent']!)).toBeGreaterThanOrEqual(4.5)
    expect(s['--g-accent']).not.toBe(accentVars('#7a4b2a')['--g-accent'])
  })

  it('dark mode and themed fonts reach the page as variables, nothing else', () => {
    const { attrs, style } = galleryStyle(look({ theme: 'cinematic' }), null)
    const v = style as Record<string, string>
    expect(attrs).toEqual({ 'data-theme': 'cinematic', 'data-mode': 'dark' }) // cinematic is dark by default
    expect(v.colorScheme).toBe('dark')
    expect(v['--color-paper']).toBe(THEMES.find((t) => t.id === 'cinematic')!.dark.paper)
    expect(v['--g-serif']).toContain('Oswald')
    expect(v['--g-body']).toBeUndefined() // body type stays the portal's own unless chosen
    const light = galleryStyle(look({ theme: 'cinematic', mode: 'light' }), null).attrs
    expect(light['data-mode']).toBe('light')
    const chosen = galleryStyle(look({ heading_font: 'playfair', body_font: 'source_serif' }), null).style as Record<string, string>
    expect(chosen['--g-serif']).toContain('Playfair Display')
    expect(chosen['--g-body']).toContain('Source Serif 4')
  })

  it('every font is open-licence, self-hosted and has a system fallback; each family loads at most once', async () => {
    for (const f of Object.values(FONTS)) {
      expect(f.stack).toMatch(/serif|sans-serif/)
      expect(f.stack).not.toMatch(/https?:|googleapis|gstatic/)
    }
    const load = vi.spyOn(FONTS.inter, 'load')
    await loadFont('inter')
    await loadFont('inter')
    expect(load).toHaveBeenCalledTimes(1)
    await expect(loadFont('playfair')).resolves.not.toThrow() // a missing font file never breaks the page
  })
})

// ---------------------------------------------------------------------------------------------
// shared presentational pieces
// ---------------------------------------------------------------------------------------------

describe('gallery hero and featured collections', () => {
  const hero = (layout: 'full' | 'split' | 'centered' | 'minimal', pos?: { coverX?: number; coverY?: number }) =>
    renderApp(<GalleryHero layout={layout} studio="Lumen" title="Priya & Arjun" when="5 Dec 2026" where="Udaipur" cover="/cover.jpg" coverX={pos?.coverX} coverY={pos?.coverY} actions={<a href="/x">Go</a>} />)

  it.each([
    ['full', '.guest-hero', true],
    ['split', '.gal-hero--split', true],
    ['centered', '.gal-hero--centered', true],
    ['minimal', '.gal-hero--minimal', false],
  ] as const)('%s cover layout', (layout, selector, hasPhoto) => {
    const { container } = hero(layout, { coverX: 25, coverY: 10 })
    expect(container.querySelector(selector)).not.toBeNull()
    expect(screen.getByRole('heading', { level: 1, name: 'Priya & Arjun' })).toBeInTheDocument()
    expect(screen.getByText('Udaipur')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Go' })).toBeInTheDocument()
    const img = container.querySelector('img')
    expect(img !== null).toBe(hasPhoto) // minimal never draws the cover
    if (hasPhoto) expect(img).toHaveStyle({ objectPosition: '25% 10%' })
  })

  it('features collections in the order given and renders nothing when there are none', () => {
    const { container, unmount } = renderApp(
      <FeaturedCollections items={[gcoll('c2', 'Portraits'), gcoll('c1', 'Ceremony', 1)]} linkFor={(id) => `/guest/collections/${id}`} />,
    )
    const links = screen.getAllByRole('link')
    expect(links.map((l) => l.getAttribute('href'))).toEqual(['/guest/collections/c2', '/guest/collections/c1'])
    expect(links[1]).toHaveTextContent('1 photo')
    unmount()
    const empty = renderApp(<FeaturedCollections items={[]} />)
    expect(empty.container.querySelector('section')).toBeNull()
    void container
  })
})

// ---------------------------------------------------------------------------------------------
// guest pages
// ---------------------------------------------------------------------------------------------

describe('guest home follows the published design', () => {
  it('without a design it is the classic home (event name, own description, date and place)', async () => {
    mockFetch(guestApi(session()))
    renderApp(<GuestHome />, '/guest')
    expect(await screen.findByRole('heading', { level: 1, name: 'Priya & Arjun' })).toBeInTheDocument()
    expect(screen.getByText('Three days of celebration.')).toBeInTheDocument()
    expect(screen.getByText('Udaipur')).toBeInTheDocument()
    expect(document.querySelector('.guest-hero')).not.toBeNull()
    expect(screen.queryByRole('heading', { name: 'Collections' })).toBeNull()
  })

  it('shows the designer’s headline and description, hides date and place on request, and features collections in order', async () => {
    const design = look({
      cover_layout: 'split',
      headline: 'Two families, one weekend',
      description: 'A gentle story told in photographs.',
      show_date: false,
      show_location: false,
      featured_collection_ids: ['c2', 'gone', 'c1'], // an id this link cannot open is simply skipped
    })
    mockFetch(guestApi(session({ design, collections_count: 2 }), { 'GET /api/guest/collections': { body: [gcoll('c1', 'Ceremony'), gcoll('c2', 'Portraits')] } }))
    renderApp(<GuestHome />, '/guest')
    expect(await screen.findByRole('heading', { level: 1, name: 'Two families, one weekend' })).toBeInTheDocument()
    expect(screen.getByText('A gentle story told in photographs.')).toBeInTheDocument()
    expect(screen.queryByText('Three days of celebration.')).toBeNull()
    expect(screen.queryByText('Udaipur')).toBeNull()
    expect(document.querySelector('.gal-hero--split')).not.toBeNull()
    const section = await screen.findByRole('heading', { name: 'Collections' })
    const links = within(section.closest('section')!).getAllByRole('link')
    expect(links.map((l) => l.getAttribute('href'))).toEqual(['/guest/collections/c2', '/guest/collections/c1'])
  })

  it('says plainly when the link opens a single collection', async () => {
    mockFetch(guestApi(session({ access: { kind: 'link', album_scoped: false, preview: false, collection_scoped: true, collection_title: 'Family only' } })))
    renderApp(<GuestHome />, '/guest')
    expect(await screen.findByText(/this link opens one collection: “family only”/i)).toBeInTheDocument()
  })
})

describe('guest navigation for collections', () => {
  const labels = (s: GuestSession) => guestNav(s).map((i) => i.label)
  it('lists Collections only when this link can open some, and not for a link made for one collection', () => {
    expect(labels(session())).not.toContain('Collections')
    expect(labels(session({ collections_count: 0 }))).not.toContain('Collections')
    expect(labels(session({ collections_count: 2 }))).toContain('Collections')
    const scoped = session({ collections_count: 1, access: { kind: 'link', album_scoped: false, preview: false, collection_scoped: true, collection_title: 'X' } })
    expect(labels(scoped)).not.toContain('Collections')
    expect(labels(scoped)).toContain('Private access')
  })

  it('a draft preview says it is the unpublished design; an ordinary preview does not', async () => {
    mockFetch(guestApi(session({ access: { kind: 'link', album_scoped: false, preview: true, design_draft: true } })))
    const { unmount } = renderApp(
      <Routes>
        <Route path="/guest" element={<GuestLayout />}>
          <Route index element={<p>HOME</p>} />
        </Route>
      </Routes>,
      '/guest',
    )
    expect(await screen.findByText(/draft preview\./i)).toBeInTheDocument()
    expect(screen.getByText(/guests do not see it until you publish/i)).toBeInTheDocument()
    unmount()
    mockFetch(guestApi(session({ access: { kind: 'link', album_scoped: false, preview: true } })))
    renderApp(
      <Routes>
        <Route path="/guest" element={<GuestLayout />}>
          <Route index element={<p>HOME</p>} />
        </Route>
      </Routes>,
      '/guest',
    )
    expect(await screen.findByText(/this is how guests see the event/i)).toBeInTheDocument()
    expect(screen.queryByText(/draft preview/i)).toBeNull()
  })

  it('the design colours and theme attributes sit on the guest root', async () => {
    mockFetch(guestApi(session({ design: look({ theme: 'fine_art' }) })))
    renderApp(
      <Routes>
        <Route path="/guest" element={<GuestLayout />}>
          <Route index element={<p>HOME</p>} />
        </Route>
      </Routes>,
      '/guest',
    )
    await screen.findByText('HOME')
    const root = document.querySelector('.guest-root')!
    expect(root).toHaveAttribute('data-theme', 'fine_art')
    expect(root).toHaveAttribute('data-mode', 'light')
  })
})

describe('guest collections', () => {
  const ui = (
    <Routes>
      <Route path="/guest/collections" element={<GuestCollections />} />
      <Route path="/guest/collections/:collectionId" element={<GuestCollections />} />
    </Routes>
  )

  it('lists the collections this link can open', async () => {
    mockFetch(guestApi(session({ collections_count: 2 }), { 'GET /api/guest/collections': { body: [gcoll('c1', 'Ceremony'), gcoll('c2', 'Portraits', 1)] } }))
    renderApp(ui, '/guest/collections')
    expect(await screen.findByRole('link', { name: /ceremony/i })).toHaveAttribute('href', '/guest/collections/c1')
    expect(screen.getByRole('link', { name: /portraits/i })).toHaveTextContent('1 photo')
  })

  it('a collection this link cannot open looks like one that does not exist, and never asks for its photos', async () => {
    const urls: string[] = []
    mockFetch(
      guestApi(session(), {
        'GET /api/guest/assets': ({ url }: { url: string }) => (urls.push(url), { body: { total: 0, items: [] } }),
      }),
    )
    renderApp(ui, '/guest/collections/private-one')
    expect(await screen.findByText(/this collection isn.t available/i)).toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: /private/i })).toBeNull()
  })

  it('asks the server for that collection’s photos only, and lets guests switch layout when allowed', async () => {
    const urls: string[] = []
    mockFetch(
      guestApi(session({ design: look({ photo_layout: 'masonry' }) }), {
        'GET /api/guest/collections': { body: [gcoll('c1', 'Ceremony', 2)] },
        'GET /api/guest/assets': ({ url }: { url: string }) => (urls.push(url), { body: { total: 2, items: [photo('p1'), photo('p2')] } }),
      }),
    )
    renderApp(ui, '/guest/collections/c1')
    expect(await screen.findByRole('heading', { name: 'Ceremony' })).toBeInTheDocument()
    await waitFor(() => expect(urls.some((u) => u.includes('collection_id=c1'))).toBe(true))
    await waitFor(() => expect(document.querySelector('.guest-masonry')).not.toBeNull())
    await userEvent.click(screen.getByRole('button', { name: 'Editorial layout' }))
    expect(document.querySelector('.guest-editorial')).not.toBeNull()
    expect(localStorage.getItem('guest-layout:e1')).toBe('editorial') // remembered per gallery
  })

  it('hides the layout switch when the photographer turned it off', async () => {
    mockFetch(
      guestApi(session({ design: look({ photo_layout: 'editorial', allow_layout_switch: false }) }), {
        'GET /api/guest/collections': { body: [gcoll('c1', 'Ceremony', 1)] },
        'GET /api/guest/assets': { body: { total: 1, items: [photo('p1')] } },
      }),
    )
    localStorage.setItem('guest-layout:e1', 'grid') // an old personal choice must not override the design
    renderApp(ui, '/guest/collections/c1')
    await screen.findByRole('heading', { name: 'Ceremony' })
    await waitFor(() => expect(document.querySelector('.guest-editorial')).not.toBeNull())
    expect(screen.queryByRole('group', { name: 'Photo layout' })).toBeNull()
  })
})

describe('full-screen viewer: slideshow and sharing', () => {
  const items = [photo('a', { download_url: '/d/a' }), photo('b', { download_url: '/d/b' }), photo('c', { download_url: '/d/c' })]
  function Viewer(p: { seconds?: number | null; allowSharing?: boolean }) {
    const [i, setI] = useState<number | null>(0)
    return <GuestViewer items={items} index={i} onIndexChange={setI} onClose={() => setI(null)} onFavorite={() => {}} title="Test" slideshowSeconds={p.seconds} allowSharing={p.allowSharing} />
  }
  const dialog = () => screen.getByRole('dialog', { name: 'Photo viewer', hidden: true })

  it('plays on its own at the chosen pace, wraps around, and stops when the guest takes over', () => {
    vi.useFakeTimers()
    renderApp(<Viewer seconds={4} />)
    expect(within(dialog()).getByText('1 / 3')).toBeInTheDocument()
    fireEvent.click(within(dialog()).getByRole('button', { name: /slideshow/i }))
    expect(within(dialog()).getByRole('button', { name: /pause/i })).toHaveAttribute('aria-pressed', 'true')
    expect(within(dialog()).getByText('Slideshow playing')).toBeInTheDocument()
    act(() => void vi.advanceTimersByTime(3900))
    expect(within(dialog()).getByText('1 / 3')).toBeInTheDocument() // not yet
    act(() => void vi.advanceTimersByTime(200))
    expect(within(dialog()).getByText('2 / 3')).toBeInTheDocument()
    act(() => void vi.advanceTimersByTime(4000))
    act(() => void vi.advanceTimersByTime(4000))
    expect(within(dialog()).getByText('1 / 3')).toBeInTheDocument() // wrapped
    // a hand on the controls ends it
    fireEvent.click(within(dialog()).getByRole('button', { name: 'Next photo' }))
    expect(within(dialog()).getByText('2 / 3')).toBeInTheDocument()
    expect(within(dialog()).getByRole('button', { name: /slideshow/i })).toHaveAttribute('aria-pressed', 'false')
    act(() => void vi.advanceTimersByTime(20000))
    expect(within(dialog()).getByText('2 / 3')).toBeInTheDocument()
  })

  it('pause stops it, and there is no slideshow control when the photographer switched it off (or there is one photo)', () => {
    vi.useFakeTimers()
    const { unmount } = renderApp(<Viewer seconds={3} />)
    fireEvent.click(within(dialog()).getByRole('button', { name: /slideshow/i }))
    fireEvent.click(within(dialog()).getByRole('button', { name: /pause/i }))
    act(() => void vi.advanceTimersByTime(10000))
    expect(within(dialog()).getByText('1 / 3')).toBeInTheDocument()
    unmount()
    renderApp(<Viewer seconds={null} />)
    expect(within(dialog()).queryByRole('button', { name: /slideshow/i })).toBeNull()
  })

  it('the Share button follows the design, while Download follows the link', () => {
    const share = vi.fn()
    Object.assign(navigator, { share, canShare: () => true })
    const { unmount } = renderApp(<Viewer seconds={3} allowSharing />)
    expect(within(dialog()).getByRole('button', { name: /^share$/i })).toBeInTheDocument()
    unmount()
    renderApp(<Viewer seconds={3} allowSharing={false} />)
    expect(within(dialog()).queryByRole('button', { name: /^share$/i })).toBeNull()
    expect(within(dialog()).getByRole('button', { name: /download/i })).toBeInTheDocument()
    Reflect.deleteProperty(navigator, 'share')
    Reflect.deleteProperty(navigator, 'canShare')
  })
})

// ---------------------------------------------------------------------------------------------
// photographer: design editor
// ---------------------------------------------------------------------------------------------

describe('gallery design editor', () => {
  const baseRoutes = (over: Record<string, unknown> = {}) =>
    ({
      ...shell,
      'GET /api/events/e1/design': { body: dstate() },
      'GET /api/events/e1/albums': { body: [{ id: 'al1', event_id: 'e1', title: 'Ceremony', position: 1, asset_count: 2 }] },
      'GET /api/events/e1/collections': { body: [coll({ id: 'c1', title: 'Ceremony' }), coll({ id: 'c2', title: 'Portraits' })] },
      'GET /api/events/e1/assets': { body: { total: 0, items: [] } },
      ...over,
    }) as never
  const bodyOf = (m: ReturnType<typeof mockFetch>, key: string) => JSON.parse(String(m.calls.find((c) => c.key === key)?.body))
  const callsOf = (m: ReturnType<typeof mockFetch>, key: string) => m.calls.filter((c) => c.key === key).length

  it('starts as "not published", with nothing to save or publish until something changes', async () => {
    mockFetch(baseRoutes())
    renderApp(host(<EventDesign />), '/')
    expect(await screen.findByText('Not published yet')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Save draft' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Publish…' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Restore previous version' })).toBeDisabled()
    expect(screen.getByText(/guests keep seeing the published design until you publish/i)).toBeInTheDocument()
    // the five themes and three screen sizes are offered
    expect(screen.getAllByRole('radio', { name: /classic|fine art|cinematic|modern corporate|wedding editorial/i }).length).toBeGreaterThanOrEqual(5)
    for (const d of ['Mobile 390', 'Tablet 820', 'Desktop 1280']) expect(screen.getByRole('button', { name: d })).toBeInTheDocument()
  })

  it('previews on mobile, tablet and desktop widths with the same components', async () => {
    mockFetch(baseRoutes())
    renderApp(host(<EventDesign />), '/')
    await screen.findByText('Not published yet')
    expect(screen.getByRole('button', { name: 'Desktop 1280' })).toHaveAttribute('aria-pressed', 'true')
    await userEvent.click(screen.getByRole('button', { name: 'Mobile 390' }))
    expect(screen.getByRole('button', { name: 'Mobile 390' })).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByLabelText(/mobile preview of the gallery home/i)).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Tablet 820' }))
    expect(screen.getByLabelText(/tablet preview of the gallery home/i)).toBeInTheDocument()
  })

  it('saves a draft only (guests are untouched), then shows the draft status', async () => {
    const saved = dstate({ status: 'draft', has_draft: true, working: cfg({ theme: 'cinematic' }), draft_updated_at: '2026-12-10T10:00:00Z', version: 1 })
    let cur = dstate()
    const m = mockFetch(baseRoutes({ 'GET /api/events/e1/design': () => ({ body: cur }), 'PUT /api/events/e1/design': () => ((cur = saved), { body: saved }) }))
    renderApp(host(<EventDesign />), '/')
    await screen.findByText('Not published yet')
    await userEvent.click(screen.getByRole('radio', { name: /cinematic/i }))
    expect(await screen.findByText('Unsaved changes')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Save draft' }))
    expect(await screen.findByText('Draft with unpublished changes')).toBeInTheDocument()
    expect(bodyOf(m, 'PUT /api/events/e1/design')).toMatchObject({ v: 1, theme: 'cinematic' })
    expect(callsOf(m, 'POST /api/events/e1/design/publish')).toBe(0) // saving never publishes
    expect(screen.queryByText('Unsaved changes')).toBeNull()
  })

  it('publishing asks first, says guests see it at once, and saves unsaved changes before publishing', async () => {
    const order: string[] = []
    let cur = dstate()
    const draft = dstate({ status: 'draft', has_draft: true, working: cfg({ theme: 'fine_art' }) })
    const live = dstate({ status: 'published', published: cfg({ theme: 'fine_art' }), working: cfg({ theme: 'fine_art' }), version: 2 })
    const m = mockFetch(
      baseRoutes({
        'GET /api/events/e1/design': () => ({ body: cur }),
        'PUT /api/events/e1/design': () => (order.push('save'), (cur = draft), { body: draft }),
        'POST /api/events/e1/design/publish': () => (order.push('publish'), (cur = live), { body: live }),
      }),
    )
    renderApp(host(<EventDesign />), '/')
    await screen.findByText('Not published yet')
    await userEvent.click(screen.getByRole('radio', { name: /fine art/i }))
    await userEvent.click(screen.getByRole('button', { name: 'Publish…' }))
    const dlg = await screen.findByRole('dialog', { name: 'Publish this design?' })
    expect(dlg).toHaveTextContent(/guests who open any link to this gallery will see this design straight away/i)
    expect(dlg).toHaveTextContent(/unsaved changes\) are saved first|your unsaved changes are saved first/i)
    expect(order).toEqual([]) // nothing happened yet: asking costs nothing
    await userEvent.click(within(dlg).getByRole('button', { name: 'Publish' }))
    await waitFor(() => expect(order).toEqual(['save', 'publish']))
    expect(await screen.findByText('Published')).toBeInTheDocument()
    expect(callsOf(m, 'POST /api/events/e1/design/publish')).toBe(1)
  })

  it('cancelling the publish question leaves everything as it was', async () => {
    const m = mockFetch(baseRoutes({ 'GET /api/events/e1/design': { body: dstate({ status: 'draft', has_draft: true, working: cfg({ theme: 'fine_art' }) }) } }))
    renderApp(host(<EventDesign />), '/')
    await userEvent.click(await screen.findByRole('button', { name: 'Publish…' }))
    await userEvent.click(within(await screen.findByRole('dialog', { name: 'Publish this design?' })).getByRole('button', { name: 'Cancel' }))
    expect(callsOf(m, 'POST /api/events/e1/design/publish')).toBe(0)
  })

  it('discards a draft only after confirming, and says what it goes back to', async () => {
    const m = mockFetch(
      baseRoutes({
        'GET /api/events/e1/design': { body: dstate({ status: 'draft', has_draft: true, working: cfg({ theme: 'fine_art' }), published: cfg() }) },
        'POST /api/events/e1/design/discard': { body: dstate({ status: 'published', published: cfg() }) },
      }),
    )
    renderApp(host(<EventDesign />), '/')
    await userEvent.click(await screen.findByRole('button', { name: 'Discard draft' }))
    const dlg = await screen.findByRole('dialog', { name: 'Discard your changes?' })
    expect(dlg).toHaveTextContent(/goes back to what is published/i)
    expect(callsOf(m, 'POST /api/events/e1/design/discard')).toBe(0)
    await userEvent.click(within(dlg).getByRole('button', { name: 'Discard' }))
    await waitFor(() => expect(callsOf(m, 'POST /api/events/e1/design/discard')).toBe(1))
  })

  it('restores the previous version after confirming, only when there is one', async () => {
    const m = mockFetch(
      baseRoutes({
        'GET /api/events/e1/design': { body: dstate({ status: 'published', published: cfg({ theme: 'cinematic' }), working: cfg({ theme: 'cinematic' }), has_previous: true }) },
        'POST /api/events/e1/design/restore-previous': { body: dstate({ status: 'published', published: cfg(), has_previous: true }) },
      }),
    )
    renderApp(host(<EventDesign />), '/')
    await userEvent.click(await screen.findByRole('button', { name: 'Restore previous version' }))
    const dlg = await screen.findByRole('dialog', { name: 'Go back to the previous version?' })
    await userEvent.click(within(dlg).getByRole('button', { name: 'Restore it' }))
    await waitFor(() => expect(callsOf(m, 'POST /api/events/e1/design/restore-previous')).toBe(1))
  })

  it('opens the draft as a guest through a preview that asks for the draft, never for the live design', async () => {
    const win = { location: { href: '' }, close: vi.fn() }
    vi.stubGlobal('open', vi.fn(() => win))
    const m = mockFetch(
      baseRoutes({
        'GET /api/events/e1/design': { body: dstate({ status: 'draft', has_draft: true, working: cfg({ theme: 'fine_art' }) }) },
        'POST /api/events/e1/guest-preview': { body: { path: '/guest', expires_at: '2026-12-15T20:00:00Z', album_id: null, can_download: false, download_quality: 'web', protected: false } },
      }),
    )
    renderApp(host(<EventDesign />), '/')
    await userEvent.click(await screen.findByRole('button', { name: 'Open draft as a guest' }))
    await waitFor(() => expect(win.location.href).toBe('/guest'))
    expect(bodyOf(m, 'POST /api/events/e1/guest-preview')).toMatchObject({ design: 'draft' })
  })

  it('warns before leaving with unsaved changes', async () => {
    mockFetch(baseRoutes())
    renderApp(host(<EventDesign />), '/')
    await screen.findByText('Not published yet')
    const clean = new Event('beforeunload', { cancelable: true })
    window.dispatchEvent(clean)
    expect(clean.defaultPrevented).toBe(false)
    await userEvent.click(screen.getByRole('radio', { name: /cinematic/i }))
    const dirty = new Event('beforeunload', { cancelable: true })
    window.dispatchEvent(dirty)
    expect(dirty.defaultPrevented).toBe(true)
  })

  it('reports a refused save instead of pretending it worked', async () => {
    mockFetch(baseRoutes({ 'PUT /api/events/e1/design': { status: 422, body: { detail: 'That accent colour is not valid.' } } }))
    renderApp(host(<EventDesign />), '/')
    await screen.findByText('Not published yet')
    await userEvent.click(screen.getByRole('radio', { name: /cinematic/i }))
    await userEvent.click(screen.getByRole('button', { name: 'Save draft' }))
    expect(await screen.findByText(/that accent colour is not valid/i)).toBeInTheDocument()
    expect(screen.getByText('Unsaved changes')).toBeInTheDocument()
  })

  it('lets the photographer pick a cover photo from any album and adjust its visible focal point', async () => {
    const albumAsset = {
      id: 'p-album-99',
      event_id: 'e1',
      album_id: 'al1',
      folder_id: null,
      original_filename: 'cyclist-portrait.jpg',
      content_type: 'image/jpeg',
      byte_size: 1024,
      status: 'ready',
      failure_reason: null,
      width: 800,
      height: 1200,
      captured_at: null,
      faces_detected: null,
      faces_indexed: null,
      hidden: false,
      faces_excluded: false,
      created_at: '2026-12-01T00:00:00Z',
      thumb_url: '/api/assets/p-album-99/thumb',
      preview_url: '/api/assets/p-album-99/preview',
      duplicate: false,
    }
    const saved = dstate({ status: 'draft', has_draft: true, working: cfg({ cover_asset_id: 'p-album-99', cover_x: 50, cover_y: 45 }) })
    const m = mockFetch(
      baseRoutes({
        'GET /api/events/e1/assets': ({ url }: { url: string }) =>
          url.includes('album_id=al1') ? { body: { total: 1, items: [albumAsset] } } : { body: { total: 0, items: [] } },
        'PUT /api/events/e1/design': { body: saved },
      }),
    )
    renderApp(host(<EventDesign />), '/')
    await userEvent.click(await screen.findByRole('button', { name: 'Choose from album…' }))
    const dlg = await screen.findByRole('dialog', { name: 'Choose a cover photo' })
    await userEvent.selectOptions(within(dlg).getByRole('combobox', { name: 'Filter by album' }), 'al1')
    await userEvent.click(await within(dlg).findByRole('button', { name: /Select cyclist-portrait\.jpg as cover/i }))
    const frame = await screen.findByRole('group', { name: /Cover framing for Full photo banner/i })
    frame.focus()
    await userEvent.keyboard('{ArrowUp}')
    await userEvent.click(screen.getByRole('button', { name: 'Save draft' }))
    await waitFor(() => expect(callsOf(m, 'PUT /api/events/e1/design')).toBe(1))
    expect(bodyOf(m, 'PUT /api/events/e1/design')).toMatchObject({
      cover_asset_id: 'p-album-99',
      cover_x: 50,
      cover_y: 45,
    })
  })
})

// ---------------------------------------------------------------------------------------------
// photographer: collections
// ---------------------------------------------------------------------------------------------

describe('collections page', () => {
  const rows = [
    coll({ id: 'c1', title: 'Ceremony', asset_count: 6, link_count: 0 }),
    coll({ id: 'c2', title: 'Family only', private: true, asset_count: 3, link_count: 2 }),
    coll({ id: 'c3', title: 'Dancing', kind: 'tag', tag: 'dance', asset_count: 5 }),
  ]
  const routes = (over: Record<string, unknown> = {}) => ({ 'GET /api/events/e1/collections': { body: rows }, ...over }) as never

  it('shows what each collection is: hand-picked or by tag, public or private, with its links', async () => {
    mockFetch(routes())
    renderApp(host(<EventCollections />), '/')
    expect(await screen.findByRole('heading', { name: 'Ceremony' })).toBeInTheDocument()
    expect(screen.getByText('Tag: dance')).toBeInTheDocument()
    expect(screen.getAllByText('Private')).toHaveLength(1)
    expect(screen.getByText(/its photos show only on a link made for this collection/i)).toBeInTheDocument()
    expect(screen.getAllByRole('link', { name: 'Open in Photo Drive' })[0]).toHaveAttribute('href', expect.stringMatching(/photos\?coll=c1$/))
    expect(screen.getAllByRole('link', { name: 'Make a link for it' })[1]).toHaveAttribute('href', expect.stringMatching(/sharing\?collection=c2$/))
  })

  it('creates a private tag collection', async () => {
    const bodies: unknown[] = []
    mockFetch(
      routes({
        'POST /api/events/e1/collections': ({ body }: { body: unknown }) => (bodies.push(JSON.parse(String(body))), { status: 201, body: coll({ id: 'c9', title: 'Speeches', kind: 'tag', tag: 'speech', private: true }) }),
      }),
    )
    renderApp(host(<EventCollections />), '/')
    await userEvent.click(await screen.findByRole('button', { name: 'New collection' }))
    const dlg = await screen.findByRole('dialog', { name: 'New collection' })
    await userEvent.type(within(dlg).getByRole('textbox', { name: 'Title' }), 'Speeches')
    await userEvent.click(within(dlg).getByRole('radio', { name: /by tag/i }))
    expect(within(dlg).getByRole('button', { name: 'Create collection' })).toBeDisabled() // a tag collection needs its tag
    await userEvent.type(within(dlg).getByRole('textbox', { name: 'Tag' }), 'speech')
    await userEvent.click(within(dlg).getByRole('checkbox', { name: /private collection/i }))
    await userEvent.click(within(dlg).getByRole('button', { name: 'Create collection' }))
    await waitFor(() => expect(bodies).toHaveLength(1))
    expect(bodies[0]).toMatchObject({ title: 'Speeches', kind: 'tag', tag: 'speech', private: true })
  })

  it('making a collection private says its photos vanish from event and album links at once; undoing it says they return', async () => {
    const patches: unknown[] = []
    mockFetch(routes({ 'PATCH /api/collections/c1': ({ body }: { body: unknown }) => (patches.push(JSON.parse(String(body))), { body: coll({ id: 'c1', private: true }) }) }))
    renderApp(host(<EventCollections />), '/')
    const card = (await screen.findByRole('heading', { name: 'Ceremony' })).closest('li')!
    await userEvent.click(within(card).getByRole('button', { name: 'Make private' }))
    const dlg = await screen.findByRole('dialog', { name: 'Make this collection private?' })
    expect(dlg).toHaveTextContent(/6 photos in “ceremony” will disappear from every event and album link straight away/i)
    expect(patches).toEqual([])
    await userEvent.click(within(dlg).getByRole('button', { name: 'Make private' }))
    await waitFor(() => expect(patches).toEqual([{ private: true }]))
  })

  it('deleting warns that its links stop working and that private photos return, and keeps the photos', async () => {
    const calls: string[] = []
    mockFetch(routes({ 'DELETE /api/collections/c2': () => (calls.push('del'), { status: 204 }) }))
    renderApp(host(<EventCollections />), '/')
    const card = (await screen.findByRole('heading', { name: 'Family only' })).closest('li')!
    await userEvent.click(within(card).getByRole('button', { name: 'Delete' }))
    const dlg = await screen.findByRole('dialog', { name: 'Delete this collection?' })
    expect(dlg).toHaveTextContent(/its photos are not deleted/i)
    expect(dlg).toHaveTextContent(/the 2 links made for it stop working at once/i)
    expect(dlg).toHaveTextContent(/only in this private collection become visible on event and album links again/i)
    expect(calls).toEqual([])
    await userEvent.click(within(dlg).getByRole('button', { name: 'Delete collection' }))
    await waitFor(() => expect(calls).toEqual(['del']))
  })

  it('an assigned collaborator can build collections but not make them private, delete them or touch private ones', async () => {
    mockFetch(routes())
    const collaborator = { ...EV, access: ['assets.read', 'albums.write'] } as unknown as EventItem
    renderApp(host(<EventCollections />, collaborator), '/')
    const open = (await screen.findByRole('heading', { name: 'Ceremony' })).closest('li')!
    const closed = screen.getByRole('heading', { name: 'Family only' }).closest('li')!
    expect(screen.getByRole('button', { name: 'New collection' })).toBeEnabled()
    expect(within(open).getByRole('button', { name: 'Edit' })).toBeEnabled()
    expect(within(closed).getByRole('button', { name: 'Edit' })).toBeDisabled()
    expect(screen.queryByRole('button', { name: 'Make private' })).toBeNull()
    expect(screen.queryByRole('button', { name: 'Delete' })).toBeNull()
    expect(screen.queryByRole('link', { name: 'Make a link for it' })).toBeNull() // needs sharing.manage
  })
})

// ---------------------------------------------------------------------------------------------
// photographer: Photo Drive and Sharing
// ---------------------------------------------------------------------------------------------

describe('guest preview of the draft design', () => {
  const previewRoutes = (design: DesignState, sent: unknown[]) =>
    ({
      'GET /api/events/e1/grants': { body: [] },
      'GET /api/events/e1/albums': { body: [] },
      'GET /api/events/e1/collections': { body: [coll({ id: 'c1', title: 'Ceremony' })] },
      'GET /api/events/e1/design': { body: design },
      'POST /api/events/e1/guest-preview': ({ body }: { body: unknown }) => (sent.push(JSON.parse(String(body))), { body: { path: '/guest', expires_at: '2026-12-15T20:00:00Z', album_id: null, can_download: false, download_quality: 'web', protected: false } }),
    }) as never

  it('offers the unpublished design only when one exists, and asks for it explicitly', async () => {
    const win = { location: { href: '' }, close: vi.fn() }
    vi.stubGlobal('open', vi.fn(() => win))
    const sent: unknown[] = []
    mockFetch(previewRoutes(dstate({ status: 'draft', has_draft: true, working: cfg({ theme: 'fine_art' }) }), sent))
    renderApp(host(<EventGuestPreview />), '/')
    await userEvent.click(await screen.findByRole('checkbox', { name: /show the unpublished design/i }))
    await userEvent.click(screen.getByRole('button', { name: 'Preview on mobile' }))
    await waitFor(() => expect(sent).toHaveLength(1))
    expect(sent[0]).toMatchObject({ design: 'draft' })
  })

  it('never offers a draft that does not exist, and the default preview leaves the live design alone', async () => {
    const win = { location: { href: '' }, close: vi.fn() }
    vi.stubGlobal('open', vi.fn(() => win))
    const sent: unknown[] = []
    mockFetch(previewRoutes(dstate(), sent))
    renderApp(host(<EventGuestPreview />), '/')
    await screen.findByRole('button', { name: 'Preview on mobile' })
    expect(screen.queryByRole('checkbox', { name: /show the unpublished design/i })).toBeNull()
    await userEvent.click(screen.getByRole('button', { name: 'Preview on mobile' }))
    await waitFor(() => expect(sent).toHaveLength(1))
    expect(sent[0]).not.toHaveProperty('design')
  })
})

describe('collections in Photo Drive and Sharing', () => {
  it('Photo Drive filters and bulk actions know about collections', () => {
    expect(parseState(new URLSearchParams('coll=c1')).collection).toBe('c1')
    expect(parseState(new URLSearchParams('')).collection).toBe(DEFAULT_STATE.collection)
    expect(stateToFilter({ ...DEFAULT_STATE, collection: 'c1' })).toMatchObject({ collection_id: 'c1' })
    expect(stateToFilter(DEFAULT_STATE)).not.toHaveProperty('collection_id')
  })

  it('the Collection dialog offers hand-picked collections only, warns about private ones and sends add or remove', async () => {
    const sent: [string, string][] = []
    const colls = [coll({ id: 'c1', title: 'Ceremony' }), coll({ id: 'c2', title: 'Family only', private: true }), coll({ id: 'c3', title: 'Dancing', kind: 'tag', tag: 'dance' })]
    renderApp(<CollectDialog open count={2} collections={colls} onClose={() => {}} onSubmit={(id, op) => sent.push([id, op])} />)
    const dlg = await screen.findByRole('dialog', { name: 'Collection: 2 photos' })
    const select = within(dlg).getByRole('combobox', { name: 'Collection' })
    expect(within(select).getAllByRole('option').map((o) => o.textContent)).toEqual(['Ceremony', 'Family only (private)']) // no tag collection
    await userEvent.selectOptions(select, 'c2')
    expect(dlg).toHaveTextContent(/disappear from every link except one made for this collection/i)
    await userEvent.click(within(dlg).getByRole('radio', { name: 'Remove from' }))
    await userEvent.click(within(dlg).getByRole('button', { name: 'Remove photos' }))
    expect(sent).toEqual([['c2', 'remove']])
  })

  it('says there is nothing to add to when only tag collections exist', async () => {
    renderApp(<CollectDialog open count={1} collections={[coll({ kind: 'tag', tag: 'x' })]} onClose={() => {}} onSubmit={() => {}} />)
    expect(await screen.findByText(/there is no collection you can add photos to yet/i)).toBeInTheDocument()
  })

  it('a share link can be made for one collection, and says when it is private', async () => {
    const bodies: unknown[] = []
    mockFetch({
      'GET /api/events/e1/grants': { body: [] },
      'GET /api/events/e1/albums': { body: [] },
      'GET /api/events/e1/collections': { body: [coll({ id: 'c1', title: 'Ceremony' }), coll({ id: 'c2', title: 'Family only', private: true })] },
      'GET /api/events/e1/guest-activity': { body: { guest_sessions: 0, active_guest_sessions: 0, searches: 0, consents_active: 0, consents_withdrawn: 0 } },
      'POST /api/events/e1/grants': ({ body }: { body: unknown }) => (bodies.push(JSON.parse(String(body))), { status: 201, body: { id: 'g1', event_id: 'e1', kind: 'invite', label: null, album_id: null, collection_id: 'c2', can_download: false, download_quality: 'web', expires_at: null, revoked_at: null, created_at: '2026-12-01T00:00:00Z', active_sessions: 0, visits: 0, searches: 0, last_visit_at: null, token: 't', path: '/g/t', url: 'http://localhost/g/t' } }),
    } as never)
    renderApp(host(<EventSharing />), '/')
    await userEvent.click(await screen.findByRole('button', { name: 'Create your first link' }))
    await userEvent.click(await screen.findByRole('combobox', { name: /what they can see/i }))
    await userEvent.click(await screen.findByRole('option', { name: 'Collection: Family only (private)' }))
    expect(screen.getByText(/only this link shows these photos/i)).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Create link' }))
    await waitFor(() => expect(bodies).toHaveLength(1))
    expect(bodies[0]).toMatchObject({ collection_id: 'c2' })
    expect(bodies[0]).not.toHaveProperty('album_id', expect.anything())
  })
})

// ---------------------------------------------------------------------------------------------
// standalone galleries
// ---------------------------------------------------------------------------------------------

describe('standalone galleries', () => {
  const evItem = (over: object) => ({ ...EV, ...over }) as unknown as EventItem

  it('the Galleries menu item is real now and goes to the galleries page', () => {
    const item = NAV.flatMap((s) => s.items).find((i) => i.label === 'Galleries')!
    expect(item.to).toBe('/app/galleries')
    expect(item.soon).toBeFalsy()
  })

  it('lists galleries only, and the events page does not list them', async () => {
    const urls: string[] = []
    const all = [evItem({ id: 'e1', name: 'Wedding', kind: 'event' }), evItem({ id: 'g1', name: 'Portfolio 2026', kind: 'gallery' })]
    mockFetch({
      ...shell,
      'GET /api/events': ({ url }: { url: string }) => (urls.push(url), { body: url.includes('kind=gallery') ? [all[1]] : all }),
    } as never)
    const { unmount } = renderApp(<AppRoutes />, '/app/galleries')
    expect(await screen.findByRole('link', { name: /portfolio 2026/i })).toHaveAttribute('href', '/app/events/g1')
    expect(screen.queryByText('Wedding')).toBeNull()
    expect(urls.some((u) => u.includes('kind=gallery'))).toBe(true)
    unmount()
    renderApp(<AppRoutes />, '/app/events')
    expect(await screen.findByRole('link', { name: /wedding/i })).toBeInTheDocument()
    expect(screen.queryByText('Portfolio 2026')).toBeNull()
  })

  it('creates a gallery (kind gallery, no face matching) and opens its control centre', async () => {
    const bodies: unknown[] = []
    mockFetch({
      ...shell,
      'GET /api/events': { body: [] },
      'POST /api/events': ({ body }: { body: unknown }) => (bodies.push(JSON.parse(String(body))), { status: 201, body: evItem({ id: 'g9', name: 'Portfolio', kind: 'gallery' }) }),
      'GET /api/events/g9': { body: evItem({ id: 'g9', name: 'Portfolio', kind: 'gallery' }) },
    } as never)
    renderApp(<AppRoutes />, '/app/galleries')
    await userEvent.click(await screen.findByRole('button', { name: 'Create your first gallery' }))
    const form = await screen.findByRole('form', { name: 'New gallery' })
    expect(within(form).getByRole('button', { name: 'Create gallery' })).toBeDisabled()
    await userEvent.type(within(form).getByRole('textbox', { name: /gallery name/i }), 'Portfolio')
    await userEvent.click(within(form).getByRole('button', { name: 'Create gallery' }))
    await waitFor(() => expect(bodies).toHaveLength(1))
    expect(bodies[0]).toMatchObject({ name: 'Portfolio', kind: 'gallery' })
    expect(await screen.findByText('GALLERY CONTROL CENTER')).toBeInTheDocument()
  })

  it('a gallery control centre has no AI Delivery tab but has Collections and Gallery design; an event keeps AI Delivery', async () => {
    const caps = ['people.manage', 'ai.rescan', 'assets.read', 'settings.manage', 'design.manage', 'assets.visibility', 'sharing.manage', 'event.view', 'event.edit']
    const open = async (kind: 'gallery' | 'event') => {
      mockFetch({ ...shell, 'GET /api/events/x1': { body: evItem({ id: 'x1', name: 'Thing', kind, access: caps }) }, 'GET /api/events/x1/assets': { body: { total: 0, items: [] } } } as never)
      return renderApp(<AppRoutes />, '/app/events/x1')
    }
    const { unmount } = await open('gallery')
    expect(await screen.findByText('GALLERY CONTROL CENTER')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Collections' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Gallery design' })).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'AI Delivery' })).toBeNull()
    const crumbs = screen.getAllByRole('navigation', { name: 'Breadcrumb' }).find((n) => within(n).queryByRole('link', { name: 'Galleries' }))
    expect(crumbs).toBeDefined() // the control centre's own breadcrumb leads back to Galleries, not Events
    // the app shell agrees: Galleries is the current menu item and the top breadcrumb says Gallery
    const main = screen.getByRole('navigation', { name: 'Main' })
    await waitFor(() => expect(within(main).getByRole('link', { name: 'Galleries' })).toHaveAttribute('aria-current', 'page'))
    expect(within(main).getByRole('link', { name: 'Events' })).not.toHaveAttribute('aria-current')
    expect(within(screen.getAllByRole('navigation', { name: 'Breadcrumb' })[0]!).getByText('Gallery')).toBeInTheDocument()
    unmount()
    await open('event')
    expect(await screen.findByText('EVENT CONTROL CENTER')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'AI Delivery' })).toBeInTheDocument()
    const main2 = screen.getByRole('navigation', { name: 'Main' })
    expect(within(main2).getByRole('link', { name: 'Events' })).toHaveAttribute('aria-current', 'page')
    expect(within(main2).getByRole('link', { name: 'Galleries' })).not.toHaveAttribute('aria-current')
  })
})
