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
import { useToggleFavorite } from './hooks'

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
export function GuestPhotos({ items, label, onNearEnd, layout = 'grid', selectable = true, tile }: Props) {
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
      <div role="list" aria-label={label} className={LAYOUT_CLASS[layout]} style={tileStyle}>
        {items.map((a, i) => {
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
                  <span aria-hidden="true">{a.favorite ? '♥' : '♡'}</span>
                </button>
              )}
            </div>
          )
        })}
      </div>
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
