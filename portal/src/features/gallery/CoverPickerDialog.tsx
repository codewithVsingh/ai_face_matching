import { useInfiniteQuery } from '@tanstack/react-query'
import { useEffect, useMemo, useState } from 'react'
import { assets } from '../../api/photographer'
import type { Asset } from '../../api/types'
import { Alert, Button, Dialog, PageSpinner } from '../../components/ui'
import { cn } from '../../lib/format'
import { useAlbums, useFolders } from '../../pages/app/queries'

type Props = {
  open: boolean
  eventId: string
  selectedId: string | null
  /** When set, only shows ready photos inside this album (with an optional folder filter). */
  lockedAlbumId?: string
  /** When set, only shows ready photos that belong to this collection (a collection's cover must be one of its photos). */
  collectionId?: string
  title?: string
  onClose: () => void
  onSelect: (asset: Asset) => void
  onUseAutomatic?: () => void
}

const selectCls = 'select-control h-9 rounded-lg border border-line-strong bg-surface pl-3 pr-8 text-sm'

/**
 * Paginated photo browser for choosing a cover photo from any album (or highlights/unfiled),
 * so photographers are never limited to the first few photos in an event.
 */
export function CoverPickerDialog({
  open,
  eventId,
  selectedId,
  lockedAlbumId,
  collectionId,
  title = 'Choose a cover photo',
  onClose,
  onSelect,
  onUseAutomatic,
}: Props) {
  const [scope, setScope] = useState<string>(lockedAlbumId ?? 'all')
  const [folderId, setFolderId] = useState<string>('')
  const [search, setSearch] = useState('')
  const albums = useAlbums(eventId)
  const folders = useFolders(lockedAlbumId ?? (scope !== 'all' && scope !== 'highlights' && scope !== 'unfiled' ? scope : null))

  useEffect(() => {
    if (!open) return
    setScope(lockedAlbumId ?? 'all')
    setFolderId('')
    setSearch('')
  }, [open, lockedAlbumId])

  const filter = useMemo(() => {
    const f: Parameters<typeof assets.page>[1] = { status: 'ready' }
    if (collectionId) f.collection_id = collectionId
    if (lockedAlbumId) {
      f.album_id = lockedAlbumId
      if (folderId) {
        f.folder_id = folderId
        f.include_subfolders = true
      }
    } else if (scope === 'highlights') {
      f.highlight = true
    } else if (scope === 'unfiled') {
      f.unfiled = true
    } else if (scope !== 'all') {
      f.album_id = scope
      if (folderId) {
        f.folder_id = folderId
        f.include_subfolders = true
      }
    }
    if (search.trim()) f.q = search.trim()
    return f
  }, [lockedAlbumId, collectionId, scope, folderId, search])

  const q = useInfiniteQuery({
    queryKey: ['cover-picker-assets', eventId, filter],
    initialPageParam: 0,
    queryFn: ({ pageParam }) => assets.page(eventId, filter, pageParam, 48),
    getNextPageParam: (last, all) => {
      const loaded = all.reduce((n, p) => n + p.items.length, 0)
      return loaded < last.total ? loaded : undefined
    },
    enabled: open && !!eventId,
  })

  const items = useMemo(
    () => q.data?.pages.flatMap((p) => p.items).filter((a) => a.status === 'ready' && !a.deleted) ?? [],
    [q.data],
  )
  const total = q.data?.pages[0]?.total ?? 0
  const folderList = folders.data ?? []

  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={title}
      size="lg"
      footer={
        <>
          {onUseAutomatic && (
            <Button
              variant="ghost"
              onClick={() => {
                onUseAutomatic()
                onClose()
              }}
            >
              Use automatic
            </Button>
          )}
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        <div className="flex flex-wrap items-center gap-2">
          {!lockedAlbumId && (
            <label className="sr-only" htmlFor="cover-picker-album">
              Filter by album
            </label>
          )}
          {!lockedAlbumId && (
            <select
              id="cover-picker-album"
              aria-label="Filter by album"
              className={selectCls}
              value={scope}
              onChange={(e) => {
                setScope(e.target.value)
                setFolderId('')
              }}
            >
              <option value="all">All photos</option>
              <option value="highlights">Highlights</option>
              {(albums.data ?? []).map((al) => (
                <option key={al.id} value={al.id}>
                  Album: {al.title} ({al.asset_count})
                </option>
              ))}
              <option value="unfiled">Not in an album</option>
            </select>
          )}

          {folderList.length > 0 && (
            <select
              aria-label="Filter by folder"
              className={selectCls}
              value={folderId}
              onChange={(e) => setFolderId(e.target.value)}
            >
              <option value="">All folders</option>
              {folderList.map((fol) => (
                <option key={fol.id} value={fol.id}>
                  {fol.name}
                </option>
              ))}
            </select>
          )}

          <input
            type="search"
            aria-label="Search by filename"
            placeholder="Search filename…"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="h-9 min-w-44 flex-1 rounded-lg border border-line-strong bg-surface px-3 text-sm"
          />
        </div>

        {q.isPending && <PageSpinner label="Loading photos" />}
        {q.error && <Alert>{q.error.message}</Alert>}

        {!q.isPending && !q.error && items.length === 0 && (
          <p className="rounded-xl border border-dashed border-line-strong p-6 text-center text-sm text-muted">
            No ready photos match this filter.
          </p>
        )}

        {items.length > 0 && (
          <>
            <p className="text-xs text-muted">
              Showing {items.length} of {total} ready photo{total === 1 ? '' : 's'}. Click a photo to use it as the cover.
            </p>
            <div className="grid grid-cols-3 gap-2 sm:grid-cols-4 md:grid-cols-6">
              {items.map((a) => {
                const picked = selectedId === a.id
                return (
                  <button
                    key={a.id}
                    type="button"
                    aria-pressed={picked}
                    aria-label={`Select ${a.original_filename} as cover`}
                    onClick={() => {
                      onSelect(a)
                      onClose()
                    }}
                    className={cn(
                      'group relative aspect-square overflow-hidden rounded-lg border-2 bg-line transition',
                      picked ? 'border-brand-600 ring-2 ring-brand-600/30' : 'border-transparent hover:border-brand-600/60',
                    )}
                  >
                    <img src={a.thumb_url} alt="" loading="lazy" className="size-full object-cover" />
                    <span className="sr-only">{a.original_filename}</span>
                  </button>
                )
              })}
            </div>
            {q.hasNextPage && (
              <div className="flex justify-center pt-1">
                <Button size="sm" variant="secondary" loading={q.isFetchingNextPage} onClick={() => void q.fetchNextPage()}>
                  Load more photos
                </Button>
              </div>
            )}
          </>
        )}
      </div>
    </Dialog>
  )
}
