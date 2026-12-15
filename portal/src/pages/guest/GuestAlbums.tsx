import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router'
import type { GuestFolder } from '../../api/types'
import { Alert, EmptyState, Icon, PageSpinner } from '../../components/ui'
import { GuestDownloads } from '../../features/exports/GuestDownloads'
import { cn } from '../../lib/format'
import { useGuestSession } from '../../lib/session'
import { BackLink, GuestPhotos, type GuestLayoutMode } from './GuestPhotos'
import { useGuestAssets, useGuestTree } from './hooks'

const plural = (n: number) => `${n} photo${n === 1 ? '' : 's'}`

function Card({ to, title, count, cover }: { to: string; title: string; count: number; cover: string | null }) {
  return (
    <Link to={to} className={cn('guest-card', !cover && 'guest-card-plain')}>
      {cover && <img src={cover} alt="" loading="lazy" />}
      <span className="guest-card-label" style={cover ? undefined : { background: 'none' }}>
        <span className="guest-serif block text-lg leading-tight">{title}</span>
        <span className="text-xs opacity-90">{plural(count)}</span>
      </span>
    </Link>
  )
}

/** Albums and their folders: counts and covers are computed from what this guest may see. */
export default function GuestAlbums() {
  const { albumId } = useParams()
  return albumId ? <AlbumView albumId={albumId} /> : <Collections />
}

function Collections() {
  const s = useGuestSession().data
  const tree = useGuestTree()
  if (tree.isPending) return <PageSpinner label="Loading albums" />
  if (tree.error) return <div className="guest-page"><Alert>{tree.error.message}</Alert></div>
  const t = tree.data!
  const total = t.albums.reduce((n, a) => n + a.photo_count, 0) + t.unfiled_count
  return (
    <div className="guest-page">
      <h1 className="guest-serif text-3xl">Albums</h1>
      {total === 0 ? (
        <div className="mt-6">
          <EmptyState title="No photos here yet">The photographer hasn’t published photos to this link yet. Check back soon.</EmptyState>
        </div>
      ) : (
        <ul className="mt-5 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {!s?.album_id && (t.albums.length !== 1 || t.unfiled_count > 0) && (
            <li>
              <Card to="/guest/albums/all" title="All photos" count={total} cover={s?.event.cover_url ?? t.albums[0]?.cover_url ?? null} />
            </li>
          )}
          {t.albums.map((a) => (
            <li key={a.id}>
              <Card to={`/guest/albums/${a.id}`} title={a.title} count={a.photo_count} cover={a.cover_url} />
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

function AlbumView({ albumId }: { albumId: string }) {
  const tree = useGuestTree()
  const [params, setParams] = useSearchParams()
  const folderId = params.get('folder') ?? undefined
  const isAll = albumId === 'all'
  const [layout, setLayout] = useState<GuestLayoutMode>(() => (localStorage.getItem('guest-layout') === 'masonry' ? 'masonry' : 'grid'))
  useEffect(() => localStorage.setItem('guest-layout', layout), [layout])

  const q = useGuestAssets(isAll ? undefined : albumId, isAll ? undefined : folderId)
  const items = useMemo(() => q.data?.pages.flatMap((p) => p.items) ?? [], [q.data])
  const total = q.data?.pages[0]?.total ?? 0
  const onNearEnd = useCallback(() => {
    if (q.hasNextPage && !q.isFetchingNextPage) void q.fetchNextPage()
  }, [q])

  const t = tree.data
  const album = t?.albums.find((a) => a.id === albumId)
  const folders = (t?.folders ?? []).filter((f) => f.album_id === albumId)
  const byId = new Map(folders.map((f) => [f.id, f]))
  const current = folderId ? byId.get(folderId) : undefined
  const crumbs: GuestFolder[] = []
  for (let f = current; f; f = f.parent_id ? byId.get(f.parent_id) : undefined) crumbs.unshift(f)
  const children = folders.filter((f) => (f.parent_id ?? null) === (current?.id ?? null))
  const title = isAll ? 'All photos' : (album?.title ?? 'Album')

  if (tree.isPending) return <PageSpinner label="Loading album" />
  if (!isAll && !album)
    return (
      <div className="guest-page">
        <EmptyState title="This album isn’t available" action={<Link to="/guest/albums" className="underline">Back to albums</Link>}>
          It may have been removed or isn’t part of your link.
        </EmptyState>
      </div>
    )
  const go = (id?: string) => setParams(id ? { folder: id } : {})

  return (
    <div className="guest-page">
      <BackLink to="/guest/albums">All albums</BackLink>
      <nav aria-label="Breadcrumb" className="mt-2 flex flex-wrap items-center gap-1 text-sm text-muted">
        <button type="button" className="min-h-9 underline" onClick={() => go()} aria-current={current ? undefined : 'page'}>
          {title}
        </button>
        {crumbs.map((c, i) => (
          <span key={c.id} className="inline-flex items-center gap-1">
            <span aria-hidden="true">/</span>
            <button type="button" className="min-h-9 underline" aria-current={i === crumbs.length - 1 ? 'page' : undefined} onClick={() => go(c.id)}>
              {c.name}
            </button>
          </span>
        ))}
      </nav>
      <div className="mt-1 flex flex-wrap items-end justify-between gap-3">
        <h1 className="guest-serif text-3xl">{current?.name ?? title}</h1>
        <div role="group" aria-label="Photo layout" className="flex gap-1">
          {(['grid', 'masonry'] as const).map((m) => (
            <button
              key={m}
              type="button"
              aria-pressed={layout === m}
              aria-label={m === 'grid' ? 'Grid layout' : 'Masonry layout'}
              onClick={() => setLayout(m)}
              className={cn('grid size-11 place-items-center rounded-lg border', layout === m ? 'border-ink bg-ink text-white' : 'border-line-strong bg-surface')}
            >
              <Icon name={m === 'grid' ? 'grid' : 'masonry'} className="size-5" />
            </button>
          ))}
        </div>
      </div>
      <p className="mt-1 text-sm text-muted" role="status" aria-live="polite">
        {q.isSuccess && plural(total)}
      </p>

      {children.length > 0 && (
        <ul aria-label="Folders" className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {children.map((f) => (
            <li key={f.id}>
              <button type="button" className="guest-card w-full" onClick={() => go(f.id)}>
                {f.cover_url && <img src={f.cover_url} alt="" loading="lazy" />}
                <span className="guest-card-label">
                  <span className="guest-serif block text-base leading-tight">{f.name}</span>
                  <span className="text-xs opacity-90">{plural(f.photo_count)}</span>
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}

      <div className="mt-4">
        {!folderId && <GuestDownloads scope="all" albumId={isAll ? undefined : albumId} count={total} label={isAll ? `Download all ${total} as ZIP` : `Download this album (${total}) as ZIP`} list={false} />}
        {q.isPending && <PageSpinner label="Loading photos" />}
        {q.error && <Alert>{q.error.message}</Alert>}
        {q.isSuccess && items.length === 0 && <EmptyState title="No photos here yet">Nothing has been published to this part of the event yet.</EmptyState>}
        {items.length > 0 && <GuestPhotos items={items} label={title} onNearEnd={onNearEnd} layout={layout} />}
        {q.isFetchingNextPage && <PageSpinner label="Loading more photos" />}
      </div>
    </div>
  )
}
