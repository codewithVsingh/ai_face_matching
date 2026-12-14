import { useCallback, useMemo, useState } from 'react'
import { Alert, EmptyState, PageSpinner } from '../../components/ui'
import { GuestDownloads } from '../../features/exports/GuestDownloads'
import { cn } from '../../lib/format'
import { useGuestSession } from '../../lib/session'
import { GuestPhotos } from './GuestPhotos'
import { useGuestAlbums, useGuestAssets } from './hooks'

export default function GuestGallery() {
  const session = useGuestSession().data
  const albums = useGuestAlbums()
  const [albumId, setAlbumId] = useState<string | undefined>(undefined)
  const q = useGuestAssets(albumId)
  const items = useMemo(() => q.data?.pages.flatMap((p) => p.items) ?? [], [q.data])
  const total = q.data?.pages[0]?.total ?? 0
  const onNearEnd = useCallback(() => {
    if (q.hasNextPage && !q.isFetchingNextPage) void q.fetchNextPage()
  }, [q])
  const showAlbums = !session?.album_id && (albums.data?.length ?? 0) > 1

  return (
    <div>
      {session?.face_search.available && (
        <div className="mb-5 rounded-xl bg-brand-50 px-4 py-3 text-[15px]">
          <strong>Looking for yourself?</strong> Use <em>Find my photos</em> above to match a selfie against this event’s photos.
        </div>
      )}
      {showAlbums && (
        <div role="group" aria-label="Filter by album" className="mb-4 flex flex-wrap gap-2">
          {[{ id: undefined, title: 'Everything' }, ...(albums.data ?? [])].map((a) => (
            <button
              key={a.id ?? 'all'}
              type="button"
              aria-pressed={albumId === a.id}
              onClick={() => setAlbumId(a.id)}
              className={cn('rounded-full border px-3.5 py-1.5 text-sm', albumId === a.id ? 'border-ink bg-ink text-white' : 'border-line-strong bg-surface hover:bg-paper')}
            >
              {a.title}
            </button>
          ))}
        </div>
      )}
      <p className="mb-3 text-sm text-muted" role="status" aria-live="polite">
        {q.isSuccess && `${total} photo${total === 1 ? '' : 's'}`}
      </p>
      <GuestDownloads scope="all" albumId={albumId} count={total} label={albumId ? `Download this album (${total}) as ZIP` : `Download all ${total} as ZIP`} />
      {q.isPending && <PageSpinner label="Loading photos" />}
      {q.error && <Alert>{q.error.message}</Alert>}
      {q.isSuccess && items.length === 0 && <EmptyState title="No photos here yet">The photographer hasn’t published photos to this link yet. Check back soon.</EmptyState>}
      {items.length > 0 && <GuestPhotos items={items} label="Event photos" onNearEnd={onNearEnd} />}
      {q.isFetchingNextPage && <PageSpinner label="Loading more photos" />}
    </div>
  )
}
