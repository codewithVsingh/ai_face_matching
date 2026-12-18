import { useCallback, useEffect, useRef, useState } from 'react'
import type { PointerEvent as RPointerEvent } from 'react'
import type { GuestAsset } from '../../api/types'
import { Icon } from '../../components/ui/Icon'
import { canShareFiles, DownloadError, fetchPhoto, saveBlob, sharePhoto } from './download'
import { toggledChoice } from '../proofing/guestHooks'
import { useDownloadPin } from './DownloadPin'
import { ProofViewerBar } from '../proofing/ProofControls'
import type { ProofApi } from '../proofing/ProofControls'

type Props = {
  items: GuestAsset[]
  index: number | null
  onIndexChange: (i: number) => void
  onClose: () => void
  onNearEnd?: () => void
  onFavorite: (a: GuestAsset) => void
  /** event name, used as the title when sharing */
  title: string
  /** "ask the studio to remove this photo" (hidden when absent, e.g. in a photographer's preview) */
  onAskRemoval?: (a: GuestAsset) => void
  /** seconds per photo; absent = the photographer switched the slideshow off */
  slideshowSeconds?: number | null
  /** false hides the Share button (it does not, and cannot, stop a screenshot) */
  allowSharing?: boolean
  /** a client's proofing: choice buttons, a note and the S / M / X / F keys replace the favourite heart */
  proof?: ProofApi
}

const MIN = 1
const MAX = 5

/**
 * Full-screen photo viewer for guests: swipe, arrows, pinch / wheel / double-tap zoom, fit,
 * fullscreen, favourite, download (with progress) and share. It only ever shows what the guest API
 * returned: no file names, no metadata, and "download" appears only when the link allows it.
 */
export function GuestViewer({ items, index, onIndexChange, onClose, onNearEnd, onFavorite, title, onAskRemoval, slideshowSeconds, allowSharing = true, proof }: Props) {
  const ref = useRef<HTMLDialogElement>(null)
  const open = index !== null && items[index] !== undefined
  const item = index !== null ? items[index] : undefined
  const [zoom, setZoom] = useState(1)
  const [pan, setPan] = useState({ x: 0, y: 0 })
  const [busy, setBusy] = useState<null | { label: string; fraction: number | null }>(null)
  const [error, setError] = useState<string | null>(null)
  const [playing, setPlaying] = useState(false)
  const [visibleTick, setVisibleTick] = useState(0)
  const pointers = useRef(new Map<number, { x: number; y: number }>())
  const gesture = useRef<{ x: number; y: number; zoom: number; dist: number; moved: boolean }>({ x: 0, y: 0, zoom: 1, dist: 0, moved: false })

  useEffect(() => {
    const d = ref.current
    if (!d) return
    if (open && !d.open) d.showModal()
    if (!open && d.open) d.close()
  }, [open])

  useEffect(() => {
    setZoom(1)
    setPan({ x: 0, y: 0 })
    setError(null)
    setBusy(null)
  }, [item?.id])

  // a slideshow never outlives the viewer, and any hand on the photo (a swipe, a key, a zoom) stops it
  useEffect(() => {
    if (!open) setPlaying(false)
  }, [open])
  useEffect(() => {
    const onVisible = () => !document.hidden && setVisibleTick((n) => n + 1)
    document.addEventListener('visibilitychange', onVisible)
    return () => document.removeEventListener('visibilitychange', onVisible)
  }, [])

  const go = useCallback(
    (delta: number) => {
      if (index === null) return
      setPlaying(false)
      const next = index + delta
      if (next >= 0 && next < items.length) onIndexChange(next)
    },
    [index, items.length, onIndexChange],
  )

  const stepping = playing && !!slideshowSeconds && zoom === 1 && !busy
  useEffect(() => {
    if (!stepping || index === null || document.hidden) return
    const t = window.setTimeout(() => onIndexChange(index + 1 < items.length ? index + 1 : 0), (slideshowSeconds ?? 5) * 1000)
    return () => window.clearTimeout(t)
  }, [stepping, index, items.length, slideshowSeconds, onIndexChange, visibleTick])

  useEffect(() => {
    if (index !== null && onNearEnd && index >= items.length - 6) onNearEnd()
  }, [index, items.length, onNearEnd])

  const setZ = useCallback((z: number) => {
    const c = Math.min(MAX, Math.max(MIN, z))
    if (c !== 1) setPlaying(false)
    setZoom(c)
    if (c === 1) setPan({ x: 0, y: 0 })
  }, [])

  const toggleFullscreen = async () => {
    const d = ref.current
    if (!d) return
    try {
      if (document.fullscreenElement) await document.exitFullscreen()
      else await d.requestFullscreen?.()
    } catch {
      /* fullscreen is a nicety: ignore refusals */
    }
  }

  useEffect(() => {
    if (!open) return
    const onKey = (e: KeyboardEvent) => {
      if (e.metaKey || e.ctrlKey || e.altKey) return
      if (document.querySelectorAll('dialog[open]').length > 1) return
      // typing a note must not zoom, page or mark the photo
      if (e.target instanceof HTMLElement && e.target.closest('input, textarea, select, [contenteditable]')) return
      const current = index !== null ? items[index] : undefined
      if (proof && current && !proof.locked) {
        const k = e.key.toLowerCase()
        const mark = proof.markOf(current.id)
        if (k === 's' || k === 'm' || k === 'x') {
          proof.onMark(current.id, { choice: toggledChoice(mark, k === 's' ? 'selected' : k === 'm' ? 'maybe' : 'rejected') })
          return
        }
        if (k === 'f') {
          proof.onMark(current.id, { favorite: !mark?.favorite })
          return
        }
      }
      if (e.key === 'ArrowRight') go(1)
      else if (e.key === 'ArrowLeft') go(-1)
      else if (e.key === '+' || e.key === '=') setZ(zoom * 1.4)
      else if (e.key === '-') setZ(zoom / 1.4)
      else if (e.key === '0') setZ(1)
      else if (e.key.toLowerCase() === 'f' && !proof) void toggleFullscreen()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open, go, setZ, zoom, proof, index, items])

  // warm the neighbours so paging feels instant
  useEffect(() => {
    if (index === null) return
    for (const j of [index - 1, index + 1]) if (items[j]) new Image().src = items[j].preview_url
  }, [index, items])

  // ---- touch / mouse gestures on the stage ----
  const dist = () => {
    const [a, b] = [...pointers.current.values()]
    return a && b ? Math.hypot(a.x - b.x, a.y - b.y) : 0
  }
  // the arrows sit inside the stage: pointer capture would steal their clicks, so gestures ignore them
  const onButton = (e: RPointerEvent<HTMLDivElement>) => (e.target as HTMLElement).closest('button') !== null
  const onPointerDown = (e: RPointerEvent<HTMLDivElement>) => {
    if (onButton(e)) return
    setPlaying(false)
    e.currentTarget.setPointerCapture?.(e.pointerId)
    pointers.current.set(e.pointerId, { x: e.clientX, y: e.clientY })
    gesture.current = { x: e.clientX, y: e.clientY, zoom, dist: dist(), moved: false }
  }
  const onPointerMove = (e: RPointerEvent<HTMLDivElement>) => {
    const p = pointers.current.get(e.pointerId)
    if (!p) return
    const dx = e.clientX - p.x
    const dy = e.clientY - p.y
    pointers.current.set(e.pointerId, { x: e.clientX, y: e.clientY })
    if (pointers.current.size === 2) {
      const d = dist()
      if (gesture.current.dist > 0) setZ(gesture.current.zoom * (d / gesture.current.dist))
      gesture.current.moved = true
    } else if (zoom > 1) {
      setPan((v) => ({ x: v.x + dx, y: v.y + dy }))
      gesture.current.moved = true
    }
  }
  const onPointerUp = (e: RPointerEvent<HTMLDivElement>) => {
    if (!pointers.current.has(e.pointerId)) return
    const start = gesture.current
    pointers.current.delete(e.pointerId)
    if (pointers.current.size > 0 || zoom > 1 || start.moved) return
    const dx = e.clientX - start.x
    const dy = e.clientY - start.y
    if (Math.abs(dx) > 60 && Math.abs(dx) > Math.abs(dy) * 1.5) go(dx < 0 ? 1 : -1)
  }

  const pin = useDownloadPin()
  const download = (share: boolean) => pin.guard(() => void runDownload(share))
  const runDownload = async (share: boolean) => {
    if (!item?.download_url) return
    setError(null)
    setBusy({ label: share ? 'Preparing' : 'Downloading', fraction: 0 })
    try {
      const { blob, name } = await fetchPhoto(item.download_url, (f) => setBusy({ label: share ? 'Preparing' : 'Downloading', fraction: f }))
      if (share) {
        const r = await sharePhoto(blob, name, title)
        if (r === 'unsupported') saveBlob(blob, name) // no share sheet here: fall back to a normal download
      } else saveBlob(blob, name)
    } catch (e) {
      setError(e instanceof DownloadError ? e.message : 'The download didn’t work. Try again.')
    } finally {
      setBusy(null)
    }
  }

  return (
    <dialog ref={ref} aria-label="Photo viewer" data-guest-viewer onClose={onClose} className="guest-viewer">
      {pin.dialog}
      {item && index !== null && (
        <div className="flex h-full flex-col">
          <div className="flex flex-wrap items-center justify-between gap-2 px-3 py-1.5">
            <p className="whitespace-nowrap text-xs font-medium text-white/80" aria-live="polite">
              {index + 1} / {items.length}
            </p>
            <div className="flex flex-wrap items-center gap-1.5">
              <button type="button" className="guest-viewer-btn" aria-label="Zoom out" onClick={() => setZ(zoom / 1.4)}>
                −
              </button>
              <button type="button" className="guest-viewer-btn" onClick={() => setZ(1)} aria-label="Fit to screen">
                Fit
              </button>
              <button type="button" className="guest-viewer-btn" aria-label="Zoom in" onClick={() => setZ(zoom * 1.4)}>
                +
              </button>
              {slideshowSeconds && items.length > 1 && (
                <button type="button" className="guest-viewer-btn" aria-pressed={playing} onClick={() => setPlaying((p) => !p)}>
                  <span aria-hidden="true">{playing ? '❚❚' : '▶'}</span> {playing ? 'Pause' : 'Slideshow'}
                </button>
              )}
              <button type="button" className="guest-viewer-btn" aria-label="Full screen" onClick={() => void toggleFullscreen()}>
                <Icon name="expand" className="size-4" />
              </button>
              <button type="button" className="guest-viewer-btn" onClick={onClose} aria-label="Close viewer">
                <Icon name="close" className="size-4" />
              </button>
            </div>
          </div>
          <div
            className="guest-viewer-stage"
            onPointerDown={onPointerDown}
            onPointerMove={onPointerMove}
            onPointerUp={onPointerUp}
            onPointerCancel={onPointerUp}
            onDoubleClick={() => setZ(zoom > 1 ? 1 : 2.5)}
            onWheel={(e) => setZ(zoom * (e.deltaY < 0 ? 1.12 : 1 / 1.12))}
          >
            <span className="sr-only" role="status">
              {playing ? 'Slideshow playing' : ''}
            </span>
            <img
              key={item.id}
              src={item.preview_url}
              alt={`Photo ${index + 1} of ${items.length}`}
              className={playing ? 'is-slide' : undefined}
              draggable={false}
              style={{ transform: `translate(${pan.x}px, ${pan.y}px) scale(${zoom})`, cursor: zoom > 1 ? 'grab' : 'zoom-in' }}
            />
            <button type="button" className="guest-viewer-nav" style={{ left: 8 }} aria-label="Previous photo" disabled={index === 0} onClick={() => go(-1)}>
              ‹
            </button>
            <button type="button" className="guest-viewer-nav" style={{ right: 8 }} aria-label="Next photo" disabled={index === items.length - 1} onClick={() => go(1)}>
              ›
            </button>
          </div>
          <div className="flex flex-wrap items-center justify-center gap-3 px-3 py-1.5" style={{ paddingBottom: 'max(0.45rem, env(safe-area-inset-bottom))' }}>
            {proof ? (
              <ProofViewerBar assetId={item.id} proof={proof} />
            ) : (
              <button type="button" className="guest-viewer-btn" aria-pressed={item.favorite} onClick={() => onFavorite(item)}>
                <svg
                  aria-hidden="true"
                  viewBox="0 0 24 24"
                  className="size-4 shrink-0 transition-transform duration-150"
                  fill={item.favorite ? 'currentColor' : 'none'}
                  stroke="currentColor"
                  strokeWidth={2}
                  strokeLinecap="round"
                  strokeLinejoin="round"
                >
                  <path d="M12 20.5s-7-4.35-9.2-8.4C1.2 9.1 2.7 5.5 6.3 5.1c2.1-.2 3.8.9 5.7 2.9 1.9-2 3.6-3.1 5.7-2.9 3.6.4 5.1 4 3.5 7-2.2 4.05-9.2 8.4-9.2 8.4z" />
                </svg>
                <span>{item.favorite ? 'Favourite' : 'Add to favourites'}</span>
              </button>
            )}
            {item.download_url && (
              <button type="button" className="guest-viewer-btn" disabled={!!busy} onClick={() => void download(false)}>
                <Icon name="download" className="size-5" />
                {busy && !busy.label.startsWith('Prep') ? `${busy.label}${busy.fraction !== null ? ` ${Math.round(busy.fraction * 100)}%` : '…'}` : 'Download'}
              </button>
            )}
            {item.download_url && allowSharing && canShareFiles() && (
              <button type="button" className="guest-viewer-btn" disabled={!!busy} onClick={() => void download(true)}>
                <Icon name="share" className="size-5" />
                {busy?.label === 'Preparing' ? 'Preparing…' : 'Share'}
              </button>
            )}
          </div>
          {onAskRemoval && (
            <p className="pb-1.5 text-center leading-none">
              <button type="button" className="text-[11px] text-white/55 underline underline-offset-2 hover:text-white/85" onClick={() => onAskRemoval(item)}>
                Ask the studio to remove this photo
              </button>
            </p>
          )}
          {error && (
            <p role="alert" className="mx-3 mb-3 rounded-lg bg-white/10 px-3 py-2 text-center text-sm">
              {error}
            </p>
          )}
        </div>
      )}
    </dialog>
  )
}
