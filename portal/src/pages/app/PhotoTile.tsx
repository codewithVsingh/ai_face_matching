import type { Asset } from '../../api/types'
import { faceSummary } from '../../lib/faces'
import { cn } from '../../lib/format'

type Props = {
  asset: Asset
  index: number
  selected: boolean
  selecting: boolean
  showFaces: boolean
  onOpen: () => void
  onToggle: () => void
}

const statusText: Record<string, string> = {
  uploaded: 'Waiting…',
  processing: 'Processing…',
  quarantined: 'Unreadable file',
  failed: 'Processing failed',
}

function FaceBadge({ asset }: { asset: Asset }) {
  const s = faceSummary(asset)
  return (
    <span
      className={cn(
        'rounded px-1.5 py-0.5 text-[11px]',
        s.partial ? 'bg-amber-50 text-amber-800' : 'bg-white/90 text-ink',
      )}
    >
      {s.short}
    </span>
  )
}

export function PhotoTile({ asset, index, selected, selecting, showFaces, onOpen, onToggle }: Props) {
  const ready = asset.status === 'ready'
  const faces = showFaces && asset.faces_excluded ? ', not used for face matching' : showFaces && ready && asset.faces_indexed !== null ? `, ${faceSummary(asset).long}` : ''
  const label = `Photo ${index + 1}: ${asset.original_filename}${asset.hidden ? ', hidden from guests' : ''}${faces}${selected ? ', selected' : ''}`
  return (
    <div className={cn('group relative aspect-square overflow-hidden rounded-lg bg-line', selected && 'ring-4 ring-ember-600')}>
      <button
        type="button"
        onClick={selecting ? onToggle : ready ? onOpen : undefined}
        aria-label={label}
        aria-pressed={selecting ? selected : undefined}
        className="absolute inset-0 block size-full text-left"
      >
        {ready ? (
          <img
            src={asset.thumb_url}
            alt=""
            loading="lazy"
            decoding="async"
            className={cn('size-full object-cover transition-opacity', asset.hidden && 'opacity-40')}
          />
        ) : (
          <span className="flex size-full items-center justify-center p-2 text-center text-xs text-muted">
            <span>
              {statusText[asset.status] ?? asset.status}
              <span className="mt-1 block truncate text-[11px] opacity-70">{asset.original_filename}</span>
            </span>
          </span>
        )}
      </button>

      <button
        type="button"
        onClick={onToggle}
        aria-label={selected ? `Deselect photo ${index + 1}` : `Select photo ${index + 1}`}
        className={cn(
          'absolute left-1.5 top-1.5 grid size-7 place-items-center rounded-md border-2 border-white bg-black/40 text-white',
          'opacity-0 transition-opacity group-hover:opacity-100 focus-visible:opacity-100',
          (selecting || selected) && 'opacity-100',
          selected && 'border-ember-600 bg-ember-600',
        )}
      >
        {selected ? '✓' : ''}
      </button>

      <div className="pointer-events-none absolute inset-x-1.5 bottom-1.5 flex flex-wrap gap-1">
        {asset.hidden && <span className="rounded bg-ink/80 px-1.5 py-0.5 text-[11px] text-white">Hidden</span>}
        {(asset.status === 'failed' || asset.status === 'quarantined') && (
          <span className="rounded bg-rose-700 px-1.5 py-0.5 text-[11px] text-white">Problem</span>
        )}
        {showFaces && asset.faces_excluded && <span className="rounded bg-ink/80 px-1.5 py-0.5 text-[11px] text-white">No face matching</span>}
        {showFaces && !asset.faces_excluded && ready && asset.faces_indexed !== null && <FaceBadge asset={asset} />}
      </div>
    </div>
  )
}
