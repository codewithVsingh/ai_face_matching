import type { AssetFilter, AssetSort } from '../../api/photographer'
import type { Asset, DriveTree, Folder } from '../../api/types'

/** Where in the drive a person is. All of it lives in the address bar, so a view can be bookmarked and survives a reload. */
export type Library = 'all' | 'recent' | 'favorites' | 'processing' | 'failed' | 'hidden' | 'unfiled' | 'highlights'
export type Layout = 'grid' | 'list' | 'masonry'
export type Density = 's' | 'm' | 'l'

export type DriveState = {
  library: Library
  album: string
  folder: string
  q: string
  status: string
  tag: string
  collection: string // a collection id
  format: string
  camera: string // "Make|Model"
  from: string // uploaded from (date)
  to: string
  favorite: boolean
  sort: NonNullable<AssetSort['sort']>
  dir: 'asc' | 'desc'
  layout: Layout
  size: Density
}

export const DEFAULT_STATE: DriveState = {
  library: 'all',
  album: '',
  folder: '',
  q: '',
  status: '',
  tag: '',
  collection: '',
  format: '',
  camera: '',
  from: '',
  to: '',
  favorite: false,
  sort: 'default',
  dir: 'asc',
  layout: 'grid',
  size: 'm',
}

const LIBRARIES: Library[] = ['all', 'recent', 'favorites', 'processing', 'failed', 'hidden', 'unfiled', 'highlights']
const SORTS = ['default', 'name', 'captured', 'size', 'uploaded']

export function parseState(sp: URLSearchParams): DriveState {
  const pick = <T extends string>(v: string | null, allowed: readonly T[], fallback: T): T => (allowed.includes(v as T) ? (v as T) : fallback)
  return {
    library: pick(sp.get('lib'), LIBRARIES, 'all'),
    album: sp.get('album') ?? '',
    folder: sp.get('folder') ?? '',
    q: sp.get('q') ?? '',
    status: sp.get('status') ?? '',
    tag: sp.get('tag') ?? '',
    collection: sp.get('coll') ?? '',
    format: sp.get('format') ?? '',
    camera: sp.get('camera') ?? '',
    from: sp.get('from') ?? '',
    to: sp.get('to') ?? '',
    favorite: sp.get('fav') === '1',
    sort: pick(sp.get('sort'), SORTS as DriveState['sort'][], 'default'),
    dir: sp.get('dir') === 'desc' ? 'desc' : 'asc',
    layout: pick(sp.get('layout'), ['grid', 'list', 'masonry'] as const, 'grid'),
    size: pick(sp.get('size'), ['s', 'm', 'l'] as const, 'm'),
  }
}

/** Only what differs from the defaults goes in the address. */
export function serializeState(s: DriveState): URLSearchParams {
  const sp = new URLSearchParams()
  const set = (k: string, v: string, dflt = '') => v !== dflt && sp.set(k, v)
  set('lib', s.library, 'all')
  set('album', s.album)
  set('folder', s.folder)
  set('q', s.q)
  set('status', s.status)
  set('tag', s.tag)
  set('coll', s.collection)
  set('format', s.format)
  set('camera', s.camera)
  set('from', s.from)
  set('to', s.to)
  if (s.favorite) sp.set('fav', '1')
  set('sort', s.sort, 'default')
  if (s.sort !== 'default') set('dir', s.dir, 'asc')
  set('layout', s.layout, 'grid')
  set('size', s.size, 'm')
  return sp
}

/** The server filter for a view. The same object is the `scope` of "select everything matching". */
export function stateToFilter(s: DriveState): AssetFilter {
  const f: AssetFilter = {}
  if (s.library === 'recent') f.recent_days = 7
  if (s.library === 'favorites' || s.favorite) f.favorite = true
  if (s.library === 'processing') f.status = 'processing'
  if (s.library === 'failed') f.status = 'failed,quarantined'
  if (s.library === 'hidden') f.hidden = true
  if (s.library === 'unfiled') f.unfiled = true
  if (s.library === 'highlights') f.highlight = true
  if (s.album) f.album_id = s.album
  if (s.folder) {
    f.folder_id = s.folder
    f.include_subfolders = true
  }
  if (s.q.trim()) f.q = s.q.trim()
  if (s.status && !f.status) f.status = s.status
  if (s.tag) f.tag = s.tag
  if (s.collection) f.collection_id = s.collection
  if (s.format) f.image_format = s.format
  if (s.camera) {
    const [make, model] = s.camera.split('|')
    if (make) f.camera_make = make
    if (model) f.camera_model = model
  }
  if (s.from) f.uploaded_from = s.from
  if (s.to) f.uploaded_to = s.to
  return f
}

export const stateToSort = (s: DriveState): AssetSort => ({ sort: s.sort, dir: s.dir })

/** A stable string for "the same set of photos": changing it drops a "select everything matching" choice. */
export const filterKey = (f: AssetFilter) => JSON.stringify(Object.entries(f).sort())

export const FILTER_KEYS: (keyof DriveState)[] = ['q', 'status', 'tag', 'collection', 'format', 'camera', 'from', 'to', 'favorite']
export const activeFilterCount = (s: DriveState) => FILTER_KEYS.filter((k) => !!s[k]).length

/** What an action will touch, in words (shown in the selection bar and in every confirmation). */
export type Selection = { ids: Set<string>; allMatching: boolean }
export function describeScope(sel: Selection, total: number, loaded: number): string {
  if (sel.allMatching) return `all ${total} photo${total === 1 ? '' : 's'} matching this view, including ones not on screen`
  const n = sel.ids.size
  const hidden = Math.max(0, n - loaded) // picked earlier, in another view
  return `${n} photo${n === 1 ? '' : 's'} you picked${hidden > 0 ? ` (${hidden} from other views)` : ''}`
}
export const targetCount = (sel: Selection, total: number) => (sel.allMatching ? total : sel.ids.size)

export type Crumb = { label: string; album?: string; folder?: string; library?: Library }
/** All photos › Album › Folder › Subfolder. */
export function breadcrumbs(s: DriveState, tree: DriveTree | undefined): Crumb[] {
  const names: Record<Library, string> = {
    all: 'All photos',
    recent: 'Recent uploads',
    favorites: 'Favorites',
    processing: 'Processing',
    failed: 'Failed uploads',
    hidden: 'Hidden',
    unfiled: 'Not in an album',
    highlights: 'Highlights',
  }
  const out: Crumb[] = [{ label: s.album || s.folder ? 'All photos' : names[s.library], library: s.album || s.folder ? 'all' : s.library }]
  if (!tree) return out
  const folders = new Map(tree.folders.map((f) => [f.id, f]))
  const fol = s.folder ? folders.get(s.folder) : undefined
  const albumId = s.album || fol?.album_id
  const album = tree.albums.find((a) => a.id === albumId)
  if (album) out.push({ label: album.title, album: album.id })
  if (fol) {
    const chain: Folder[] = []
    for (let f: Folder | undefined = fol; f; f = f.parent_id ? folders.get(f.parent_id) : undefined) chain.unshift(f)
    for (const f of chain) out.push({ label: f.name, album: f.album_id, folder: f.id })
  }
  return out
}

/** Child folders to show as tiles above the photos. */
export function childFolders(s: DriveState, tree: DriveTree | undefined): Folder[] {
  if (!tree || (!s.album && !s.folder)) return []
  const albumId = s.album || tree.folders.find((f) => f.id === s.folder)?.album_id
  return tree.folders.filter((f) => f.album_id === albumId && (f.parent_id ?? '') === (s.folder || '')).sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true, sensitivity: 'base' }))
}

export const isViewable = (a: Asset) => a.status === 'ready'
export const tileMin: Record<Density, number> = { s: 120, m: 168, l: 240 }

/** Honest plain-language reason for a failed photo (the server sends a stable code, never a stack trace). */
export function failureText(code: string | null | undefined): string {
  switch (code) {
    case 'decode_failed':
    case 'unreadable':
      return 'The file could not be read as a photo.'
    case 'image_too_large':
      return 'The image is larger than the processing limit.'
    case 'storage_unavailable':
      return 'Storage was not reachable. Retrying usually fixes this.'
    case 'timeout':
      return 'Preparing the photo took too long. Retrying may work.'
    case 'infected':
    case 'malware':
      return 'The file was set aside by the safety scan.'
    default:
      return 'The photo could not be prepared. Retrying may help; if it keeps failing, upload it again.'
  }
}
