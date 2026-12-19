import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { Outlet, Route, Routes } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { Asset, DriveTree, EventItem } from '../api/types'
import { resetUploadRegistry } from '../features/upload/uploadRegistry'
import { guestNav } from '../components/layout/GuestLayout'
import EventPhotos from '../pages/app/EventPhotos'
import { mockFetch, renderApp } from './utils'

const FULL = ['event.view', 'event.edit', 'assets.read', 'assets.upload', 'assets.write', 'assets.visibility', 'assets.trash', 'albums.write', 'links.create', 'links.download_toggle', 'exports']
const event = (access: string[] = FULL, state = 'active'): EventItem =>
  ({ id: 'e1', org_id: 'o1', name: 'Wedding', event_date: null, state, face_search_enabled: false, watermark_text: null, created_at: '2026-12-01T00:00:00Z', asset_count: 3, access }) as EventItem
const asset = (id: string, over: Partial<Asset> = {}): Asset =>
  ({
    id, event_id: 'e1', album_id: null, folder_id: null, original_filename: `${id}.jpg`, content_type: 'image/jpeg', byte_size: 2048, status: 'ready', failure_reason: null,
    width: 400, height: 300, captured_at: null, faces_detected: null, faces_indexed: null, hidden: false, faces_excluded: false, created_at: '2026-12-01T00:00:00Z',
    thumb_url: `/api/assets/${id}/thumb`, preview_url: `/api/assets/${id}/preview`, duplicate: false, favorite: false, tags: [], ...over,
  }) as Asset
const TREE: DriveTree = {
  albums: [{ id: 'al1', event_id: 'e1', title: 'Haldi', position: 1, asset_count: 3 }],
  folders: [{ id: 'f1', album_id: 'al1', parent_id: null, name: 'Stage', depth: 1, asset_count: 2 }],
}
const SUMMARY = { all: 3, ready: 3, processing: 0, failed: 0, quarantined: 0, hidden: 0, favorites: 0, recent: 3, unfiled: 1, trash: 0, formats: [], cameras: [], tags: [] }
const LINK = { id: 'g1', event_id: 'e1', kind: 'invite', label: 'Photo: a1.jpg', album_id: null, collection_id: null, asset_id: 'a1', can_download: false, download_quality: 'web', expires_at: null, revoked_at: null, created_at: '2026-12-19T00:00:00Z', active_sessions: 0, visits: 0, searches: 0, last_visit_at: null, token: 'tok', path: '/g/tok', url: 'https://eventlens.example.com/g/tok' }

function api(items: Asset[], extra: Record<string, unknown> = {}) {
  return mockFetch({
    'GET /api/events/e1/assets': { body: { total: items.length, items } },
    'GET /api/events/e1/drive/tree': { body: TREE },
    'GET /api/events/e1/drive/summary': { body: SUMMARY },
    'GET /api/events/e1/drive/tag-suggestions': { body: { suggestions: [], source: 'template' } },
    'GET /api/events/e1/processing': { body: { assets: { ready: items.length }, jobs: {}, faces_indexed: 0, face_search_enabled: false, worker: { alive: true, last_seen_at: '2026-12-03T10:00:00Z' }, active_uploads: 0 } },
    'GET /api/events/e1/uploads': { body: [] },
    'GET /api/account/usage': { body: { total_bytes: 0, organizations: [] } },
    'GET /api/auth/me': { body: { id: 'u1', email: 'a@example.com', display_name: 'Asha', memberships: [{ org_id: 'o1', org_name: 'Studio', role: 'owner' }] } },
    ...(extra as Record<string, never>),
  })
}
const inEvent = (ev = event()) => (
  <Routes>
    <Route element={<Outlet context={{ event: ev }} />}>
      <Route index element={<EventPhotos />} />
    </Route>
  </Routes>
)
const menuFor = async (n: number) => {
  const tile = (await screen.findByRole('button', { name: new RegExp(`^Select photo ${n}$`) })).closest('div')!
  fireEvent.contextMenu(tile)
  return screen.findByRole('menu')
}

beforeEach(() => resetUploadRegistry())
afterEach(() => vi.unstubAllGlobals())

describe('folder and album cover from any view', () => {
  it('offers both covers for a photo that is in a folder, even from All photos, and saves the folder one', async () => {
    const m = api([asset('a1', { album_id: 'al1', folder_id: 'f1' })], { 'PATCH /api/folders/f1': { body: { id: 'f1', album_id: 'al1', parent_id: null, name: 'Stage', depth: 1, asset_count: 2, cover_asset_id: 'a1' } } })
    renderApp(inEvent())
    const menu = await menuFor(1)
    expect(within(menu).getByRole('menuitem', { name: 'Set as album cover' })).toBeInTheDocument()
    await userEvent.click(within(menu).getByRole('menuitem', { name: 'Set as folder cover' }))
    await waitFor(() => expect(m.calls.some((c) => c.key === 'PATCH /api/folders/f1')).toBe(true))
    expect(JSON.parse(m.calls.find((c) => c.key === 'PATCH /api/folders/f1')!.body as string)).toEqual({ cover_asset_id: 'a1' })
  })

  it('offers no folder cover for a photo that is in no folder', async () => {
    api([asset('a1', { album_id: 'al1' })])
    renderApp(inEvent())
    const menu = await menuFor(1)
    expect(within(menu).queryByRole('menuitem', { name: 'Set as folder cover' })).not.toBeInTheDocument()
    expect(within(menu).getByRole('menuitem', { name: 'Set as album cover' })).toBeInTheDocument()
  })
})

describe('quick share link for one photo', () => {
  it('makes the link for that photo, shows it with the share buttons, and says what it opens', async () => {
    const m = api([asset('a1'), asset('a2')], { 'POST /api/events/e1/assets/a1/quick-share': { body: LINK } })
    renderApp(inEvent())
    await userEvent.click(within(await menuFor(1)).getByRole('menuitem', { name: 'Share this photo…' }))
    const dlg = await screen.findByRole('dialog', { name: 'Share this photo' })
    expect(within(dlg).getByText('a1.jpg')).toBeInTheDocument()
    expect(await within(dlg).findByLabelText('Photo link')).toHaveValue('https://eventlens.example.com/g/tok')
    expect(JSON.parse(m.calls.find((c) => c.key === 'POST /api/events/e1/assets/a1/quick-share')!.body as string)).toEqual({ can_download: false })
    expect(within(dlg).getByRole('link', { name: 'Send with WhatsApp' })).toHaveAttribute('href', expect.stringContaining('wa.me'))
    expect(within(dlg).getByRole('link', { name: 'Write an e-mail' })).toHaveAttribute('href', expect.stringContaining('mailto:'))
    expect(within(dlg).getByText(/PIN, closing date and view-only setting still apply/)).toBeInTheDocument()
  })

  it('asks for a download link only when the person turns the switch on', async () => {
    const m = api([asset('a1')], { 'POST /api/events/e1/assets/a1/quick-share': { body: LINK } })
    renderApp(inEvent())
    await userEvent.click(within(await menuFor(1)).getByRole('menuitem', { name: 'Share this photo…' }))
    const dlg = await screen.findByRole('dialog', { name: 'Share this photo' })
    await within(dlg).findByLabelText('Photo link')
    await userEvent.click(within(dlg).getByRole('switch', { name: 'Let guests download this photo' }))
    await waitFor(() => expect(m.calls.filter((c) => c.key.includes('quick-share')).map((c) => JSON.parse(c.body as string).can_download)).toEqual([false, true]))
  })

  it('shows the server’s refusal instead of a link (a private photo)', async () => {
    api([asset('a1')], { 'POST /api/events/e1/assets/a1/quick-share': { status: 409, body: { detail: 'This photo is in a private set. Share that set with its own link instead.' } } })
    renderApp(inEvent())
    await userEvent.click(within(await menuFor(1)).getByRole('menuitem', { name: 'Share this photo…' }))
    const dlg = await screen.findByRole('dialog', { name: 'Share this photo' })
    expect(await within(dlg).findByText(/private set/)).toBeInTheDocument()
    expect(within(dlg).queryByLabelText('Photo link')).not.toBeInTheDocument()
  })

  it('is not offered without the link permission, for hidden photos, or in an archived event', async () => {
    api([asset('a1'), asset('a2', { hidden: true })])
    const { unmount } = renderApp(inEvent(event(FULL.filter((p) => p !== 'links.create'))))
    expect(within(await menuFor(1)).queryByRole('menuitem', { name: 'Share this photo…' })).not.toBeInTheDocument()
    unmount()
    api([asset('a1'), asset('a2', { hidden: true })])
    const second = renderApp(inEvent())
    expect(within(await menuFor(2)).queryByRole('menuitem', { name: 'Share this photo…' })).not.toBeInTheDocument()
    second.unmount()
    api([asset('a1')])
    renderApp(inEvent(event(FULL, 'archived')))
    expect(within(await menuFor(1)).queryByRole('menuitem', { name: 'Share this photo…' })).not.toBeInTheDocument()
  })
})

describe('the guest side of a one-photo link', () => {
  it('lists only the photo, downloads when allowed, access and help (no albums or home)', () => {
    const base = { event: { id: 'e1', name: 'Wedding' }, studio: { name: 'S' }, can_download: false, download_quality: 'web', highlights_count: 0, collections_count: 0, face_search: { available: true, consent_given: false, searches_remaining: 3, photos_pending: 0 }, access: { kind: 'link', album_scoped: false, photo_scoped: true, preview: false } }
    const labels = (over: object) => guestNav({ ...base, ...over } as never).map((i) => i.label)
    expect(labels({})).toEqual(['Photo', 'Private access', 'Help & privacy'])
    expect(labels({ can_download: true })).toEqual(['Photo', 'Downloads', 'Private access', 'Help & privacy'])
  })
})
