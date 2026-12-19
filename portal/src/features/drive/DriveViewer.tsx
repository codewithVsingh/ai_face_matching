import { useCallback, useEffect, useRef, useState } from 'react'
import type { PointerEvent, WheelEvent } from 'react'
import type { Asset } from '../../api/types'
import { Icon } from '../../components/ui'
import { cn, formatBytes, formatDateTime } from '../../lib/format'

export type ViewerActions = {
  onFavorite: (a: Asset) => void
  onHide: (a: Asset) => void
  onMove: (a: Asset) => void
  onTags: (a: Asset) => void
  onTrash?: (a: Asset) => void
  /** "Set as folder cover" / "Set as album cover", for the folder and album this photo is in */
  coverActions?: (a: Asset) => { label: string; onSelect: () => void }[]
  onSetEventCover?: (a: Asset) => void
  /** "Share this photo": a link that opens only this photo */
  onShare?: (a: Asset) => void
  canShare?: (a: Asset) => boolean
  /** a link to the original file, only when this person may download originals */
  originalHref?: (a: Asset) => string | null
}

type Props = {
  items: Asset[]
  index: number | null
  onIndexChange: (i: number) => void
  onClose: () => void
  onNearEnd?: () => void
  canEdit: boolean
  actions: ViewerActions
}

const MIN = 1
const MAX = 6

/** Full-screen viewer: previous/next, zoom and fit, fullscreen, filmstrip and an info panel (never location data). */
export function DriveViewer({ items, index, onIndexChange, onClose, onNearEnd, canEdit, actions }: Props) {
  const ref = useRef<HTMLDialogElement>(null)
  const stage = useRef<HTMLDivElement>(null)
  const [zoom, setZoom] = useState(1)
  const [pan, setPan] = useState({ x: 0, y: 0 })
  const [info, setInfo] = useState(false)
  const drag = useRef<{ x: number; y: number; px: number; py: number } | null>(null)
  const open = index !== null && items[index] !== undefined
  const item = index !== null ? items[index] : undefined

  useEffect(() => {
    const d = ref.current
    if (!d) return
    if (open && !d.open) d.showModal()
    if (!open && d.open) d.close()
  }, [open])

  // every photo starts fitted
  useEffect(() => {
    setZoom(1)
    setPan({ x: 0, y: 0 })
  }, [item?.id])

  const go = useCallback(
    (delta: number) => {
      if (index === null) return
      const next = index + delta
      if (next >= 0 && next < items.length) onIndexChange(next)
    },
    [index, items.length, onIndexChange],
  )
  const setZ = useCallback((z: number) => {
    const v = Math.min(MAX, Math.max(MIN, z))
    setZoom(v)
    if (v === 1) setPan({ x: 0, y: 0 })
  }, [])

  useEffect(() => {
    if (index !== null && onNearEnd && index >= items.length - 6) onNearEnd()
  }, [index, items.length, onNearEnd])

  useEffect(() => {
    if (!open) return
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement
      if (['INPUT', 'TEXTAREA', 'SELECT'].includes(t.tagName) || e.metaKey || e.ctrlKey || e.altKey) return
      if (document.querySelectorAll('dialog[open]').length > 1) return // a dialog on top of the viewer owns the keys
      if (e.key === 'ArrowRight') go(1)
      else if (e.key === 'ArrowLeft') go(-1)
      else if (e.key === '+' || e.key === '=') setZ(zoom * 1.4)
      else if (e.key === '-') setZ(zoom / 1.4)
      else if (e.key === '0') setZ(1)
      else if (e.key.toLowerCase() === 'f') void toggleFullscreen()
      else if (e.key.toLowerCase() === 'i') setInfo((v) => !v)
      else if (e.key.toLowerCase() === 's' && canEdit && item) actions.onFavorite(item)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open, go, setZ, zoom, canEdit, item, actions])

  // warm the cache for the neighbours so paging feels instant
  useEffect(() => {
    if (index === null) return
    for (const j of [index - 1, index + 1]) if (items[j]) new Image().src = items[j].preview_url
  }, [index, items])

  const toggleFullscreen = async () => {
    const d = ref.current
    if (!d) return
    if (document.fullscreenElement) await document.exitFullscreen()
    else await d.requestFullscreen?.().catch(() => undefined)
  }

  const onWheel = (e: WheelEvent) => setZ(zoom * (e.deltaY < 0 ? 1.15 : 1 / 1.15))
  const onDown = (e: PointerEvent) => {
    if (zoom <= 1) return
    ;(e.currentTarget as HTMLElement).setPointerCapture(e.pointerId)
    drag.current = { x: e.clientX, y: e.clientY, px: pan.x, py: pan.y }
  }
  const onMove = (e: PointerEvent) => {
    const d = drag.current
    if (d) setPan({ x: d.px + e.clientX - d.x, y: d.py + e.clientY - d.y })
  }

  const href = item ? actions.originalHref?.(item) : null
  const tool = 'grid size-10 place-items-center rounded-lg bg-white/10 hover:bg-white/20 disabled:opacity-40'
  const word = 'h-10 rounded-lg bg-white/10 px-3 text-sm font-medium hover:bg-white/20'
  return (
    <dialog ref={ref} aria-label="Photo viewer" data-lightbox onClose={onClose} className="m-0 h-dvh max-h-none w-screen max-w-none bg-black/95 p-0 text-white backdrop:bg-black">
      {item && index !== null && (
        <div className="flex h-full flex-col">
          <div className="flex flex-wrap items-center gap-2 px-3 py-2 sm:px-4">
            <p className="min-w-0 flex-1 truncate text-sm text-white/80" aria-live="polite">
              <span className="whitespace-nowrap">
                {index + 1} / {items.length}
              </span>{' '}
              <span className="text-white">{item.original_filename}</span>
            </p>
            <div className="flex flex-wrap items-center gap-1.5">
              <button type="button" className={tool} aria-label="Zoom out" onClick={() => setZ(zoom / 1.4)} disabled={zoom <= MIN}>
                <span aria-hidden="true">−</span>
              </button>
              <button type="button" className={word} onClick={() => setZ(1)} aria-label="Fit to screen">
                {zoom === 1 ? 'Fit' : `${Math.round(zoom * 100)}%`}
              </button>
              <button type="button" className={tool} aria-label="Zoom in" onClick={() => setZ(zoom * 1.4)} disabled={zoom >= MAX}>
                <Icon name="zoom" className="size-5" />
              </button>
              <button type="button" className={tool} aria-label="Full screen" onClick={() => void toggleFullscreen()}>
                <Icon name="expand" className="size-5" />
              </button>
              {actions.onShare && actions.canShare?.(item) && (
                <button type="button" className={word} onClick={() => actions.onShare?.(item)}>
                  Share
                </button>
              )}
              <button type="button" className={cn(tool, info && 'bg-white/30')} aria-label="Photo information" aria-pressed={info} onClick={() => setInfo((v) => !v)}>
                <Icon name="info" className="size-5" />
              </button>
              <button type="button" onClick={onClose} className={word}>
                Close
              </button>
            </div>
          </div>
          {canEdit && (
            <div className="flex flex-wrap items-center gap-1.5 px-3 pb-2 sm:px-4" role="toolbar" aria-label="Photo actions">
              <button type="button" className={cn(word, 'inline-flex items-center gap-1.5', item.favorite && 'bg-rose-500/25 text-rose-100')} onClick={() => actions.onFavorite(item)} aria-pressed={!!item.favorite}>
                <Icon name="heart" className={cn('size-4', item.favorite && 'fill-current text-rose-300')} />
                <span>Favorite</span>
              </button>
              <button type="button" className={word} onClick={() => actions.onHide(item)}>
                {item.hidden ? 'Show to guests' : 'Hide from guests'}
              </button>
              <button type="button" className={word} onClick={() => actions.onMove(item)}>
                Move…
              </button>
              <button type="button" className={word} onClick={() => actions.onTags(item)}>
                Tags…
              </button>
              {actions.coverActions?.(item).map((c) => (
                <button key={c.label} type="button" className={word} onClick={c.onSelect}>
                  {c.label}
                </button>
              ))}
              {actions.onSetEventCover && (
                <button type="button" className={word} onClick={() => actions.onSetEventCover?.(item)}>
                  Set as event cover
                </button>
              )}
              {href && (
                <a className={cn(word, 'inline-flex items-center')} href={href} download>
                  Download original
                </a>
              )}
              {actions.onTrash && (
                <button type="button" className={cn(word, 'bg-rose-700/70 hover:bg-rose-700')} onClick={() => actions.onTrash?.(item)}>
                  Move to trash…
                </button>
              )}
            </div>
          )}
          <div className="flex min-h-0 flex-1">
            <div
              ref={stage}
              className={cn('relative flex min-w-0 flex-1 items-center justify-center overflow-hidden px-2', zoom > 1 && 'cursor-grab')}
              onWheel={onWheel}
              onPointerDown={onDown}
              onPointerMove={onMove}
              onPointerUp={() => (drag.current = null)}
              onDoubleClick={() => setZ(zoom > 1 ? 1 : 2.5)}
              style={{ touchAction: zoom > 1 ? 'none' : 'pan-y' }}
            >
              <img
                key={item.id}
                src={item.preview_url}
                alt={`Photo ${index + 1} of ${items.length}: ${item.original_filename}`}
                draggable={false}
                decoding="async"
                className="max-h-full max-w-full select-none rounded object-contain"
                style={{ transform: `translate(${pan.x}px, ${pan.y}px) scale(${zoom})`, transition: drag.current ? 'none' : 'transform 120ms' }}
              />
              {index > 0 && (
                <button type="button" aria-label="Previous photo" onClick={() => go(-1)} className="absolute left-2 top-1/2 hidden size-12 -translate-y-1/2 rounded-full bg-white/10 text-2xl hover:bg-white/25 sm:block">
                  ‹
                </button>
              )}
              {index < items.length - 1 && (
                <button type="button" aria-label="Next photo" onClick={() => go(1)} className="absolute right-2 top-1/2 hidden size-12 -translate-y-1/2 rounded-full bg-white/10 text-2xl hover:bg-white/25 sm:block">
                  ›
                </button>
              )}
            </div>
            {info && <InfoPanel a={item} />}
          </div>
          <Filmstrip items={items} index={index} onPick={onIndexChange} />
        </div>
      )}
    </dialog>
  )
}

function Filmstrip({ items, index, onPick }: { items: Asset[]; index: number; onPick: (i: number) => void }) {
  const cur = useRef<HTMLButtonElement>(null)
  useEffect(() => {
    cur.current?.scrollIntoView?.({ inline: 'center', block: 'nearest' })
  }, [index])
  const from = Math.max(0, index - 30)
  const slice = items.slice(from, index + 31)
  return (
    <div role="group" aria-label="Photos in this view" className="flex gap-1.5 overflow-x-auto px-3 py-2">
      {slice.map((a, k) => {
        const i = from + k
        return (
          <button
            key={a.id}
            ref={i === index ? cur : undefined}
            type="button"
            aria-label={`Go to photo ${i + 1}: ${a.original_filename}`}
            aria-current={i === index ? 'true' : undefined}
            onClick={() => onPick(i)}
            className={cn('size-14 shrink-0 overflow-hidden rounded border-2', i === index ? 'border-white' : 'border-transparent opacity-60 hover:opacity-100')}
          >
            <img src={a.thumb_url} alt="" loading="lazy" decoding="async" className="size-full object-cover" />
          </button>
        )
      })}
    </div>
  )
}

function Row({ k, v }: { k: string; v: string | null | undefined }) {
  if (!v) return null
  return (
    <div className="grid grid-cols-[7rem_1fr] gap-2 py-1.5 text-sm">
      <dt className="text-white/60">{k}</dt>
      <dd className="min-w-0 break-words">{v}</dd>
    </div>
  )
}

/** Only facts the server really has. Location data is never shown (and never sent to this screen). */
function InfoPanel({ a }: { a: Asset }) {
  const statusWord = { ready: 'Ready', uploaded: 'Waiting to be processed', processing: 'Processing', failed: 'Processing failed', quarantined: 'Set aside (unreadable)' }[a.status]
  return (
    <aside aria-label="Photo information" className="w-72 shrink-0 overflow-y-auto border-l border-white/10 px-4 py-3">
      <h2 className="mb-2 text-sm font-semibold">Details</h2>
      <dl className="divide-y divide-white/10">
        <Row k="File name" v={a.original_filename} />
        <Row k="Dimensions" v={a.width && a.height ? `${a.width} × ${a.height} px` : null} />
        <Row k="Format" v={a.image_format ? a.image_format.toUpperCase() : null} />
        <Row k="File size" v={formatBytes(a.byte_size)} />
        <Row k="Taken" v={a.captured_at ? formatDateTime(a.captured_at) : null} />
        <Row k="Uploaded" v={formatDateTime(a.created_at)} />
        <Row k="Camera" v={[a.camera_make, a.camera_model].filter(Boolean).join(' ') || null} />
        <Row k="Status" v={statusWord} />
        <Row k="Album" v={a.album_title ?? null} />
        <Row k="Folder" v={a.folder_name ?? null} />
        <Row k="Guests" v={a.hidden ? 'Hidden from guests' : 'Visible once shared'} />
        <Row k="Tags" v={a.tags?.length ? a.tags.join(', ') : null} />
      </dl>
    </aside>
  )
}
