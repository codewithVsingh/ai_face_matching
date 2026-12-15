import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useCallback, useMemo, useState } from 'react'
import { useOutletContext } from 'react-router'
import { assets as assetsApi } from '../../api/photographer'
import type { Asset, EventItem } from '../../api/types'
import { Lightbox } from '../../components/Lightbox'
import type { LightboxItem } from '../../components/Lightbox'
import { PhotoGrid } from '../../components/PhotoGrid'
import {
  Alert,
  Button,
  ConfirmDialog,
  EmptyState,
  PageSpinner,
  SelectField,
  useToast,
} from '../../components/ui'
import { EventDownloadDialog } from '../../features/exports/EventDownloadDialog'
import { UploadPanel } from '../../features/upload/UploadPanel'
import { buildTree, flattenTree } from '../../lib/folders'
import { MoveDialog } from './MoveDialog'
import { PhotoTile } from './PhotoTile'
import { useAlbums, useAssets, useFolders, useProcessing } from './queries'

export default function EventPhotos() {
  const { event } = useOutletContext<{ event: EventItem }>()
  const qc = useQueryClient()
  const toast = useToast()

  const [albumFilter, setAlbumFilter] = useState('')
  const [uploadAlbum, setUploadAlbum] = useState('')
  const [uploadFolder, setUploadFolder] = useState('')
  const [selected, setSelected] = useState<Set<string>>(new Set())
  const [viewer, setViewer] = useState<number | null>(null)
  const [moving, setMoving] = useState<string[] | null>(null)
  const [deleting, setDeleting] = useState<string[] | null>(null)
  const [downloading, setDownloading] = useState(false)

  const albums = useAlbums(event.id)
  const uploadFolders = useFolders(uploadAlbum || null)
  const q = useAssets(event.id, albumFilter ? { album_id: albumFilter } : {})
  const items = useMemo(() => q.data?.pages.flatMap((p) => p.items) ?? [], [q.data])
  const total = q.data?.pages[0]?.total ?? 0
  const pending = items.some((a) => a.status === 'uploaded' || a.status === 'processing')
  const processing = useProcessing(event.id, pending || undefined)

  const viewable = useMemo(() => items.filter((a) => a.status === 'ready'), [items])
  const lightboxItems: LightboxItem[] = useMemo(
    () =>
      viewable.map((a, i) => ({
        id: a.id,
        src: a.preview_url,
        alt: `Photo ${i + 1} of ${viewable.length}: ${a.original_filename}`,
      })),
    [viewable],
  )
  const folderOptions = useMemo(() => flattenTree(buildTree(uploadFolders.data ?? [])), [uploadFolders.data])
  const albumTitle = (id: string) => albums.data?.find((a) => a.id === id)?.title ?? 'album'
  const uploadLabel = uploadAlbum
    ? uploadFolder
      ? `${albumTitle(uploadAlbum)} / ${folderOptions.find((o) => o.folder.id === uploadFolder)?.folder.name ?? 'folder'}`
      : albumTitle(uploadAlbum)
    : 'Unfiled'

  const onNearEnd = useCallback(() => {
    if (q.hasNextPage && !q.isFetchingNextPage) void q.fetchNextPage()
  }, [q])

  const refresh = () => {
    qc.invalidateQueries({ queryKey: ['account-usage'] })
    qc.invalidateQueries({ queryKey: ['assets', event.id] }) // also refreshes the Trash count
    qc.invalidateQueries({ queryKey: ['albums', event.id] })
    qc.invalidateQueries({ queryKey: ['event', event.id] })
  }
  const bulk = useMutation({
    mutationFn: async ({
      ids,
      run,
      verb,
    }: {
      ids: string[]
      run: (id: string) => Promise<unknown>
      verb: string
    }) => {
      const results = await Promise.allSettled(ids.map(run))
      const failed = results.filter((r) => r.status === 'rejected').length
      return { verb, ok: ids.length - failed, failed }
    },
    onSuccess: ({ verb, ok, failed }) => {
      refresh()
      setSelected(new Set())
      setMoving(null)
      setDeleting(null)
      if (failed) toast.show(`${verb} ${ok} photo${ok === 1 ? '' : 's'}; ${failed} failed.`, 'error')
      else toast.show(`${verb} ${ok} photo${ok === 1 ? '' : 's'}.`, 'success')
    },
  })

  const toggle = (id: string) =>
    setSelected((s) => {
      const n = new Set(s)
      if (n.has(id)) n.delete(id)
      else n.add(id)
      return n
    })
  const ids = [...selected]
  const hide = (list: string[], hidden: boolean) =>
    bulk.mutate({
      ids: list,
      verb: hidden ? 'Hid' : 'Restored',
      run: (id) => assetsApi.patch(id, { hidden }),
    })
  // opt photos out of (or back into) face matching; the photo itself stays visible
  const matchFaces = (list: string[], excluded: boolean) =>
    bulk.mutate({
      ids: list,
      verb: excluded ? 'Stopped face matching for' : 'Re-enabled face matching for',
      run: (id) => assetsApi.patch(id, { faces_excluded: excluded }),
    })

  const proc = processing.data?.assets
  const nProcessing = (proc?.uploaded ?? 0) + (proc?.processing ?? 0)
  const nProblem = (proc?.failed ?? 0) + (proc?.quarantined ?? 0)
  const current = viewer !== null ? viewable[viewer] : undefined

  return (
    <div>
      <UploadPanel
        eventId={event.id}
        target={{ albumId: uploadAlbum || null, folderId: uploadFolder || null }}
        targetLabel={uploadLabel}
        disabled={event.state !== 'active'}
      />
      <div className="mb-5 grid gap-3 sm:grid-cols-2 lg:max-w-xl">
        <SelectField
          label="Upload into"
          value={uploadAlbum}
          onChange={(e) => {
            setUploadAlbum(e.target.value)
            setUploadFolder('')
          }}
        >
          <option value="">Unfiled</option>
          {albums.data?.map((a) => (
            <option key={a.id} value={a.id}>
              {a.title}
            </option>
          ))}
        </SelectField>
        {uploadAlbum && (
          <SelectField label="Folder" value={uploadFolder} onChange={(e) => setUploadFolder(e.target.value)}>
            <option value="">Album root</option>
            {folderOptions.map(({ folder, depth }) => (
              <option key={folder.id} value={folder.id}>
                {'\u00A0\u00A0'.repeat(depth)}
                {folder.name}
              </option>
            ))}
          </SelectField>
        )}
      </div>

      <div className="mb-4 flex flex-wrap items-end justify-between gap-3 border-t border-line pt-5">
        <div className="min-w-48">
          <SelectField
            label="Show"
            value={albumFilter}
            onChange={(e) => {
              setAlbumFilter(e.target.value)
              setSelected(new Set())
            }}
          >
            <option value="">All photos</option>
            {albums.data?.map((a) => (
              <option key={a.id} value={a.id}>
                {a.title} ({a.asset_count})
              </option>
            ))}
          </SelectField>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <Button variant="secondary" size="sm" onClick={() => setDownloading(true)} disabled={total === 0}>
            Download…
          </Button>
          <p className="text-sm text-muted" role="status" aria-live="polite">
            {total} photo{total === 1 ? '' : 's'}
            {nProcessing > 0 && ` · ${nProcessing} being prepared`}
            {nProblem > 0 && ` · ${nProblem} with problems`}
            {event.face_search_enabled &&
              processing.data &&
              ` · ${processing.data.faces_indexed} faces indexed`}
          </p>
        </div>
      </div>

      {selected.size > 0 && (
        <div
          role="region"
          aria-label="Selected photos"
          className="sticky top-16 z-20 mb-4 flex flex-wrap items-center gap-2 rounded-xl border border-line-strong bg-surface px-4 py-3 shadow-md"
        >
          <p className="mr-auto text-sm font-medium">{selected.size} selected</p>
          <Button size="sm" variant="secondary" onClick={() => hide(ids, true)}>
            Hide from guests
          </Button>
          <Button size="sm" variant="secondary" onClick={() => hide(ids, false)}>
            Show to guests
          </Button>
          <Button size="sm" variant="secondary" onClick={() => setMoving(ids)}>
            Move…
          </Button>
          {event.face_search_enabled && (
            <>
              <Button size="sm" variant="secondary" onClick={() => matchFaces(ids, true)}>
                Don’t match faces
              </Button>
              <Button size="sm" variant="secondary" onClick={() => matchFaces(ids, false)}>
                Match faces again
              </Button>
            </>
          )}
          <Button size="sm" variant="danger" onClick={() => setDeleting(ids)}>
            Move to trash…
          </Button>
          <Button size="sm" variant="ghost" onClick={() => setSelected(new Set())}>
            Clear
          </Button>
        </div>
      )}

      {q.isPending && <PageSpinner label="Loading photos" />}
      {q.error && <Alert>{q.error.message}</Alert>}
      {!q.isPending && items.length === 0 && (
        <EmptyState title={albumFilter ? 'No photos in this album' : 'No photos yet'}>
          {albumFilter
            ? 'Upload into this album above, or move photos here.'
            : 'Drop your event photos above. Guests only see them once you share a link.'}
        </EmptyState>
      )}
      {items.length > 0 && (
        <PhotoGrid<Asset>
          label="Event photos"
          items={items}
          getKey={(a) => a.id}
          onNearEnd={onNearEnd}
          renderTile={(a, i) => (
            <PhotoTile
              asset={a}
              index={i}
              selected={selected.has(a.id)}
              selecting={selected.size > 0}
              showFaces={event.face_search_enabled}
              onToggle={() => toggle(a.id)}
              onOpen={() => setViewer(viewable.findIndex((v) => v.id === a.id))}
            />
          )}
        />
      )}
      {q.isFetchingNextPage && <PageSpinner label="Loading more photos" />}

      <Lightbox
        items={lightboxItems}
        index={viewer !== null && viewable[viewer] ? viewer : null}
        onIndexChange={setViewer}
        onClose={() => setViewer(null)}
        actions={() =>
          current && (
            <>
              <Button size="sm" variant="secondary" onClick={() => hide([current.id], !current.hidden)}>
                {current.hidden ? 'Show to guests' : 'Hide from guests'}
              </Button>
              <Button size="sm" variant="secondary" onClick={() => setMoving([current.id])}>
                Move…
              </Button>
              {event.face_search_enabled && (
                <Button
                  size="sm"
                  variant="secondary"
                  onClick={() => matchFaces([current.id], !current.faces_excluded)}
                >
                  {current.faces_excluded ? 'Match faces again' : 'Don’t match faces'}
                </Button>
              )}
              <Button size="sm" variant="danger" onClick={() => setDeleting([current.id])}>
                Move to trash…
              </Button>
            </>
          )
        }
      />

      <EventDownloadDialog
        open={downloading}
        eventId={event.id}
        albumId={albumFilter}
        albumTitle={albumFilter ? albumTitle(albumFilter) : undefined}
        onClose={() => setDownloading(false)}
      />
      <MoveDialog
        open={moving !== null}
        eventId={event.id}
        count={moving?.length ?? 0}
        busy={bulk.isPending}
        error={bulk.error?.message}
        onClose={() => setMoving(null)}
        onMove={(albumId, folderId) =>
          bulk.mutate({
            ids: moving ?? [],
            verb: 'Moved',
            run: (id) => assetsApi.patch(id, { album_id: albumId, folder_id: folderId }),
          })
        }
      />
      <ConfirmDialog
        open={deleting !== null}
        title={`Move ${deleting?.length ?? 0} photo${deleting?.length === 1 ? '' : 's'} to the trash?`}
        confirmLabel="Move to trash"
        busy={bulk.isPending}
        error={bulk.error?.message}
        onClose={() => setDeleting(null)}
        onConfirm={() => {
          bulk.mutate({ ids: deleting ?? [], verb: 'Moved to the trash:', run: (id) => assetsApi.trash(id) })
          setViewer(null)
        }}
      >
        <p>
          {deleting?.length === 1 ? 'This photo disappears' : 'These photos disappear'} for guests, from download
          ZIPs and from face matching straight away. Nothing is erased yet: open the Trash tab to put{' '}
          {deleting?.length === 1 ? 'it' : 'them'} back, or to delete for good.
        </p>
      </ConfirmDialog>
    </div>
  )
}
