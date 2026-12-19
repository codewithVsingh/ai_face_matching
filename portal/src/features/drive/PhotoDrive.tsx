import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useCallback, useMemo, useRef, useState } from 'react'
import type { DragEvent } from 'react'
import { useOutletContext, useSearchParams } from 'react-router'
import { albums as albumsApi, assets as assetsApi, drive as driveApi, events as eventsApi, highlights as highlightsApi } from '../../api/photographer'
import type { AssetFilter } from '../../api/photographer'
import type { Asset, BulkAction, BulkResult, DriveSummary, EventItem } from '../../api/types'
import { Alert, Button, ConfirmDialog, EmptyState, ErrorState, Icon, Menu, PageSpinner, PromptDialog, useToast } from '../../components/ui'
import { can } from '../../lib/events'
import { cn } from '../../lib/format'
import { MoveDialog } from '../../pages/app/MoveDialog'
import { driveKeys, useAssets, useCollections, useDriveSummary, useDriveTree } from '../../pages/app/queries'
import { QuickShareDialog } from './QuickShareDialog'
import { EventDownloadDialog } from '../exports/EventDownloadDialog'
import { UploadProvider, useMaybeUploads, useUploads } from '../upload/UploadContext'
import { ContextMenu } from './ContextMenu'
import type { MenuEntry } from './ContextMenu'
import { CollectDialog, OutcomeDialog, TagDialog } from './DriveDialogs'
import { DriveGrid } from './DriveGrid'
import { DriveSidebar } from './DriveSidebar'
import type { Collection } from './DriveSidebar'
import { DriveRow, DriveTile } from './DriveTile'
import { WatermarkStep } from '../overlay/WatermarkPresets'
import { Breadcrumbs, DriveToolbar } from './DriveToolbar'
import { DriveViewer } from './DriveViewer'
import {
  DEFAULT_STATE,
  FILTER_KEYS,
  breadcrumbs,
  childFolders,
  describeScope,
  filterKey,
  parseState,
  serializeState,
  stateToFilter,
  stateToSort,
  targetCount,
  tileMin,
} from './driveModel'
import type { DriveState, Library } from './driveModel'

const MAX_BULK = 2000
const VERB: Record<BulkAction, string> = {
  move: 'Moved',
  hide: 'Hid',
  unhide: 'Showed',
  favorite: 'Favorited',
  unfavorite: 'Removed from favorites:',
  tag_add: 'Tagged',
  tag_remove: 'Removed tags from',
  collection_add: 'Added to the collection:',
  collection_remove: 'Removed from the collection:',
  trash: 'Moved to the trash:',
  restore: 'Restored',
  purge: 'Deleted for good:',
}

/** The Photo Drive of one event. The upload queue belongs to the event layout, so uploads keep going when you leave this page. */
export default function PhotoDrive() {
  const { event } = useOutletContext<{ event: EventItem }>()
  const inherited = useMaybeUploads()
  if (inherited) return <DriveInner event={event} />
  return (
    <UploadProvider eventId={event.id}>
      <DriveInner event={event} />
    </UploadProvider>
  )
}

type Dest = { albumId: string | null; folderId: string | null; label: string }
type Prompt = { kind: 'new-album' } | { kind: 'new-folder'; albumId: string; parentId: string | null } | { kind: 'rename'; target: Collection }
type Pending = { kind: 'move' | 'tags' | 'trash' | 'collect'; ids?: string[] } | null
type Where = { album_id: string | null; folder_id: string | null }
const noFilters = () => Object.fromEntries(FILTER_KEYS.map((k) => [k, DEFAULT_STATE[k]])) as Partial<DriveState>

function DriveInner({ event }: { event: EventItem }) {
  const qc = useQueryClient()
  const toast = useToast()
  const uploads = useUploads()
  const [sp, setSp] = useSearchParams()
  const state = useMemo(() => parseState(sp), [sp])
  const filter = useMemo(() => stateToFilter(state), [state])
  const sort = useMemo(() => stateToSort(state), [state])
  const viewKey = filterKey({ ...filter, ...sort })

  const canUpload = can(event, 'assets.upload')
  const canEdit = can(event, 'assets.write')
  const canAlbums = can(event, 'albums.write')
  const canVisibility = can(event, 'assets.visibility')
  const canTrash = can(event, 'assets.trash')
  const canRescan = can(event, 'ai.rescan')
  const archived = event.state !== 'active'

  // ---- data ----
  const tree = useDriveTree(event.id)
  const q = useAssets(event.id, filter, sort)
  const items = useMemo(() => q.data?.pages.flatMap((p) => p.items) ?? [], [q.data])
  const total = q.data?.pages[0]?.total ?? 0
  const pendingWork = items.some((a) => a.status === 'uploaded' || a.status === 'processing')
  const summary = useDriveSummary(event.id, pendingWork)
  const collections = useCollections(event.id)
  const viewable = useMemo(() => items.filter((a) => a.status === 'ready'), [items])
  const byId = useMemo(() => new Map(items.map((a) => [a.id, a])), [items])
  const onNearEnd = useCallback(() => {
    if (q.hasNextPage && !q.isFetchingNextPage) void q.fetchNextPage()
  }, [q])

  // ---- navigation (everything is in the address bar) ----
  const update = useCallback((patch: Partial<DriveState>) => setSp(serializeState({ ...state, ...patch }), { replace: true }), [state, setSp])
  const goLibrary = (library: Library) => update({ library, album: '', folder: '' })
  const goTo = (album: string, folder: string) => update({ library: 'all', album, folder })
  const clearFilters = () => update(noFilters())
  const crumbs = breadcrumbs(state, tree.data)
  const kids = childFolders(state, tree.data)

  // ---- selection (ids survive filters and folders; "everything matching" is tied to the view it was chosen in) ----
  const [picked, setPicked] = useState<Set<string>>(new Set())
  const [allKey, setAllKey] = useState<string | null>(null)
  const allMatching = allKey === viewKey
  const anchor = useRef<number | null>(null)
  const selecting = picked.size > 0 || allMatching
  const isSelected = (id: string) => allMatching || picked.has(id)
  const clearSel = () => {
    setPicked(new Set())
    setAllKey(null)
    anchor.current = null
  }
  const toggle = (id: string, index: number, shift: boolean) => {
    setAllKey(null)
    setPicked((s) => {
      const n = new Set(s)
      if (shift && anchor.current !== null) {
        const [a, b] = [Math.min(anchor.current, index), Math.max(anchor.current, index)]
        for (const it of items.slice(a, b + 1)) n.add(it.id)
      } else if (n.has(id)) n.delete(id)
      else n.add(id)
      return n
    })
    anchor.current = index
  }
  const selection = { ids: picked, allMatching }
  const n = targetCount(selection, total)
  const scopeText = describeScope(selection, total, items.length)
  const everyLoadedPicked = items.length > 0 && items.every((a) => picked.has(a.id))

  // ---- running actions ----
  const [outcome, setOutcome] = useState<BulkResult | null>(null)
  const [pending, setPending] = useState<Pending>(null)
  const refresh = () => {
    for (const key of driveKeys(event.id)) qc.invalidateQueries({ queryKey: key })
  }
  const bulk = useMutation({
    mutationFn: (req: { action: BulkAction; ids?: string[]; destination?: Where; tags?: string[]; collection_id?: string }) => {
      const useScope = !req.ids && allMatching
      return driveApi.bulk(event.id, {
        action: req.action,
        ids: useScope ? undefined : (req.ids ?? [...picked]),
        scope: useScope ? (filter as AssetFilter) : undefined,
        destination: req.destination,
        collection_id: req.collection_id,
        tags: req.tags,
      })
    },
    onSuccess: (res, req) => {
      refresh()
      clearSel()
      setPending(null)
      const text = `${VERB[req.action]} ${res.succeeded} photo${res.succeeded === 1 ? '' : 's'}${res.failed_total ? `; ${res.failed_total} could not be changed` : ''}.`
      toast.show(text, res.failed_total ? 'error' : 'success')
      if (res.failed_total) setOutcome(res)
    },
  })
  const run = (action: BulkAction, ids?: string[]) => bulk.mutate({ action, ids })

  const toggleFavorite = useMutation({
    mutationFn: (a: Asset) => driveApi.bulk(event.id, { action: a.favorite ? 'unfavorite' : 'favorite', ids: [a.id] }),
    onMutate: async (a) => {
      await qc.cancelQueries({ queryKey: ['assets', event.id] })
      await qc.cancelQueries({ queryKey: ['drive-summary', event.id] })
      const prevAssets = qc.getQueriesData<{ pages: { items: Asset[]; total: number }[]; pageParams: unknown[] }>({ queryKey: ['assets', event.id] })
      const prevSummary = qc.getQueryData<DriveSummary>(['drive-summary', event.id])
      const nextFav = !a.favorite
      for (const [key, data] of prevAssets) {
        if (!data?.pages) continue
        qc.setQueryData(key, {
          ...data,
          pages: data.pages.map((p) => ({
            ...p,
            items: p.items.map((it) => (it.id === a.id ? { ...it, favorite: nextFav } : it)),
          })),
        })
      }
      if (prevSummary) {
        qc.setQueryData<DriveSummary>(['drive-summary', event.id], {
          ...prevSummary,
          favorites: Math.max(0, prevSummary.favorites + (nextFav ? 1 : -1)),
        })
      }
      return { prevAssets, prevSummary }
    },
    onError: (e, _a, ctx) => {
      if (ctx) {
        for (const [key, data] of ctx.prevAssets) qc.setQueryData(key, data)
        if (ctx.prevSummary) qc.setQueryData(['drive-summary', event.id], ctx.prevSummary)
      }
      toast.show(e.message, 'error')
    },
    onSettled: () => {
      void qc.invalidateQueries({ queryKey: ['assets', event.id] })
      void qc.invalidateQueries({ queryKey: ['drive-summary', event.id] })
    },
  })

  // face matching is a biometric setting: never applied to "everything matching", only to photos picked by hand
  const perPhoto = useMutation({
    mutationFn: async ({ ids, body, verb }: { ids: string[]; body: Parameters<typeof assetsApi.patch>[1]; verb: string }) => {
      const r = await Promise.allSettled(ids.map((id) => assetsApi.patch(id, body)))
      return { verb, ok: r.filter((x) => x.status === 'fulfilled').length, failed: r.filter((x) => x.status === 'rejected').length }
    },
    onSuccess: ({ verb, ok, failed }) => {
      refresh()
      clearSel()
      setPending(null)
      toast.show(`${verb} ${ok} photo${ok === 1 ? '' : 's'}${failed ? `; ${failed} failed` : ''}.`, failed ? 'error' : 'success')
    },
  })
  const retryAll = useMutation({
    mutationFn: async (ids: string[]) => (await Promise.allSettled(ids.map((id) => assetsApi.retry(id)))).filter((x) => x.status === 'fulfilled').length,
    onSuccess: (ok) => {
      refresh()
      clearSel()
      toast.show(`Queued ${ok} photo${ok === 1 ? '' : 's'} for processing again.`, 'success')
    },
  })

  // highlights: workspace writers choose what guests see first; the server re-checks that each photo is ready and visible
  const addHighlights = useMutation({
    mutationFn: (ids: string[]) => highlightsApi.add(event.id, ids),
    onSuccess: (res) => {
      refresh()
      qc.invalidateQueries({ queryKey: ['highlights', event.id] })
      clearSel()
      const skipped = res.skipped.length
      toast.show(`Added ${res.added} to highlights${skipped ? `; ${skipped} skipped (${[...new Set(res.skipped.map((s) => s.reason))].join(', ').toLowerCase()})` : ''}.`, skipped ? 'error' : 'success')
    },
    onError: (e) => toast.show(e.message, 'error'),
  })
  const removeHighlight = useMutation({
    mutationFn: (ids: string[]) => highlightsApi.remove(event.id, ids),
    onSuccess: () => {
      refresh()
      qc.invalidateQueries({ queryKey: ['highlights', event.id] })
      toast.show('Removed from highlights.', 'success')
    },
    onError: (e) => toast.show(e.message, 'error'),
  })

  // ---- collections ----
  const [prompt, setPrompt] = useState<Prompt | null>(null)
  const [deleting, setDeleting] = useState<Collection | null>(null)
  const collection = useMutation({
    mutationFn: (fn: () => Promise<unknown>) => fn(),
    onSuccess: () => {
      refresh()
      setPrompt(null)
      setDeleting(null)
    },
    onError: () => undefined, // shown inside the dialog that started it
  })
  const submitPrompt = (value: string) => {
    if (!prompt) return
    if (prompt.kind === 'new-album') collection.mutate(() => albumsApi.create(event.id, value))
    else if (prompt.kind === 'new-folder') collection.mutate(() => albumsApi.createFolder(prompt.albumId, value, prompt.parentId))
    else {
      const t = prompt.target
      collection.mutate(() => (t.kind === 'album' ? albumsApi.rename(t.album.id, value) : albumsApi.patchFolder(t.folder.id, { name: value })))
    }
  }
  const promptTitle = !prompt ? '' : prompt.kind === 'new-album' ? 'New album' : prompt.kind === 'new-folder' ? 'New folder' : prompt.target.kind === 'album' ? 'Rename album' : 'Rename folder'
  const promptInitial = prompt?.kind === 'rename' ? (prompt.target.kind === 'album' ? prompt.target.album.title : prompt.target.folder.name) : ''
  const moveAlbum = (id: string, dir: -1 | 1) => {
    const ids = (tree.data?.albums ?? []).map((a) => a.id)
    const i = ids.indexOf(id)
    const j = i + dir
    if (i < 0 || j < 0 || j >= ids.length) return
    ;[ids[i], ids[j]] = [ids[j], ids[i]]
    collection.mutate(() => albumsApi.order(event.id, ids))
  }
  const clearCover = (c: Collection) => collection.mutate(() => (c.kind === 'album' ? albumsApi.setCover(c.album.id, null) : albumsApi.patchFolder(c.folder.id, { cover_asset_id: null })))
  const canEventCover = canEdit && can(event, 'event.edit')
  const canShare = can(event, 'links.create') && event.state === 'active'
  const [sharing, setSharing] = useState<Asset | null>(null)
  const shareable = (a: Asset) => canShare && a.status === 'ready' && !a.hidden
  // Phase 26.1: a photo can become the cover of the folder and the album it is IN, from any view
  // (not only while browsing inside that folder or album). Inside one, its own id is the fallback.
  const coverActions = (a: Asset): { label: string; onSelect: () => void }[] => {
    if (!canAlbums || a.status !== 'ready') return []
    const folderId = a.folder_id ?? state.folder
    const albumId = a.album_id ?? state.album
    const done = () => toast.show('Cover updated.', 'success')
    return [
      ...(folderId ? [{ label: 'Set as folder cover', onSelect: () => (collection.mutate(() => albumsApi.patchFolder(folderId, { cover_asset_id: a.id })), done()) }] : []),
      ...(albumId ? [{ label: 'Set as album cover', onSelect: () => (collection.mutate(() => albumsApi.setCover(albumId, a.id)), done()) }] : []),
    ]
  }
  const eventCover = useMutation({
    mutationFn: (a: Asset) => eventsApi.patch(event.id, { cover_asset_id: a.id }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['event', event.id] })
      qc.invalidateQueries({ queryKey: ['events'] })
      qc.invalidateQueries({ queryKey: ['dashboard'] })
      qc.invalidateQueries({ queryKey: ['design', event.id] })
      toast.show('Event cover updated.', 'success')
    },
    onError: (e) => toast.show(e.message, 'error'),
  })

  // ---- uploading ----
  const [destOverride, setDestOverride] = useState<Dest | null>(null)
  const [picking, setPicking] = useState(false)
  const folderById = useMemo(() => new Map((tree.data?.folders ?? []).map((f) => [f.id, f])), [tree.data])
  const here: Dest = useMemo(() => {
    const fol = state.folder ? folderById.get(state.folder) : undefined
    const albumId = fol?.album_id ?? (state.album || null)
    const album = tree.data?.albums.find((a) => a.id === albumId)
    return { albumId, folderId: state.folder || null, label: album ? (fol ? `${album.title} / ${fol.name}` : album.title) : 'Not in an album' }
  }, [state, folderById, tree.data])
  const dest = destOverride ?? here
  const fileInput = useRef<HTMLInputElement>(null)
  const folderInput = useRef<HTMLInputElement | null>(null)
  const [dragging, setDragging] = useState(false)
  const [note, setNote] = useState('')
  const noteFor = (r: { skipped: number; notPhotos?: number }) => {
    const bits = []
    if (r.skipped) bits.push(`${r.skipped} already in the queue`)
    if (r.notPhotos) bits.push(`${r.notPhotos} file${r.notPhotos === 1 ? ' was' : 's were'} not photos and skipped`)
    setNote(bits.join(' · '))
  }
  const addFiles = (list: FileList | File[]) => {
    const files = Array.from(list)
    if (files.length && !archived && canUpload) noteFor(uploads.addFiles(files, { albumId: dest.albumId, folderId: dest.folderId }, dest.label))
  }
  const addFolder = async (list: FileList) => {
    if (archived || !canUpload) return
    noteFor(await uploads.addFolder(Array.from(list), { albumId: dest.albumId, folderId: dest.folderId }, dest.label, tree.data))
  }
  const onDragOver = (e: DragEvent) => {
    if (e.dataTransfer.types.includes('Files') && canUpload && !archived) {
      e.preventDefault()
      setDragging(true)
    }
  }
  const onDrop = (e: DragEvent) => {
    if (!e.dataTransfer.types.includes('Files')) return
    e.preventDefault()
    setDragging(false)
    addFiles(e.dataTransfer.files)
  }

  // ---- viewer and context menu ----
  const [viewer, setViewer] = useState<number | null>(null)
  const [menu, setMenu] = useState<{ x: number; y: number; asset: Asset } | null>(null)
  const actOn = (a: Asset) => (picked.has(a.id) && !allMatching ? [...picked] : [a.id])
  const known = summary.data?.tags.map((t) => t.name) ?? []
  const suggestions = useQuery({ queryKey: ['tag-suggestions', event.id], queryFn: () => driveApi.tagSuggestions(event.id), enabled: pending?.kind === 'tags' })
  const originalHref = can(event, 'exports') ? (a: Asset) => `/api/assets/${a.id}/original` : undefined
  const singleTags = pending?.kind === 'tags' && pending.ids?.length === 1 ? (byId.get(pending.ids[0])?.tags ?? []) : []
  const pendingCount = pending?.ids ? pending.ids.length : n

  const menuItems = (a: Asset): MenuEntry[] => {
    const ids = actOn(a)
    const many = ids.length > 1
    const base: MenuEntry[] = [{ label: 'Open', onSelect: () => setViewer(viewable.findIndex((v) => v.id === a.id)), disabled: a.status !== 'ready' }]
    if (!canEdit && !canVisibility && !canTrash) return base
    return [
      ...base,
      ...(canEdit
        ? [
            { label: a.favorite ? 'Remove from favorites' : 'Add to favorites', onSelect: () => run(a.favorite ? 'unfavorite' : 'favorite', ids) },
            ...(a.hidden && !canVisibility ? [] : [{ label: a.hidden ? 'Show to guests' : 'Hide from guests', onSelect: () => run(a.hidden ? 'unhide' : 'hide', ids) }]),
          ]
        : canVisibility && a.hidden
          ? [{ label: 'Show to guests', onSelect: () => run('unhide', ids) }]
          : []),
      ...(canVisibility && a.status === 'ready' ? [{ label: a.highlighted ? 'Remove from highlights' : many ? `Add ${ids.length} photos to highlights` : 'Add to highlights', onSelect: () => (a.highlighted ? removeHighlight.mutate(ids) : addHighlights.mutate(ids)) }] : []),
      ...(canEdit
        ? [
            { label: many ? `Move ${ids.length} photos…` : 'Move…', onSelect: () => setPending({ kind: 'move', ids }) },
            { label: 'Tags…', onSelect: () => setPending({ kind: 'tags', ids }) },
            { label: 'Collection…', onSelect: () => setPending({ kind: 'collect', ids }) },
          ]
        : []),
      ...coverActions(a),
      ...(shareable(a) ? [{ label: 'Share this photo…', onSelect: () => setSharing(a) }] : []),
      ...(canEventCover && a.status === 'ready' ? [{ label: 'Set as event cover', onSelect: () => eventCover.mutate(a) }] : []),
      { label: 'Select', onSelect: () => toggle(a.id, items.indexOf(a), false) },
      ...(canTrash ? [{ label: many ? `Move ${ids.length} photos to trash…` : 'Move to trash…', onSelect: () => setPending({ kind: 'trash', ids }), danger: true, separatorBefore: true }] : []),
    ]
  }

  const [downloading, setDownloading] = useState(false)
  const [sidebarOpen, setSidebarOpen] = useState(false)
  const proc = summary.data
  const filtering = FILTER_KEYS.some((k) => !!state[k])
  const albumTitle = tree.data?.albums.find((a) => a.id === (state.album || here.albumId))?.title

  const tileProps = (a: Asset, i: number) => ({
    asset: a,
    index: i,
    selected: isSelected(a.id),
    selecting,
    showFaces: event.face_search_enabled,
    canFavorite: canEdit,
    dragIds: () => (picked.has(a.id) ? [...picked] : [a.id]),
    onOpen: () => setViewer(viewable.findIndex((v) => v.id === a.id)),
    onToggle: (shift: boolean) => toggle(a.id, i, shift),
    onFavorite: () => toggleFavorite.mutate(a),
    onContext: (e: { clientX: number; clientY: number; preventDefault: () => void }) => {
      e.preventDefault()
      setMenu({ x: e.clientX, y: e.clientY, asset: a })
    },
  })

  return (
    <div className="drive" onDragOver={onDragOver} onDragLeave={(e) => e.currentTarget === e.target && setDragging(false)} onDrop={onDrop}>
      <input
        ref={fileInput}
        type="file"
        multiple
        accept="image/jpeg,image/png,image/webp"
        className="sr-only"
        aria-label="Choose photos to upload"
        tabIndex={-1}
        onChange={(e) => {
          if (e.target.files) addFiles(e.target.files)
          e.target.value = ''
        }}
        disabled={archived || !canUpload}
      />
      <input
        ref={(el) => {
          folderInput.current = el
          el?.setAttribute('webkitdirectory', '')
        }}
        type="file"
        multiple
        className="sr-only"
        aria-label="Choose a folder of photos to upload"
        tabIndex={-1}
        onChange={(e) => {
          if (e.target.files) void addFolder(e.target.files)
          e.target.value = ''
        }}
        disabled={archived || !canUpload}
      />

      <div className="mb-2.5 flex flex-wrap items-center justify-between gap-3">
        <div className="flex min-w-0 flex-wrap items-center gap-2.5">
          <Breadcrumbs crumbs={crumbs} onGo={(c) => (c.album || c.folder ? goTo(c.album ?? '', c.folder ?? '') : goLibrary(c.library ?? 'all'))} />
          <span className="rounded-full bg-ink/5 px-2.5 py-0.5 text-xs font-medium tabular-nums text-muted" role="status" aria-live="polite">
            {total} photo{total === 1 ? '' : 's'}
            {proc && proc.processing > 0 && ` · ${proc.processing} preparing`}
            {proc && proc.failed + proc.quarantined > 0 && ` · ${proc.failed + proc.quarantined} issues`}
          </span>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="secondary" size="sm" className="xl:hidden" onClick={() => setSidebarOpen((v) => !v)} aria-expanded={sidebarOpen}>
            Library
          </Button>
          {can(event, 'exports') && (
            <Button variant="secondary" size="sm" onClick={() => setDownloading(true)} disabled={total === 0}>
              Download…
            </Button>
          )}
          {canUpload && (
            <>
              <Button variant="secondary" size="sm" onClick={() => folderInput.current?.click()} disabled={archived}>
                Upload folder
              </Button>
              <Button size="sm" onClick={() => fileInput.current?.click()} disabled={archived} icon={<Icon name="upload" />}>
                Upload photos
              </Button>
            </>
          )}
        </div>
      </div>
      {canUpload && !archived && (
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-line bg-surface px-3 py-1.5 text-xs text-muted" role="status">
          <span>
            Upload to <strong className="text-ink">{dest.label}</strong>
            {destOverride ? ' (chosen)' : ''} ·{' '}
            <button type="button" className="font-medium text-brand-700 underline underline-offset-2 hover:text-brand-600" onClick={() => setPicking(true)}>
              Change
            </button>
            {destOverride && (
              <>
                {' · '}
                <button type="button" className="font-medium text-brand-700 underline underline-offset-2 hover:text-brand-600" onClick={() => setDestOverride(null)}>
                  Follow where I am
                </button>
              </>
            )}
            {note && <span> · {note}</span>}
          </span>
          <span className="text-[11px] text-muted">JPEG, PNG, WebP · max 100 MB</span>
        </div>
      )}
      {canUpload && !archived && can(event, 'sponsors.manage') && <WatermarkStep event={event} />}
      {archived && <p className="mb-3 text-sm text-muted">This event is archived. Restore it in Settings to add photos.</p>}

      <div className="drive-layout">
        <div className={cn('drive-side', sidebarOpen && 'is-open')}>
          <DriveSidebar
            tree={tree.data}
            summary={summary.data}
            state={state}
            canEdit={canAlbums}
            trashHref={canTrash ? '../trash' : undefined}
            trashCount={summary.data?.trash}
            actions={{
              onLibrary: (l) => (goLibrary(l), setSidebarOpen(false)),
              onOpen: (a, f) => (goTo(a, f), setSidebarOpen(false)),
              onNewAlbum: () => setPrompt({ kind: 'new-album' }),
              onNewFolder: (albumId, parentId) => setPrompt({ kind: 'new-folder', albumId, parentId }),
              onRename: (target) => setPrompt({ kind: 'rename', target }),
              onDelete: setDeleting,
              onMoveAlbum: moveAlbum,
              onClearCover: clearCover,
              onDropPhotos: (albumId, folderId, ids) => bulk.mutate({ action: 'move', ids, destination: { album_id: albumId, folder_id: folderId } }),
            }}
          />
        </div>

        <div className="min-w-0 space-y-3">
          <DriveToolbar state={state} summary={summary.data} collections={collections.data} onChange={update} onClearFilters={clearFilters} />

          {selecting && (
            <div role="region" aria-label="Selected photos" className="drive-bulk-bar sticky top-[calc(var(--header-h,60px)+8px)] z-20 rounded-xl border border-line-strong bg-surface/95 px-3 py-2 shadow-md backdrop-blur-md">
              <div className="flex flex-wrap items-center gap-1.5">
                <p className="mr-auto flex items-center gap-2 pr-2 text-sm font-medium">
                  <span className="rounded-full bg-brand-50 px-2.5 py-0.5 text-xs font-semibold text-brand-700">{n} selected</span>
                  {allMatching && <span className="text-xs font-normal text-muted">Applies to {scopeText}.</span>}
                </p>
                {canEdit && (
                  <>
                    <Button size="sm" variant="secondary" icon={<Icon name="heart" className="size-3.5" />} onClick={() => run('favorite')}>
                      Favorite
                    </Button>
                    <Button size="sm" variant="secondary" icon={<Icon name="folder" className="size-3.5" />} onClick={() => setPending({ kind: 'move' })}>
                      Move…
                    </Button>
                    <Button size="sm" variant="secondary" icon={<Icon name="tag" className="size-3.5" />} onClick={() => setPending({ kind: 'tags' })}>
                      Tags…
                    </Button>
                    <Button size="sm" variant="secondary" icon={<Icon name="panel" className="size-3.5" />} onClick={() => setPending({ kind: 'collect' })}>
                      Collection…
                    </Button>
                    <Menu
                      label="More photo actions"
                      align="end"
                      triggerClassName="drive-bulk-trigger inline-flex items-center border border-line-strong bg-surface font-medium text-ink hover:bg-paper"
                      panelClassName="w-56 p-1.5"
                      trigger={
                        <>
                          <Icon name="more" className="size-3.5" />
                          <span>More</span>
                        </>
                      }
                    >
                      {({ close }) => (
                        <>
                          {canVisibility && (
                            <button
                              type="button"
                              className="menu-item"
                              disabled={allMatching || addHighlights.isPending}
                              onClick={() => {
                                close()
                                addHighlights.mutate(allMatching ? [] : [...picked])
                              }}
                            >
                              <Icon name="star" />
                              Add to highlights
                            </button>
                          )}
                          <button
                            type="button"
                            className="menu-item"
                            onClick={() => {
                              close()
                              run('hide')
                            }}
                          >
                            <Icon name="eyeoff" />
                            Hide from guests
                          </button>
                          {canVisibility && (
                            <button
                              type="button"
                              className="menu-item"
                              onClick={() => {
                                close()
                                run('unhide')
                              }}
                            >
                              <Icon name="eye" />
                              Show to guests
                            </button>
                          )}
                          {canUpload && state.library === 'failed' && !allMatching && (
                            <button
                              type="button"
                              className="menu-item"
                              disabled={retryAll.isPending}
                              onClick={() => {
                                close()
                                retryAll.mutate([...picked])
                              }}
                            >
                              <Icon name="restore" />
                              Retry processing
                            </button>
                          )}
                          {canRescan && event.face_search_enabled && !allMatching && (
                            <>
                              <button
                                type="button"
                                className="menu-item"
                                onClick={() => {
                                  close()
                                  perPhoto.mutate({ ids: [...picked], body: { faces_excluded: true }, verb: 'Stopped face matching for' })
                                }}
                              >
                                <Icon name="eyeoff" />
                                Don’t match faces
                              </button>
                              <button
                                type="button"
                                className="menu-item"
                                onClick={() => {
                                  close()
                                  perPhoto.mutate({ ids: [...picked], body: { faces_excluded: false }, verb: 'Re-enabled face matching for' })
                                }}
                              >
                                <Icon name="user" />
                                Match faces again
                              </button>
                            </>
                          )}
                        </>
                      )}
                    </Menu>
                  </>
                )}
                {canTrash && (
                  <Button size="sm" variant="danger" aria-label="Move to trash…" title="Move to trash…" icon={<Icon name="trash" className="size-3.5" />} onClick={() => setPending({ kind: 'trash' })}>
                    Trash
                  </Button>
                )}
                <Button size="sm" variant="ghost" onClick={clearSel}>
                  Clear
                </Button>
              </div>
              {!allMatching && everyLoadedPicked && total > items.length && (
                <p className="mt-2 text-sm">
                  All {items.length} loaded photos are selected.{' '}
                  {total <= MAX_BULK ? (
                    <button type="button" className="font-medium text-brand-700 underline" onClick={() => setAllKey(viewKey)}>
                      Select all {total} photos in this view
                    </button>
                  ) : (
                    <span className="text-muted">More than {MAX_BULK} photos match; narrow the view to act on all of them at once.</span>
                  )}
                </p>
              )}
            </div>
          )}

          {kids.length > 0 && (
            <ul aria-label="Folders" className="mb-4 flex flex-wrap gap-2">
              {kids.map((f) => (
                <li key={f.id}>
                  <button type="button" onClick={() => goTo(f.album_id, f.id)} className="flex h-12 items-center gap-2 rounded-xl border border-line bg-surface pl-1.5 pr-3 text-sm hover:bg-ink/5">
                    {f.cover_url ? (
                      <img src={f.cover_url} alt="" className="size-9 rounded-lg object-cover" />
                    ) : (
                      <span className="grid size-9 place-items-center rounded-lg bg-line">
                        <Icon name="folder" className="size-4" />
                      </span>
                    )}
                    <span className="font-medium">{f.name}</span>
                    <span className="text-muted">{f.asset_count ?? 0}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}

          {q.isPending && <PageSpinner label="Loading photos" />}
          {q.error && <ErrorState title="Photos could not be loaded" message={q.error.message} onRetry={() => void q.refetch()} />}
          {!q.isPending && !q.error && items.length === 0 && (
            <EmptyState title={filtering ? 'No photos match' : emptyTitle(state.library, !!(state.album || state.folder))}>
              {filtering ? (
                <>
                  Nothing matches these filters.{' '}
                  <button type="button" className="text-brand-700 underline" onClick={clearFilters}>
                    Clear filters
                  </button>
                </>
              ) : (
                emptyText(state.library, !!(state.album || state.folder), canUpload)
              )}
            </EmptyState>
          )}
          {items.length > 0 && (
            <DriveGrid
              layout={state.layout}
              items={items}
              minTile={tileMin[state.size]}
              onNearEnd={onNearEnd}
              renderTile={(a, i, aspect) => <DriveTile {...tileProps(a, i)} aspect={aspect} />}
              renderRow={(a, i) => <DriveRow {...tileProps(a, i)} />}
            />
          )}
          {q.isFetchingNextPage && <PageSpinner label="Loading more photos" />}
        </div>
      </div>

      {dragging && (
        <div className="pointer-events-none fixed inset-0 z-40 grid place-items-center bg-brand-600/10">
          <p className="rounded-2xl border-2 border-dashed border-brand-600 bg-surface px-8 py-6 text-lg font-semibold shadow-xl">Drop photos to upload to {dest.label}</p>
        </div>
      )}
      {menu && <ContextMenu at={menu} label="Photo actions" items={menuItems(menu.asset)} onClose={() => setMenu(null)} />}

      <DriveViewer
        items={viewable}
        index={viewer !== null && viewable[viewer] ? viewer : null}
        onIndexChange={setViewer}
        onClose={() => setViewer(null)}
        onNearEnd={onNearEnd}
        canEdit={canEdit}
        actions={{
          onFavorite: (a) => run(a.favorite ? 'unfavorite' : 'favorite', [a.id]),
          onHide: (a) => (a.hidden && !canVisibility ? toast.show('You need photo visibility permission to show hidden photos to guests.', 'error') : run(a.hidden ? 'unhide' : 'hide', [a.id])),
          onMove: (a) => setPending({ kind: 'move', ids: [a.id] }),
          onTags: (a) => setPending({ kind: 'tags', ids: [a.id] }),
          onTrash: canTrash ? (a) => setPending({ kind: 'trash', ids: [a.id] }) : undefined,
          coverActions,
          onShare: (a) => setSharing(a),
          canShare: shareable,
          onSetEventCover: canEventCover ? (a) => eventCover.mutate(a) : undefined,
          originalHref,
        }}
      />

      <QuickShareDialog key={sharing?.id ?? 'none'} event={event} asset={sharing} onClose={() => setSharing(null)} />
      <EventDownloadDialog open={downloading} eventId={event.id} albumId={state.album || here.albumId || ''} albumTitle={albumTitle} onClose={() => setDownloading(false)} />
      <MoveDialog
        open={pending?.kind === 'move'}
        eventId={event.id}
        count={pendingCount}
        busy={bulk.isPending}
        error={bulk.error?.message}
        onClose={() => setPending(null)}
        onMove={(albumId, folderId) => bulk.mutate({ action: 'move', ids: pending?.ids, destination: { album_id: albumId, folder_id: folderId } })}
      />
      <MoveDialog
        open={picking}
        eventId={event.id}
        count={0}
        title="Upload destination"
        confirmLabel="Use this destination"
        onClose={() => setPicking(false)}
        onMove={(albumId, folderId) => {
          const fol = folderId ? folderById.get(folderId) : undefined
          const album = tree.data?.albums.find((a) => a.id === albumId)
          setDestOverride({ albumId, folderId, label: album ? (fol ? `${album.title} / ${fol.name}` : album.title) : 'Not in an album' })
          setPicking(false)
        }}
      />
      <CollectDialog
        open={pending?.kind === 'collect'}
        count={pendingCount}
        // a private collection decides who sees a photo: only workspace writers may change it (the server enforces this too)
        collections={(collections.data ?? []).filter((c) => canVisibility || !c.private)}
        busy={bulk.isPending}
        error={bulk.error?.message}
        onClose={() => setPending(null)}
        onSubmit={(collectionId, op) => bulk.mutate({ action: op === 'add' ? 'collection_add' : 'collection_remove', ids: pending?.ids, collection_id: collectionId })}
      />
      <TagDialog
        open={pending?.kind === 'tags'}
        mode={pending?.ids?.length === 1 ? 'edit' : 'bulk'}
        count={pendingCount}
        initial={singleTags}
        suggestions={suggestions.data?.suggestions ?? []}
        known={known}
        busy={bulk.isPending || perPhoto.isPending}
        error={bulk.error?.message}
        onClose={() => setPending(null)}
        onSubmit={(tags, op) => {
          const ids = pending?.ids
          if (ids?.length === 1) perPhoto.mutate({ ids, body: { tags }, verb: 'Updated tags on' })
          else bulk.mutate({ action: op === 'add' ? 'tag_add' : 'tag_remove', ids, tags })
        }}
      />
      <ConfirmDialog
        open={pending?.kind === 'trash'}
        title={`Move ${pendingCount} photo${pendingCount === 1 ? '' : 's'} to the trash?`}
        confirmLabel="Move to trash"
        busy={bulk.isPending}
        error={bulk.error?.message}
        onClose={() => setPending(null)}
        onConfirm={() => {
          bulk.mutate({ action: 'trash', ids: pending?.ids })
          setViewer(null)
        }}
      >
        <p>
          {pendingCount === 1 ? 'This photo disappears' : 'These photos disappear'} for guests, from download ZIPs and from face matching straight away. Nothing is erased yet: open the Trash to put {pendingCount === 1 ? 'it' : 'them'} back, or to delete for
          good.
        </p>
        {!pending?.ids && allMatching && <p className="mt-2 font-medium">This applies to {scopeText}.</p>}
      </ConfirmDialog>
      <PromptDialog
        open={prompt !== null}
        title={promptTitle}
        label={prompt?.kind === 'new-album' || (prompt?.kind === 'rename' && prompt.target.kind === 'album') ? 'Album name' : 'Folder name'}
        initial={promptInitial}
        confirmLabel={prompt?.kind === 'rename' ? 'Rename' : 'Create'}
        busy={collection.isPending}
        error={collection.error?.message}
        onSubmit={submitPrompt}
        onClose={() => (setPrompt(null), collection.reset())}
      />
      <ConfirmDialog
        open={deleting !== null}
        title={deleting?.kind === 'album' ? `Delete the album “${deleting.album.title}”?` : `Delete the folder “${deleting?.kind === 'folder' ? deleting.folder.name : ''}”?`}
        confirmLabel={deleting?.kind === 'album' ? 'Delete album' : 'Delete folder'}
        danger
        busy={collection.isPending}
        error={collection.error?.message}
        onClose={() => (setDeleting(null), collection.reset())}
        onConfirm={() => deleting && collection.mutate(() => (deleting.kind === 'album' ? albumsApi.remove(deleting.album.id) : albumsApi.removeFolder(deleting.folder.id)))}
      >
        <p>
          Your photos are <strong>not</strong> deleted. {deleting?.kind === 'album' ? 'They stay in the event, no longer in any album, and any folders inside the album are removed.' : 'They stay in the album, no longer in a folder, and any folders inside this folder are removed.'}
        </p>
      </ConfirmDialog>
      <OutcomeDialog result={outcome} names={byId} onClose={() => setOutcome(null)} />
      {bulk.error && !pending && <Alert className="mt-3">{bulk.error.message}</Alert>}
    </div>
  )
}

function emptyTitle(lib: Library, inCollection: boolean) {
  if (inCollection) return 'Nothing here yet'
  return { all: 'No photos yet', recent: 'No recent uploads', favorites: 'No favorites yet', processing: 'Nothing is being processed', failed: 'No failed uploads', hidden: 'No hidden photos', unfiled: 'Every photo is in an album', highlights: 'No highlights yet' }[lib]
}
function emptyText(lib: Library, inCollection: boolean, canEdit: boolean) {
  if (inCollection) return canEdit ? 'Upload into this collection, drag photos onto it, or move photos here.' : 'Nothing has been added here.'
  switch (lib) {
    case 'all':
      return canEdit ? 'Drop your event photos anywhere on this page, or use Upload photos. Guests only see them once you share a link.' : 'No photos have been added to this event yet.'
    case 'favorites':
      return 'Click the heart icon on any photo, or select photos and choose Favorite.'
    case 'failed':
      return 'Photos that cannot be prepared appear here with the reason, so you can retry them.'
    case 'hidden':
      return 'Photos you hide from guests appear here.'
    case 'highlights':
      return 'Select photos and choose Add to highlights to feature them on the guest event page.'
    default:
      return 'Nothing matches this part of the library.'
  }
}
