import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useEffect, useMemo, useRef, useState } from 'react'
import { Link } from 'react-router'
import { guestExports } from '../../api/guest'
import { ApiError } from '../../api/http'
import type { GuestAsset, PhotoLayoutId } from '../../api/types'
import { Button, useToast } from '../../components/ui'
import { DownloadError, fetchPhoto, saveBlob } from '../../features/guest/download'
import { LAYOUT_CLASS, useGalleryLook } from '../../features/gallery/layouts'
import { GuestViewer } from '../../features/guest/GuestViewer'
import { RemovalDialog } from '../../features/guest/RemovalDialog'
import { cn } from '../../lib/format'
import { useGuestSession } from '../../lib/session'
import { useGuestTree, useToggleFavorite } from './hooks'

export type GuestLayoutMode = PhotoLayoutId
type Props = {
  items: GuestAsset[]
  label: string
  onNearEnd?: () => void
  layout?: GuestLayoutMode
  /** allow ticking photos to download them (only offered when the link allows downloads) */
  selectable?: boolean
  tile?: number
}

/** Photo grid or masonry with lazy thumbnails, incremental loading, selection and the viewer. */
export function GuestPhotos({ items: given, label, onNearEnd, layout = 'grid', selectable = true, tile }: Props) {
  const session = useGuestSession().data
  const look = useGalleryLook()
  const [open, setOpen] = useState<number | null>(null)
  const [removalFor, setRemovalFor] = useState<string | null>(null)
  const [selecting, setSelecting] = useState(false)
  const [picked, setPicked] = useState<Set<string>>(new Set())
  const fav = useToggleFavorite()
  const toast = useToast()
  const qc = useQueryClient()
  const sentinel = useRef<HTMLDivElement>(null)
  const canSelect = selectable && !!session?.can_download
  // "sessions": photos sit under a heading for their album, in the album order the photographer set
  const tree = useGuestTree().data
  const sections = useMemo(() => (layout === 'sessions' ? sessionSections(given, tree?.albums ?? []) : null), [layout, given, tree])
  const items = useMemo(() => (sections ? sections.flatMap((s) => s.items) : given), [sections, given])

  // load the next page shortly before the end is reached
  useEffect(() => {
    const el = sentinel.current
    if (!el || !onNearEnd || typeof IntersectionObserver === 'undefined') return
    const io = new IntersectionObserver((e) => e[0]?.isIntersecting && onNearEnd(), { rootMargin: '800px' })
    io.observe(el)
    return () => io.disconnect()
  }, [onNearEnd, items.length])

  // a photo that left the list (hidden meanwhile) cannot stay ticked
  const ids = useMemo(() => new Set(items.map((a) => a.id)), [items])
  useEffect(() => {
    setPicked((p) => {
      const next = new Set([...p].filter((id) => ids.has(id)))
      return next.size === p.size ? p : next
    })
  }, [ids])

  const toggle = (id: string) =>
    setPicked((p) => {
      const n = new Set(p)
      if (n.has(id)) n.delete(id)
      else n.add(id)
      return n
    })

  const downloadSelected = useMutation({
    mutationFn: async () => {
      const chosen = [...picked]
      if (chosen.length === 1) {
        const a = items.find((x) => x.id === chosen[0])
        if (a?.download_url) {
          const { blob, name } = await fetchPhoto(a.download_url)
          saveBlob(blob, name)
          return 'single' as const
        }
      }
      await guestExports.create('selected', undefined, chosen)
      return 'zip' as const
    },
    onSuccess: (kind) => {
      setPicked(new Set())
      setSelecting(false)
      if (kind === 'zip') {
        qc.invalidateQueries({ queryKey: ['guest', 'exports'] })
        toast.show('Your ZIP is being prepared. You’ll find it under Downloads.', 'success')
      }
    },
    onError: (e) => toast.show(e instanceof DownloadError || e instanceof ApiError ? e.message : 'The download didn’t work. Try again.', 'error'),
  })

  const tileStyle = tile ? ({ ['--tile' as string]: `${tile}px` } as React.CSSProperties) : undefined
  const current = open !== null ? items[open] : undefined
  const title = session?.event.name ?? 'Photo'

  return (
    <>
      {canSelect && items.length > 0 && (
        <div className="mb-3 flex justify-end">
          <Button
            variant="secondary"
            size="sm"
            aria-pressed={selecting}
            onClick={() => {
              setSelecting((s) => !s)
              setPicked(new Set())
            }}
          >
            {selecting ? 'Cancel selection' : 'Select photos'}
          </Button>
        </div>
      )}
      {(sections ?? [{ id: 'all', title: null, items, start: 0 }]).map((sec) => (
      <section key={sec.id} aria-label={sec.title ?? undefined} className={sec.title ? 'guest-session' : undefined}>
        {sec.title && (
          <h2 className="guest-session-title guest-serif" id={`session-${sec.id}`}>
            {sec.title} <span className="text-sm font-normal text-muted">({sec.items.length})</span>
          </h2>
        )}
      <div role="list" aria-label={sec.title ?? label} className={LAYOUT_CLASS[layout]} style={tileStyle}>
        {sec.items.map((a, j) => {
          const i = sec.start + j
          const ratio = a.width && a.height ? `${a.width} / ${a.height}` : undefined
          const chosen = picked.has(a.id)
          return (
            <div key={a.id} role="listitem" className={cn('guest-tile', chosen && 'is-selected')} style={layout === 'masonry' && ratio ? { aspectRatio: ratio } : undefined}>
              <button
                type="button"
                className="guest-open"
                onClick={() => (selecting ? toggle(a.id) : setOpen(i))}
                aria-label={selecting ? `${chosen ? 'Deselect' : 'Select'} photo ${i + 1}` : `Open photo ${i + 1}${a.favorite ? ', favourite' : ''}`}
              >
                <img src={a.thumb_url} alt="" loading="lazy" decoding="async" width={a.width ?? undefined} height={a.height ?? undefined} />
              </button>
              {selecting ? (
                <span className="guest-check" aria-hidden="true" data-on={chosen}>
                  {chosen ? '✓' : ''}
                </span>
              ) : (
                <button
                  type="button"
                  className="guest-heart"
                  onClick={() => fav.mutate({ id: a.id, on: !a.favorite })}
                  aria-pressed={a.favorite}
                  aria-label={a.favorite ? `Remove photo ${i + 1} from favourites` : `Add photo ${i + 1} to favourites`}
                >
                  <svg
                    aria-hidden="true"
                    viewBox="0 0 24 24"
                    className="size-4 transition-transform duration-150"
                    fill={a.favorite ? 'currentColor' : 'none'}
                    stroke="currentColor"
                    strokeWidth={2}
                    strokeLinecap="round"
                    strokeLinejoin="round"
                  >
                    <path d="M12 20.5s-7-4.35-9.2-8.4C1.2 9.1 2.7 5.5 6.3 5.1c2.1-.2 3.8.9 5.7 2.9 1.9-2 3.6-3.1 5.7-2.9 3.6.4 5.1 4 3.5 7-2.2 4.05-9.2 8.4-9.2 8.4z" />
                  </svg>
                </button>
              )}
            </div>
          )
        })}
      </div>
      </section>
      ))}
      <div ref={sentinel} aria-hidden="true" />
      {selecting && (
        <div className="guest-selectbar" role="region" aria-label="Selected photos">
          <span className="text-sm" aria-live="polite">
            {picked.size === 0 ? 'Tap photos to select them' : `${picked.size} selected`}
          </span>
          <span className="flex flex-wrap items-center gap-2">
            <button type="button" className="rounded-full border border-white/40 px-3 py-2 text-sm" onClick={() => setPicked(new Set(items.map((a) => a.id)))}>
              Select all shown
            </button>
            <button
              type="button"
              disabled={picked.size === 0 || downloadSelected.isPending}
              className="rounded-full bg-white px-4 py-2 text-sm font-semibold text-ink disabled:opacity-50"
              onClick={() => downloadSelected.mutate()}
            >
              {downloadSelected.isPending ? 'Preparing…' : `Download ${picked.size || ''}`.trim()}
            </button>
          </span>
        </div>
      )}
      <GuestViewer
        items={items}
        index={open !== null && current ? open : null}
        onIndexChange={setOpen}
        onClose={() => setOpen(null)}
        onNearEnd={onNearEnd}
        onFavorite={(a) => fav.mutate({ id: a.id, on: !a.favorite })}
        title={title}
        onAskRemoval={session?.removal_available ? (a) => setRemovalFor(a.id) : undefined}
        slideshowSeconds={look.slideshow ? look.slideshow_seconds : null}
        allowSharing={look.allow_sharing}
      />
      <RemovalDialog assetId={removalFor} studio={session?.studio.name ?? ''} onClose={() => setRemovalFor(null)} />
    </>
  )
}

export function BackLink({ to, children }: { to: string; children: React.ReactNode }) {
  return (
    <Link to={to} className="inline-flex min-h-11 items-center gap-1 text-sm text-muted hover:text-ink">
      <span aria-hidden="true">←</span> {children}
    </Link>
  )
}

type Section = { id: string; title: string | null; items: GuestAsset[]; start: number }

/**
 * The "sessions" layout: loaded photos split by album, in the album order the photographer set, with
 * photos that are in no album last. One album (or none) needs no headings. Pure so it can be tested.
 */
export function sessionSections(items: GuestAsset[], albums: { id: string; title: string }[]): Section[] {
  const known = new Set(albums.map((a) => a.id))
  const groups = albums.map((a) => ({ id: a.id, title: a.title as string | null, items: items.filter((x) => x.album_id === a.id), start: 0 }))
  groups.push({ id: 'unfiled', title: 'More photos', items: items.filter((x) => !x.album_id || !known.has(x.album_id)), start: 0 })
  const shown = groups.filter((g) => g.items.length > 0)
  let start = 0
  for (const g of shown) {
    g.start = start
    start += g.items.length
  }
  return shown.length <= 1 ? shown.map((g) => ({ ...g, title: null })) : shown
}
