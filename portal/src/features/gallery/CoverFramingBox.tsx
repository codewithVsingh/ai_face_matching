import { useCallback, useEffect, useRef, useState } from 'react'
import type { KeyboardEvent, PointerEvent } from 'react'
import type { CoverLayout } from '../../api/types'
import { Button } from '../../components/ui'
import { cn } from '../../lib/format'

export type FramingPreset = CoverLayout | 'card'

type Props = {
  src: string | null
  layout: FramingPreset
  x: number
  y: number
  onChange: (x: number, y: number) => void
  titlePreview?: string | null
  disabled?: boolean
}

const FRAME_CLASS: Record<Exclude<FramingPreset, 'minimal'>, string> = {
  full: 'aspect-[16/7]',
  split: 'aspect-[11/10]',
  centered: 'aspect-[3/2]',
  framed: 'aspect-[4/3]',
  stacked: 'aspect-[16/9]',
  banner: 'aspect-[21/9]',
  card: 'aspect-[4/3]',
}

const LAYOUT_HINT: Record<Exclude<FramingPreset, 'minimal'>, string> = {
  full: 'Full photo banner',
  split: 'Split cover frame',
  centered: 'Centred cover frame',
  framed: 'Framed cover (4:3)',
  stacked: 'Stacked cover (16:9)',
  banner: 'Banner cover strip (21:9)',
  card: 'Album card frame (4:3)',
}

const clamp = (n: number) => Math.min(100, Math.max(0, Math.round(n)))

/**
 * Interactive focal-point editor for cover images. Lets photographers drag the cover photo inside
 * a frame matching the active layout so the subject is never cropped awkwardly for guests.
 */
export function CoverFramingBox({ src, layout, x, y, onChange, titlePreview, disabled }: Props) {
  const boxRef = useRef<HTMLDivElement>(null)
  const dragRef = useRef<{
    sx: number
    sy: number
    x0: number
    y0: number
    ox: number
    oy: number
  } | null>(null)
  const [nat, setNat] = useState<{ w: number; h: number } | null>(null)
  const [dragging, setDragging] = useState(false)
  const [overflow, setOverflow] = useState<{ ox: number; oy: number }>({ ox: 0, oy: 0 })

  const measure = useCallback(() => {
    const el = boxRef.current
    if (!el || !nat || !nat.w || !nat.h) {
      setOverflow({ ox: 0, oy: 0 })
      return
    }
    const bw = el.clientWidth
    const bh = el.clientHeight
    if (!bw || !bh) return
    const scale = Math.max(bw / nat.w, bh / nat.h)
    setOverflow({
      ox: Math.max(0, nat.w * scale - bw),
      oy: Math.max(0, nat.h * scale - bh),
    })
  }, [nat])

  useEffect(() => {
    measure()
    if (typeof ResizeObserver === 'undefined' || !boxRef.current) return
    const ro = new ResizeObserver(measure)
    ro.observe(boxRef.current)
    return () => ro.disconnect()
  }, [measure, layout, src])

  useEffect(() => {
    setNat(null)
  }, [src])

  if (layout === 'minimal') {
    return (
      <p className="rounded-lg border border-dashed border-line-strong bg-paper px-3 py-2.5 text-xs text-muted">
        Minimal layout hides the cover photo. Switch to Full photo, Split, or Centred to adjust framing.
      </p>
    )
  }

  if (!src) {
    return (
      <p className="rounded-lg border border-dashed border-line-strong bg-paper px-3 py-2.5 text-xs text-muted">
        Add or choose a cover photo first to adjust which part is visible.
      </p>
    )
  }

  const onDown = (e: PointerEvent<HTMLDivElement>) => {
    if (disabled) return
    e.preventDefault()
    e.currentTarget.setPointerCapture?.(e.pointerId)
    dragRef.current = {
      sx: e.clientX,
      sy: e.clientY,
      x0: x,
      y0: y,
      ox: overflow.ox,
      oy: overflow.oy,
    }
    setDragging(true)
  }

  const onMove = (e: PointerEvent<HTMLDivElement>) => {
    const d = dragRef.current
    if (!d) return
    const dx = e.clientX - d.sx
    const dy = e.clientY - d.sy
    const nx = d.ox > 1 ? clamp(d.x0 - (dx / d.ox) * 100) : d.x0
    const ny = d.oy > 1 ? clamp(d.y0 - (dy / d.oy) * 100) : d.y0
    if (nx !== x || ny !== y) onChange(nx, ny)
  }

  const onUp = () => {
    dragRef.current = null
    setDragging(false)
  }

  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    if (disabled) return
    const step = e.shiftKey ? 10 : 5
    let nx = x
    let ny = y
    if (e.key === 'ArrowLeft') nx = clamp(x - step)
    else if (e.key === 'ArrowRight') nx = clamp(x + step)
    else if (e.key === 'ArrowUp') ny = clamp(y - step)
    else if (e.key === 'ArrowDown') ny = clamp(y + step)
    else return
    e.preventDefault()
    if (nx !== x || ny !== y) onChange(nx, ny)
  }

  const hint =
    overflow.ox > 2 && overflow.oy > 2
      ? 'Drag to reposition'
      : overflow.oy > 2
        ? 'Drag up or down to adjust what is visible'
        : overflow.ox > 2
          ? 'Drag left or right to adjust what is visible'
          : nat
            ? 'Photo fits this frame cleanly'
            : 'Drag or use arrow keys to adjust framing'

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="text-xs font-medium text-ink">
          Visible area ({LAYOUT_HINT[layout]})
        </span>
        <Button
          size="sm"
          variant="ghost"
          disabled={disabled || (x === 50 && y === 50)}
          onClick={() => onChange(50, 50)}
        >
          Reset to center
        </Button>
      </div>

      <div
        ref={boxRef}
        role="group"
        tabIndex={disabled ? -1 : 0}
        aria-label={`Cover framing for ${LAYOUT_HINT[layout]}. Horizontal ${x}%, vertical ${y}%. Drag or use arrow keys to reposition.`}
        onPointerDown={onDown}
        onPointerMove={onMove}
        onPointerUp={onUp}
        onPointerCancel={onUp}
        onKeyDown={onKeyDown}
        style={{ touchAction: 'none' }}
        className={cn(
          'relative w-full overflow-hidden rounded-xl border border-line-strong bg-ink/10 select-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-600',
          FRAME_CLASS[layout],
          !disabled && (dragging ? 'cursor-grabbing' : 'cursor-grab'),
        )}
      >
        <img
          src={src}
          alt=""
          draggable={false}
          onLoad={(e) => {
            const img = e.currentTarget
            if (img.naturalWidth && img.naturalHeight) setNat({ w: img.naturalWidth, h: img.naturalHeight })
          }}
          style={{ objectPosition: `${x}% ${y}%` }}
          className="pointer-events-none size-full object-cover"
        />

        {(layout === 'full' || layout === 'card') && (
          <div
            aria-hidden="true"
            className="pointer-events-none absolute inset-0 bg-gradient-to-t from-black/65 via-black/15 to-transparent"
          />
        )}
        {titlePreview && (layout === 'full' || layout === 'card') && (
          <div aria-hidden="true" className="pointer-events-none absolute inset-x-3 bottom-2.5 truncate text-xs font-medium text-white drop-shadow">
            {titlePreview}
          </div>
        )}

        <div
          aria-hidden="true"
          className="pointer-events-none absolute right-2 top-2 rounded-full bg-black/65 px-2.5 py-1 text-[11px] font-medium text-white backdrop-blur-xs"
        >
          {hint}
        </div>
      </div>

      <div className="flex items-center justify-between text-xs text-muted">
        <span>Drag image or use arrow keys</span>
        <span className="tabular-nums">
          Position: {x}% × {y}%
        </span>
      </div>
    </div>
  )
}
