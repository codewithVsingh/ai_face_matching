import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { Outlet, Route, Routes } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { Asset, DriveTree, EventItem } from '../api/types'
import { activeFilterCount, breadcrumbs, childFolders, describeScope, filterKey, parseState, serializeState, stateToFilter } from '../features/drive/driveModel'
import { laneOf } from '../features/upload/UploadItemRow'
import { UploadManager } from '../features/upload/uploadManager'
import { resetUploadRegistry } from '../features/upload/uploadRegistry'
import EventAlbums from '../pages/app/EventAlbums'
import EventPhotos from '../pages/app/EventPhotos'
import EventProcessing from '../pages/app/EventProcessing'
import EventTrash from '../pages/app/EventTrash'
import { mockFetch, renderApp } from './utils'

const FULL = ['event.view', 'event.edit', 'assets.read', 'assets.upload', 'assets.write', 'assets.visibility', 'assets.trash', 'albums.write', 'design.manage', 'sharing.manage', 'people.manage', 'ai.rescan', 'exports', 'settings.manage', 'team.manage', 'activity.view']
const COLLAB = ['event.view', 'assets.read', 'assets.write', 'albums.write']
const event = (access: string[] = FULL): EventItem =>
  ({ id: 'e1', org_id: 'o1', name: 'Wedding', event_date: null, state: 'active', face_search_enabled: false, watermark_text: null, created_at: '2026-12-01T00:00:00Z', asset_count: 4, access }) as EventItem
const asset = (id: string, over: Partial<Asset> = {}): Asset =>
  ({
    id, event_id: 'e1', album_id: null, folder_id: null, original_filename: `${id}.jpg`, content_type: 'image/jpeg', byte_size: 2048, status: 'ready', failure_reason: null,
    width: 400, height: 300, captured_at: null, faces_detected: null, faces_indexed: null, hidden: false, faces_excluded: false, created_at: '2026-12-01T00:00:00Z',
    thumb_url: `/api/assets/${id}/thumb`, preview_url: `/api/assets/${id}/preview`, duplicate: false, favorite: false, tags: [], ...over,
  }) as Asset
const TREE: DriveTree = {
  albums: [
    { id: 'al1', event_id: 'e1', title: 'Haldi', position: 1, asset_count: 3, cover_url: '/api/assets/a1/thumb', cover_asset_id: 'a1' },
    { id: 'al2', event_id: 'e1', title: 'Mehendi', position: 2, asset_count: 1 },
  ],
  folders: [
    { id: 'f1', album_id: 'al1', parent_id: null, name: 'Stage', depth: 1, asset_count: 2 },
    { id: 'f2', album_id: 'al1', parent_id: 'f1', name: 'Left', depth: 2, asset_count: 1 },
  ],
}
const SUMMARY = { all: 4, ready: 3, processing: 1, failed: 0, quarantined: 0, hidden: 0, favorites: 1, recent: 4, unfiled: 1, trash: 2, formats: [{ name: 'jpeg', count: 4 }], cameras: [{ make: 'Canon', model: 'R5', count: 2 }], tags: [{ name: 'rings', count: 1 }] }

type Seen = { url: string; key: string }[]
function driveApi(items: Asset[], extra: Record<string, unknown> = {}, seen: Seen = []) {
  return mockFetch({
    'GET /api/events/e1/assets': ({ url }: { url: string }) => {
      seen.push({ url, key: 'assets' })
      return { body: { total: items.length, items } }
    },
    'GET /api/events/e1/drive/tree': { body: TREE },
    'GET /api/events/e1/drive/summary': { body: SUMMARY },
    'GET /api/events/e1/drive/tag-suggestions': { body: { suggestions: ['ceremony'], source: 'template' } },
    'GET /api/events/e1/processing': { body: { assets: { ready: items.length }, jobs: {}, faces_indexed: 0, face_search_enabled: false, worker: { alive: true, last_seen_at: '2026-12-03T10:00:00Z' }, active_uploads: 0 } },
    'GET /api/events/e1/uploads': { body: [] },
    'GET /api/account/usage': { body: { total_bytes: 0, organizations: [] } },
    'GET /api/auth/me': { body: { id: 'u1', email: 'a@example.com', display_name: 'Asha', memberships: [{ org_id: 'o1', org_name: 'Studio', role: 'owner' }] } },
    ...(extra as Record<string, never>),
  })
}
const inEvent = (el: React.ReactElement, ev = event()) => (
  <Routes>
    <Route element={<Outlet context={{ event: ev }} />}>
      <Route index element={el} />
    </Route>
  </Routes>
)
/** A list that says "240 in all" on page one and, like the real server, has nothing more to give the mock afterwards. */
const paged = (total: number, items: Asset[]) => ({ url }: { url: string }) => ({
  body: { total: url.includes('offset=0') ? total : items.length, items: url.includes('offset=0') ? items : [] },
})
const bulkOk = (action: string, n = 1) => ({ body: { action, matched: n, succeeded: n, failed: [], failed_total: 0 } })
const lastBulk = (m: { calls: { key: string; body: unknown }[] }) => JSON.parse([...m.calls].reverse().find((c) => c.key === 'POST /api/events/e1/assets/bulk')!.body as string)

beforeEach(() => resetUploadRegistry())
afterEach(() => vi.unstubAllGlobals())

describe('drive model (pure)', () => {
  it('keeps the whole view in the address and reads it back', () => {
    const s = parseState(new URLSearchParams('lib=favorites&q=cake&sort=name&dir=desc&layout=list&size=l&camera=Canon%7CR5'))
    expect(s).toMatchObject({ library: 'favorites', q: 'cake', sort: 'name', dir: 'desc', layout: 'list', size: 'l', camera: 'Canon|R5' })
    expect(parseState(serializeState(s))).toEqual(s)
    expect(serializeState(parseState(new URLSearchParams())).toString()).toBe('') // defaults are not written
    expect(parseState(new URLSearchParams('lib=nonsense&layout=fancy&sort=colour')).library).toBe('all') // junk is ignored
  })

  it('turns a view into the server filter, and that same filter is what "select everything" sends', () => {
    expect(stateToFilter(parseState(new URLSearchParams('lib=failed')))).toEqual({ status: 'failed,quarantined' })
    expect(stateToFilter(parseState(new URLSearchParams('lib=recent')))).toEqual({ recent_days: 7 })
    expect(stateToFilter(parseState(new URLSearchParams('folder=f1&q=%20cake%20&camera=Canon%7CR5&fav=1')))).toEqual({
      folder_id: 'f1', include_subfolders: true, q: 'cake', camera_make: 'Canon', camera_model: 'R5', favorite: true,
    })
    expect(filterKey({ q: 'a' })).not.toBe(filterKey({ q: 'b' }))
    expect(activeFilterCount(parseState(new URLSearchParams('q=a&tag=b&fav=1')))).toBe(3)
  })

  it('says exactly what an action will touch', () => {
    expect(describeScope({ ids: new Set(['a', 'b']), allMatching: false }, 10, 10)).toBe('2 photos you picked')
    expect(describeScope({ ids: new Set(['a', 'b', 'c']), allMatching: false }, 10, 1)).toBe('3 photos you picked (2 from other views)')
    expect(describeScope({ ids: new Set(), allMatching: true }, 240, 100)).toBe('all 240 photos matching this view, including ones not on screen')
  })

  it('builds breadcrumbs and the folders to show for a location', () => {
    expect(breadcrumbs(parseState(new URLSearchParams('folder=f2')), TREE).map((c) => c.label)).toEqual(['All photos', 'Haldi', 'Stage', 'Left'])
    expect(breadcrumbs(parseState(new URLSearchParams('lib=favorites')), TREE).map((c) => c.label)).toEqual(['Favorites'])
    expect(childFolders(parseState(new URLSearchParams('album=al1')), TREE).map((f) => f.name)).toEqual(['Stage'])
    expect(childFolders(parseState(new URLSearchParams('folder=f1')), TREE).map((f) => f.name)).toEqual(['Left'])
    expect(childFolders(parseState(new URLSearchParams()), TREE)).toEqual([])
  })
})

describe('Photo Drive', () => {
  it('shows the library with real counts and the albums with their folders', async () => {
    driveApi([asset('a1'), asset('a2')])
    renderApp(inEvent(<EventPhotos />))
    const nav = await screen.findByRole('navigation', { name: 'Photo Drive library' })
    await waitFor(() => expect(within(nav).getByRole('button', { name: /All photos/ })).toHaveTextContent('4'))
    expect(within(nav).getByRole('button', { name: /Favorites/ })).toHaveTextContent('1')
    expect(within(nav).getByRole('button', { name: /Processing/ })).toHaveTextContent('1')
    expect(within(nav).getByRole('link', { name: /Trash/ })).toHaveTextContent('2')
    expect(await within(nav).findByRole('button', { name: /^Haldi ?3$/ })).toBeInTheDocument()
    await userEvent.click(within(nav).getByRole('button', { name: 'Expand Haldi' }))
    expect(within(nav).getByRole('button', { name: /^Stage ?2$/ })).toBeInTheDocument() // folders come with counts
  })

  it('asks the server to filter, sort and search (nothing is filtered in the browser)', async () => {
    const seen: Seen = []
    driveApi([asset('a1')], {}, seen)
    renderApp(inEvent(<EventPhotos />))
    await screen.findByRole('button', { name: /^Select photo 1$/ })
    await userEvent.click(screen.getByRole('button', { name: /Favorites/ }))
    await waitFor(() => expect(seen.some((s) => s.url.includes('favorite=true'))).toBe(true))
    await userEvent.type(screen.getByRole('searchbox'), 'cake')
    await waitFor(() => expect(seen.some((s) => s.url.includes('q=cake'))).toBe(true))
    await userEvent.selectOptions(screen.getByLabelText('Sort photos by'), 'name')
    await waitFor(() => expect(seen.some((s) => s.url.includes('sort=name'))).toBe(true))
    expect(seen.at(-1)!.url).toMatch(/limit=100/) // paged, never "everything"
  })

  it('opens a folder from the tree with its breadcrumb and subfolder tiles', async () => {
    const seen: Seen = []
    driveApi([asset('a1')], {}, seen)
    renderApp(inEvent(<EventPhotos />), '/?album=al1')
    const crumbs = await screen.findByRole('navigation', { name: 'Folder path' })
    expect(await within(crumbs).findByText('Haldi')).toHaveAttribute('aria-current', 'page')
    const tiles = await screen.findByRole('list', { name: 'Folders' })
    await userEvent.click(within(tiles).getByRole('button', { name: /Stage/ }))
    await waitFor(() => expect(seen.some((s) => s.url.includes('folder_id=f1') && s.url.includes('include_subfolders=true'))).toBe(true))
    expect(within(screen.getByRole('navigation', { name: 'Folder path' })).getByText('Stage')).toHaveAttribute('aria-current', 'page')
  })

  it('moves the picked photos in one request and reports the outcome per photo', async () => {
    const m = driveApi([asset('a1'), asset('a2')], {
      'POST /api/events/e1/assets/bulk': { body: { action: 'move', matched: 2, succeeded: 1, failed: [{ id: 'a2', reason: 'This photo is in the trash. Restore it first.' }], failed_total: 1 } },
      'GET /api/events/e1/albums': { body: TREE.albums },
    })
    renderApp(inEvent(<EventPhotos />))
    await userEvent.click(await screen.findByRole('button', { name: /^Select photo 1$/ }))
    await userEvent.click(screen.getByRole('button', { name: /^Select photo 2$/ }))
    expect(screen.getByRole('region', { name: 'Selected photos' })).toHaveTextContent('2 selected')
    await userEvent.click(screen.getByRole('button', { name: 'Move…' }))
    const dlg = await screen.findByRole('dialog')
    await userEvent.click(await within(dlg).findByRole('combobox', { name: 'Album' }))
    await userEvent.click(await screen.findByRole('option', { name: 'Mehendi' }))
    await userEvent.click(within(dlg).getByRole('button', { name: 'Move' }))
    await waitFor(() => expect(m.calls.some((c) => c.key === 'POST /api/events/e1/assets/bulk')).toBe(true))
    expect(lastBulk(m)).toMatchObject({ action: 'move', ids: ['a1', 'a2'], destination: { album_id: 'al2', folder_id: null } })
    const out = await screen.findByRole('dialog', { name: 'Some photos were not changed' })
    expect(within(out).getByText('a2.jpg')).toBeInTheDocument()
    expect(within(out).getByText(/in the trash/)).toBeInTheDocument()
  })

  it('offers "select all N in this view" and then acts on the filters, not on a list of ids', async () => {
    const items = [asset('a1'), asset('a2')]
    const m = driveApi(items, {
      'GET /api/events/e1/assets': paged(240, items),
      'POST /api/events/e1/assets/bulk': bulkOk('favorite', 240),
    })
    renderApp(inEvent(<EventPhotos />), '/?lib=favorites&q=cake')
    await userEvent.click(await screen.findByRole('button', { name: /^Select photo 1$/ }))
    await userEvent.click(screen.getByRole('button', { name: /^Select photo 2$/ }))
    expect(screen.getByText(/All 2 loaded photos are selected/)).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Select all 240 photos in this view' }))
    const bar = screen.getByRole('region', { name: 'Selected photos' })
    expect(bar).toHaveTextContent('240 selected')
    expect(bar).toHaveTextContent('all 240 photos matching this view, including ones not on screen')
    await userEvent.click(within(bar).getByRole('button', { name: 'Favorite' }))
    await waitFor(() => expect(m.calls.some((c) => c.key === 'POST /api/events/e1/assets/bulk')).toBe(true))
    const sent = lastBulk(m)
    expect(sent.ids).toBeUndefined()
    expect(sent.scope).toMatchObject({ favorite: true, q: 'cake' })
  })

  it('names the scope in the trash confirmation and never offers permanent deletion there', async () => {
    const items = [asset('a1')]
    const m = driveApi(items, { 'GET /api/events/e1/assets': paged(300, items), 'POST /api/events/e1/assets/bulk': bulkOk('trash', 300) })
    renderApp(inEvent(<EventPhotos />))
    await userEvent.click(await screen.findByRole('button', { name: /^Select photo 1$/ }))
    await userEvent.click(screen.getByRole('button', { name: 'Select all 300 photos in this view' }))
    await userEvent.click(screen.getByRole('button', { name: 'Move to trash…' }))
    const dlg = await screen.findByRole('dialog')
    expect(within(dlg).getByRole('heading', { name: 'Move 300 photos to the trash?' })).toBeInTheDocument()
    expect(within(dlg).getByText(/all 300 photos matching this view/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /delete permanently/i })).not.toBeInTheDocument()
    await userEvent.click(within(dlg).getByRole('button', { name: 'Move to trash' }))
    await waitFor(() => expect(lastBulk(m)).toMatchObject({ action: 'trash' }))
  })

  it('gives an assigned collaborator organising tools but no trash, and an organizer nothing to edit', async () => {
    driveApi([asset('a1')])
    const { unmount } = renderApp(inEvent(<EventPhotos />, event(COLLAB)))
    await userEvent.click(await screen.findByRole('button', { name: /^Select photo 1$/ }))
    expect(screen.getByRole('button', { name: 'Move…' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Move to trash…' })).not.toBeInTheDocument()
    expect(screen.queryByRole('link', { name: /Trash/ })).not.toBeInTheDocument()
    unmount()
    driveApi([asset('a1')])
    renderApp(inEvent(<EventPhotos />, event(['event.view', 'assets.read'])))
    await screen.findByRole('button', { name: /^Select photo 1$/ })
    expect(screen.queryByRole('button', { name: 'Upload photos' })).not.toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: /^Select photo 1$/ }))
    expect(screen.queryByRole('button', { name: 'Move…' })).not.toBeInTheDocument()
  })

  it('opens the viewer, moves with the keyboard, shows only real details and no location', async () => {
    driveApi([asset('a1', { camera_make: 'Canon', camera_model: 'R5', captured_at: '2026-12-02T09:30:00Z', album_title: 'Haldi', image_format: 'jpeg' }), asset('a2')])
    renderApp(inEvent(<EventPhotos />))
    await userEvent.click(await screen.findByRole('button', { name: /^Photo 1: a1\.jpg/ }))
    const viewer = await screen.findByRole('dialog', { name: 'Photo viewer', hidden: true })
    expect(within(viewer).getByText(/1 \/ 2/)).toBeInTheDocument()
    await userEvent.click(within(viewer).getByRole('button', { name: 'Photo information' }))
    const info = within(viewer).getByRole('complementary', { name: 'Photo information' })
    expect(within(info).getByText('Canon R5')).toBeInTheDocument()
    expect(within(info).getByText('Haldi')).toBeInTheDocument()
    expect(info.textContent).not.toMatch(/gps|latitude|longitude|location/i)
    await userEvent.keyboard('{ArrowRight}')
    expect(within(viewer).getByText(/2 \/ 2/)).toBeInTheDocument()
    await userEvent.click(within(viewer).getByRole('button', { name: 'Zoom in' }))
    expect(within(viewer).getByRole('button', { name: 'Fit to screen' })).toHaveTextContent('%')
  })

  it('favorites from the viewer through the bulk API and marks the photo', async () => {
    const m = driveApi([asset('a1', { favorite: true })], { 'POST /api/events/e1/assets/bulk': bulkOk('unfavorite') })
    renderApp(inEvent(<EventPhotos />))
    await userEvent.click(await screen.findByRole('button', { name: /^Photo 1: a1\.jpg, favorite/ }))
    const viewer = await screen.findByRole('dialog', { name: 'Photo viewer', hidden: true })
    await userEvent.click(within(viewer).getByRole('button', { name: /Favorite/ }))
    await waitFor(() => expect(lastBulk(m)).toMatchObject({ action: 'unfavorite', ids: ['a1'] }))
  })

  it('toggles favorite directly via the clickable heart icon in grid, masonry, and list views', async () => {
    let fav = false
    const m = driveApi([asset('a1', { favorite: false })], {
      'GET /api/events/e1/assets': () => ({ body: { items: [asset('a1', { favorite: fav })], total: 1 } }),
      'POST /api/events/e1/assets/bulk': ({ body }: { body?: unknown }) => {
        const parsed = JSON.parse(String(body)) as { action: string }
        fav = parsed.action === 'favorite'
        return bulkOk(parsed.action)
      },
    })
    renderApp(inEvent(<EventPhotos />))
    const gridHeart = await screen.findByRole('button', { name: 'Add photo 1 to favorites' })
    await userEvent.click(gridHeart)
    await waitFor(() => expect(lastBulk(m)).toMatchObject({ action: 'favorite', ids: ['a1'] }))

    await userEvent.click(screen.getByRole('button', { name: 'Masonry view' }))
    const masonryHeart = await screen.findByRole('button', { name: 'Remove photo 1 from favorites' })
    await userEvent.click(masonryHeart)
    await waitFor(() => expect(lastBulk(m)).toMatchObject({ action: 'unfavorite', ids: ['a1'] }))

    await userEvent.click(screen.getByRole('button', { name: 'List view' }))
    const listHeart = await screen.findByRole('button', { name: 'Add photo 1 to favorites' })
    await userEvent.click(listHeart)
    await waitFor(() => expect(lastBulk(m)).toMatchObject({ action: 'favorite', ids: ['a1'] }))
  })

  it('refuses a duplicate album name with the server message inside the dialog', async () => {
    driveApi([asset('a1')], { 'POST /api/events/e1/albums': { status: 409, body: { detail: 'An album called “Haldi” already exists' } } })
    renderApp(inEvent(<EventPhotos />))
    await userEvent.click(await screen.findByRole('button', { name: 'New album' }))
    const dlg = await screen.findByRole('dialog')
    await userEvent.type(within(dlg).getByRole('textbox'), 'Haldi')
    await userEvent.click(within(dlg).getByRole('button', { name: 'Create' }))
    expect(await within(dlg).findByText(/already exists/)).toBeInTheDocument()
  })

  it('explains an empty library honestly, and an empty filter result differently', async () => {
    driveApi([])
    const { unmount } = renderApp(inEvent(<EventPhotos />))
    expect(await screen.findByText('No photos yet')).toBeInTheDocument()
    unmount()
    driveApi([])
    renderApp(inEvent(<EventPhotos />), '/?q=zzz')
    expect(await screen.findByText('No photos match')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Clear filters' })).toBeInTheDocument()
  })
})

describe('upload center and lanes', () => {
  it('never calls a photo Ready before the server has prepared it', () => {
    const base = { id: 1, file: new File(['x'], 'a.jpg'), name: 'a.jpg', size: 1, progress: 1, attempts: 1 }
    expect(laneOf({ ...base, status: 'queued' })).toBe('Waiting')
    expect(laneOf({ ...base, status: 'uploading' })).toBe('Uploading')
    expect(laneOf({ ...base, status: 'verifying' })).toBe('Verifying')
    expect(laneOf({ ...base, status: 'done', processing: 'pending' })).toBe('Processing')
    expect(laneOf({ ...base, status: 'done' })).toBe('Processing') // uploaded, preparation not confirmed yet
    expect(laneOf({ ...base, status: 'done', processing: 'ready' })).toBe('Ready')
    expect(laneOf({ ...base, status: 'done', processing: 'failed' })).toBe('Failed')
    expect(laneOf({ ...base, status: 'done', processing: 'quarantined' })).toBe('Quarantined')
    expect(laneOf({ ...base, status: 'error' })).toBe('Failed')
    expect(laneOf({ ...base, status: 'canceled' })).toBe('Cancelled')
  })

  it('keeps a picked folder\'s sub-folders and remembers where each file was going', async () => {
    const sent: { path?: string; target: unknown }[] = []
    const mgr = new UploadManager({
      send: async (_f, target, _p, ctx) => {
        sent.push({ path: ctx?.relativePath, target })
        return { status: 201, body: { id: 'x' } }
      },
    })
    const mk = (path: string) => {
      const f = new File(['x'], path.split('/').pop()!, { type: 'image/jpeg' })
      Object.defineProperty(f, 'webkitRelativePath', { value: path })
      return f
    }
    mgr.add([mk('Wedding/Stage/Left/a.jpg'), mk('Wedding/b.jpg')], { albumId: 'al1' }, { label: 'Wedding', stripRoot: true })
    await mgr.idle()
    expect(sent.map((s) => s.path).sort()).toEqual(['Stage/Left/a.jpg', 'b.jpg']) // the top folder became the album
    expect(mgr.getSnapshot().every((i) => i.destination === 'Wedding')).toBe(true)
    // without stripRoot the whole path is kept
    const mgr2 = new UploadManager({ send: async (_f, _t, _p, ctx) => (sent.push({ path: ctx?.relativePath, target: {} }), { status: 201, body: { id: 'y' } }) })
    mgr2.add([mk('Day 1/c.jpg')], { albumId: 'al1' })
    await mgr2.idle()
    expect(sent.at(-1)!.path).toBe('Day 1/c.jpg')
  })
})

describe('processing center', () => {
  const proc = (extra: Record<string, unknown>) => ({
    'GET /api/events/e1/processing': { body: { assets: { ready: 5, uploaded: 2, failed: 1 }, jobs: { queued: 2 }, faces_indexed: 0, face_search_enabled: false, active_uploads: 1, oldest_queued_seconds: 400, ...extra } },
    'GET /api/events/e1/assets': { body: { total: 1, items: [asset('bad', { status: 'failed', failure_code: 'decode_failed' })] } },
    'POST /api/assets/bad/retry': { status: 202, body: asset('bad', { status: 'uploaded' }) },
  })

  it('says plainly when the processing service is not running, and what that means for uploads', async () => {
    mockFetch(proc({ worker: { alive: false, last_seen_at: '2026-12-03T10:00:00Z' } }))
    renderApp(inEvent(<EventProcessing />))
    expect(await screen.findByText('The photo processing service is not running.')).toBeInTheDocument()
    expect(screen.getByText(/Uploads are safe and wait in a queue/)).toBeInTheDocument()
    expect(screen.getByText(/longest wait so far is 7 minutes/)).toBeInTheDocument()
    expect(screen.getByText('Total photos').nextElementSibling).toHaveTextContent('8')
  })

  it('shows a running service, explains failures in plain words and retries one photo', async () => {
    const m = mockFetch(proc({ worker: { alive: true, last_seen_at: '2026-12-03T10:00:00Z' } }))
    renderApp(inEvent(<EventProcessing />))
    expect(await screen.findByText(/Processing service: running/)).toBeInTheDocument()
    expect(screen.queryByText('The photo processing service is not running.')).not.toBeInTheDocument()
    expect(await screen.findByText('The file could not be read as a photo.')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }))
    await waitFor(() => expect(m.calls.some((c) => c.key === 'POST /api/assets/bad/retry')).toBe(true))
  })

  it('does not claim the service is down when the server does not report it (older server)', async () => {
    mockFetch(proc({}))
    renderApp(inEvent(<EventProcessing />))
    await screen.findByText('Photo processing')
    expect(screen.queryByText('The photo processing service is not running.')).not.toBeInTheDocument()
  })
})

describe('trash', () => {
  const trashItems = [asset('t1', { deleted_at: '2026-12-02T10:00:00Z', album_title: 'Haldi', folder_name: 'Stage' }), asset('t2', { deleted_at: '2026-12-03T10:00:00Z' })]
  const api = (role: 'owner' | 'admin') => ({
    'GET /api/events/e1/assets': { body: { total: 2, items: trashItems } },
    'GET /api/auth/me': { body: { id: 'u1', email: 'a@example.com', display_name: 'A', memberships: [{ org_id: 'o1', org_name: 'S', role }] } },
    'POST /api/events/e1/assets/bulk': bulkOk('restore', 2),
  })

  it('shows original name, deletion date and where each photo came from', async () => {
    mockFetch(api('owner'))
    renderApp(inEvent(<EventTrash />))
    const tile = await screen.findByRole('button', { name: /Trashed photo 1: t1\.jpg/ })
    expect(within(tile).getByText(/Deleted/)).toBeInTheDocument()
    expect(within(tile).getByText(/from Haldi \/ Stage/)).toBeInTheDocument()
  })

  it('searches on the server and restores everything that matches in one request', async () => {
    const m = mockFetch({ ...api('owner'), 'GET /api/events/e1/assets': ({ url }: { url: string }) => (url.includes('q=t') ? paged(9, trashItems)({ url }) : paged(2, trashItems)({ url })) })
    renderApp(inEvent(<EventTrash />))
    await userEvent.type(await screen.findByRole('searchbox'), 't')
    await userEvent.click(await screen.findByRole('button', { name: 'Select all loaded' }))
    await userEvent.click(await screen.findByRole('button', { name: 'Select all 9 photos in the trash that match' }))
    await userEvent.click(screen.getByRole('button', { name: 'Restore 9' }))
    await waitFor(() => expect(lastBulk(m)).toMatchObject({ action: 'restore', scope: { trash: true, q: 't' } }))
    expect(lastBulk(m).ids).toBeUndefined()
  })

  it('permanent deletion: typed word, and the exact count is sent for confirmation', async () => {
    const m = mockFetch({ ...api('owner'), 'POST /api/events/e1/assets/bulk': bulkOk('purge', 2) })
    renderApp(inEvent(<EventTrash />))
    await userEvent.click(await screen.findByRole('button', { name: 'Select all loaded' }))
    await userEvent.click(screen.getByRole('button', { name: 'Delete permanently…' }))
    const dlg = await screen.findByRole('dialog')
    await userEvent.type(within(dlg).getByLabelText(/Type DELETE to confirm/), 'DELETE')
    await userEvent.click(within(dlg).getByRole('button', { name: 'Delete permanently' }))
    await waitFor(() => expect(lastBulk(m)).toMatchObject({ action: 'purge', ids: ['t1', 't2'], confirm_count: 2 }))
  })

  it('does not even show permanent deletion to an admin', async () => {
    mockFetch(api('admin'))
    renderApp(inEvent(<EventTrash />))
    await userEvent.click(await screen.findByRole('button', { name: 'Select all loaded' }))
    expect(screen.queryByRole('button', { name: 'Delete permanently…' })).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Restore 2' })).toBeEnabled()
  })
})

describe('EventAlbums cover selection and framing', () => {
  it('lets an owner or photographer pick a photo from the album, adjust framing, and save', async () => {
    const p1 = asset('a1', { album_id: 'al1', original_filename: 'stage.jpg' })
    const albums = [{ id: 'al1', event_id: 'e1', title: 'Haldi', position: 1, asset_count: 1, cover_asset_id: 'a1', cover_url: '/api/assets/a1/thumb', cover_is_custom: false, cover_x: 50, cover_y: 50 }]
    const m = mockFetch({
      'GET /api/events/e1/albums': { body: albums },
      'GET /api/albums/al1/folders': { body: [] },
      'GET /api/events/e1/assets': { body: { total: 1, items: [p1] } },
      'PATCH /api/albums/al1': { body: { ...albums[0], cover_is_custom: true, cover_x: 45, cover_y: 50 } },
    })
    renderApp(inEvent(<EventAlbums />))
    await userEvent.click(await screen.findByRole('button', { name: 'Cover photo' }))
    const dlg = await screen.findByRole('dialog', { name: /Cover photo — Haldi/i })
    await userEvent.click(within(dlg).getByRole('button', { name: /Choose photo from album/i }))
    const picker = await screen.findByRole('dialog', { name: /Choose cover from “Haldi”/i })
    await userEvent.click(await within(picker).findByRole('button', { name: /Select stage\.jpg as cover/i }))
    const frame = within(dlg).getByRole('group', { name: /Cover framing for Album card frame/i })
    frame.focus()
    await userEvent.keyboard('{ArrowLeft}')
    await userEvent.click(within(dlg).getByRole('button', { name: 'Save cover' }))
    await waitFor(() => expect(m.calls.some((c) => c.key === 'PATCH /api/albums/al1')).toBe(true))
    const patch = JSON.parse(String(m.calls.find((c) => c.key === 'PATCH /api/albums/al1')!.body))
    expect(patch).toEqual({ cover_asset_id: 'a1', cover_x: 45, cover_y: 50 })
  })
})
