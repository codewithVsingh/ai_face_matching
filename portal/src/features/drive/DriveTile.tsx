import type { DragEvent, MouseEvent } from 'react'
import type { Asset } from '../../api/types'
import { Icon } from '../../components/ui'
import { faceSummary } from '../../lib/faces'
import { cn, formatBytes, formatDate } from '../../lib/format'
import { failureText } from './driveModel'
import { PHOTO_DRAG } from './DriveSidebar'

export type TileProps = {
  asset: Asset
  index: number
  selected: boolean
  selecting: boolean
  showFaces: boolean
  canFavorite?: boolean
  /** ids that travel with this photo when it is dragged onto an album */
  dragIds: () => string[]
  onOpen: () => void
  onToggle: (shift: boolean) => void
  onFavorite?: () => void
  onContext: (e: { clientX: number; clientY: number; preventDefault: () => void }) => void
}

const statusText: Record<string, string> = {
  uploaded: 'Waiting…',
  processing: 'Processing…',
  quarantined: 'Unreadable file',
  failed: 'Processing failed',
}

export function labelFor(a: Asset, index: number, showFaces: boolean, selected: boolean, sub = '') {
  const faces = showFaces && a.faces_excluded ? ', not used for face matching' : showFaces && a.status === 'ready' && a.faces_indexed !== null ? `, ${faceSummary(a).long}` : ''
  return `Photo ${index + 1}: ${a.original_filename}${sub ? ` ${sub}` : ''}${a.favorite ? ', favorite' : ''}${a.hidden ? ', hidden from guests' : ''}${faces}${selected ? ', selected' : ''}`
}

function useDrag(p: TileProps) {
  return {
    draggable: true,
    onDragStart: (e: DragEvent) => {
      e.dataTransfer.setData(PHOTO_DRAG, JSON.stringify(p.dragIds()))
      e.dataTransfer.effectAllowed = 'move'
    },
  }
}

function Badges({ a, showFaces }: { a: Asset; showFaces: boolean }) {
  const ready = a.status === 'ready'
  return (
    <div className="pointer-events-none absolute inset-x-1.5 bottom-1.5 flex flex-wrap gap-1">
      {a.hidden && <span className="rounded bg-ink/80 px-1.5 py-0.5 text-[11px] text-white">Hidden</span>}
      {(a.status === 'failed' || a.status === 'quarantined') && <span className="rounded bg-rose-700 px-1.5 py-0.5 text-[11px] text-white">Problem</span>}
      {showFaces && a.faces_excluded && <span className="rounded bg-ink/80 px-1.5 py-0.5 text-[11px] text-white">No face matching</span>}
      {showFaces && !a.faces_excluded && ready && a.faces_indexed !== null && (
        <span className={cn('rounded px-1.5 py-0.5 text-[11px]', faceSummary(a).partial ? 'bg-amber-50 text-amber-800' : 'bg-white/90 text-ink')}>{faceSummary(a).short}</span>
      )}
    </div>
  )
}

function Check({ p, index }: { p: TileProps; index: number }) {
  return (
    <button
      type="button"
      onClick={(e) => p.onToggle(e.shiftKey)}
      aria-label={p.selected ? `Deselect photo ${index + 1}` : `Select photo ${index + 1}`}
      className={cn(
        'absolute left-1.5 top-1.5 grid size-7 place-items-center rounded-md border-2 border-white bg-black/40 text-white',
        'opacity-0 transition-opacity group-hover:opacity-100 focus-visible:opacity-100',
        (p.selecting || p.selected) && 'opacity-100',
        p.selected && 'border-brand-600 bg-brand-600',
      )}
    >
      {p.selected ? '✓' : ''}
    </button>
  )
}

function HeartButton({
  favorite,
  index,
  canFavorite,
  onFavorite,
  variant = 'overlay',
}: {
  favorite: boolean
  index: number
  canFavorite?: boolean
  onFavorite?: () => void
  variant?: 'overlay' | 'row'
}) {
  if (!canFavorite) {
    if (!favorite) return variant === 'row' ? <span className="size-8 shrink-0" aria-hidden="true" /> : null
    return (
      <span
        className={cn(
          variant === 'overlay'
            ? 'pointer-events-none absolute right-2 top-2 grid size-8 place-items-center rounded-full bg-white/95 text-rose-600 shadow-sm'
            : 'grid size-8 shrink-0 place-items-center text-rose-600',
        )}
        aria-hidden="true"
      >
        <Icon name="heart" className="size-4 fill-current" />
      </span>
    )
  }
  const label = favorite ? `Remove photo ${index + 1} from favorites` : `Add photo ${index + 1} to favorites`
  if (variant === 'row') {
    return (
      <button
        type="button"
        onClick={(e) => {
          e.stopPropagation()
          onFavorite?.()
        }}
        aria-pressed={favorite}
        aria-label={label}
        title={favorite ? 'Remove from favorites' : 'Add to favorites'}
        className={cn(
          'grid size-8 shrink-0 place-items-center rounded-full transition-colors',
          favorite
            ? 'bg-rose-50 text-rose-600 hover:bg-rose-100'
            : 'text-muted/55 opacity-60 group-hover:opacity-100 focus-visible:opacity-100 hover:bg-ink/5 hover:text-rose-600',
        )}
      >
        <Icon name="heart" className={cn('size-4', favorite && 'fill-current')} />
      </button>
    )
  }
  return (
    <button
      type="button"
      onClick={(e) => {
        e.stopPropagation()
        onFavorite?.()
      }}
      aria-pressed={favorite}
      aria-label={label}
      title={favorite ? 'Remove from favorites' : 'Add to favorites'}
      className={cn(
        'absolute right-2 top-2 z-10 grid size-8 place-items-center rounded-full transition-all',
        favorite
          ? 'bg-white/95 text-rose-600 shadow-sm opacity-100 hover:scale-105 hover:bg-white'
          : 'bg-black/45 text-white opacity-0 group-hover:opacity-100 focus-visible:opacity-100 [@media(hover:none)]:opacity-90 hover:scale-105 hover:bg-black/65',
      )}
    >
      <Icon name="heart" className={cn('size-4', favorite && 'fill-current')} />
    </button>
  )
}

/** One photo in the grid or masonry layout. `aspect` is a width/height ratio for masonry (square otherwise). */
export function DriveTile(p: TileProps & { aspect?: number }) {
  const a = p.asset
  const ready = a.status === 'ready'
  const drag = useDrag(p)
  return (
    <div
      {...drag}
      onContextMenu={p.onContext}
      className={cn('group relative overflow-hidden rounded-xl bg-line', !p.aspect && 'aspect-square', p.selected && 'ring-4 ring-brand-600')}
      style={p.aspect ? { aspectRatio: String(p.aspect) } : undefined}
    >
      <button
        type="button"
        onClick={(e: MouseEvent) => (p.selecting ? p.onToggle(e.shiftKey) : ready ? p.onOpen() : undefined)}
        aria-label={labelFor(a, p.index, p.showFaces, p.selected)}
        aria-pressed={p.selecting ? p.selected : undefined}
        className="absolute inset-0 block size-full text-left"
      >
        {ready ? (
          <img src={a.thumb_url} alt="" loading="lazy" decoding="async" draggable={false} className={cn('size-full object-cover transition-opacity', a.hidden && 'opacity-40')} />
        ) : (
          <span className="flex size-full items-center justify-center p-2 text-center text-xs text-muted">
            <span>
              {statusText[a.status] ?? a.status}
              <span className="mt-1 block truncate text-[11px] opacity-70">{a.original_filename}</span>
            </span>
          </span>
        )}
      </button>
      <Check p={p} index={p.index} />
      <HeartButton favorite={!!a.favorite} index={p.index} canFavorite={p.canFavorite} onFavorite={p.onFavorite} variant="overlay" />
      <Badges a={a} showFaces={p.showFaces} />
    </div>
  )
}

/** One photo as a table-like row (list layout). */
export function DriveRow(p: TileProps) {
  const a = p.asset
  const ready = a.status === 'ready'
  const drag = useDrag(p)
  const rowSub =
    a.status !== 'ready'
      ? a.status === 'failed' || a.status === 'quarantined'
        ? failureText(a.failure_code)
        : statusText[a.status]
      : [a.album_title, a.folder_name].filter(Boolean).join(' / ') || 'Not in an album'
  return (
    <div
      {...drag}
      onContextMenu={p.onContext}
      className={cn('group relative flex h-14 items-center gap-3 rounded-xl border px-2.5 transition-colors', p.selected ? 'border-brand-600 bg-brand-50' : 'border-transparent hover:bg-surface')}
    >
      <button
        type="button"
        role="checkbox"
        aria-checked={p.selected}
        onClick={(e) => p.onToggle(e.shiftKey)}
        aria-label={p.selected ? `Deselect photo ${p.index + 1}` : `Select photo ${p.index + 1}`}
        className={cn('grid size-5 shrink-0 place-items-center rounded border-2 transition-colors', p.selected ? 'border-brand-600 bg-brand-600 text-white' : 'border-line-strong bg-surface')}
      >
        {p.selected ? '✓' : ''}
      </button>
      <button type="button" onClick={() => (p.selecting ? p.onToggle(false) : ready ? p.onOpen() : undefined)} aria-label={labelFor(a, p.index, p.showFaces, p.selected, rowSub)} className="flex min-w-0 flex-1 items-center gap-3 text-left">
        <span className="size-10 shrink-0 overflow-hidden rounded-lg bg-line">{ready && <img src={a.thumb_url} alt="" loading="lazy" decoding="async" draggable={false} className="size-full object-cover" />}</span>
        <span className="min-w-0">
          <span className="block truncate text-sm font-medium">{a.original_filename}</span>{' '}
          <span className="block truncate text-xs text-muted">
            {rowSub}
          </span>
        </span>
      </button>
      <HeartButton favorite={!!a.favorite} index={p.index} canFavorite={p.canFavorite} onFavorite={p.onFavorite} variant="row" />
      {a.hidden && <span className="shrink-0 rounded-md bg-ink/80 px-1.5 py-0.5 text-[11px] text-white">Hidden</span>}
      <span className="hidden w-24 shrink-0 text-right text-xs tabular-nums text-muted sm:block">{a.width && a.height ? `${a.width}×${a.height}` : ''}</span>
      <span className="hidden w-20 shrink-0 text-right text-xs tabular-nums text-muted md:block">{formatBytes(a.byte_size)}</span>
      <span className="hidden w-28 shrink-0 text-right text-xs tabular-nums text-muted lg:block">{formatDate(a.created_at)}</span>
    </div>
  )
}
