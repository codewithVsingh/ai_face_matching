import { Badge, Button } from '../../components/ui'
import { cn, formatBytes } from '../../lib/format'
import type { UploadItem } from './uploadManager'

export type RowActions = { onRetry: () => void; onPause: () => void; onResume: () => void; onCancel: () => void }

/** The lane a file is in. Never "Ready" before the server has finished preparing the photo. */
export type Lane = 'Waiting' | 'Uploading' | 'Verifying' | 'Processing' | 'Ready' | 'Failed' | 'Quarantined' | 'Cancelled' | 'Paused' | 'Skipped'
export function laneOf(item: UploadItem): Lane {
  switch (item.status) {
    case 'queued':
      return 'Waiting'
    case 'uploading':
      return 'Uploading'
    case 'paused':
      return 'Paused'
    case 'verifying':
      return 'Verifying'
    case 'canceled':
      return 'Cancelled'
    case 'duplicate':
      return 'Skipped'
    case 'error':
      return 'Failed'
    case 'done':
      if (item.processing === 'ready') return 'Ready'
      if (item.processing === 'failed') return 'Failed'
      if (item.processing === 'quarantined') return 'Quarantined'
      return 'Processing'
  }
}

function StatusBadge({ item, onRetry }: { item: UploadItem; onRetry: () => void }) {
  const lane = laneOf(item)
  switch (lane) {
    case 'Uploading':
      return <Badge tone="accent">{item.attempts > 1 ? `Retry ${item.attempts - 1}` : `Uploading ${Math.round(item.progress * 100)}%`}</Badge>
    case 'Paused':
      return <Badge tone="warn">Paused</Badge>
    case 'Verifying':
      return <Badge tone="accent">Verifying</Badge>
    case 'Processing':
      return <Badge tone="accent">Processing</Badge>
    case 'Ready':
      return <Badge tone="good">Ready</Badge>
    case 'Skipped':
      return <Badge tone="warn">Duplicate</Badge>
    case 'Quarantined':
      return <Badge tone="bad">Quarantined</Badge>
    case 'Cancelled':
      return <Badge>Cancelled</Badge>
    case 'Failed':
      return item.status === 'error' && !item.permanent ? (
        <Button size="sm" variant="secondary" onClick={onRetry}>
          Retry
        </Button>
      ) : (
        <Badge tone="bad">Failed</Badge>
      )
    default:
      return <Badge>Waiting</Badge>
  }
}

export function UploadItemRow({ item, actions }: { item: UploadItem; actions: RowActions }) {
  const showBar = item.status === 'uploading' || item.status === 'paused' || item.status === 'verifying'
  const pct = Math.round(item.progress * 100)
  const where = [item.destination, item.relativePath && item.relativePath !== item.name ? item.relativePath.split('/').slice(0, -1).join(' / ') : '']
    .filter(Boolean)
    .join(' / ')
  return (
    <li className="flex items-center gap-3 py-2 text-sm">
      <div className="min-w-0 flex-1">
        <p className="truncate font-medium" title={item.relativePath ?? item.name}>
          {item.name}
        </p>
        {where && <p className="truncate text-xs text-muted">{where}</p>}
        {showBar && (
          <div
            role="progressbar"
            aria-label={`${item.status === 'verifying' ? 'Verifying' : item.status === 'paused' ? 'Paused' : 'Uploading'} ${item.name}`}
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={item.status === 'verifying' ? 100 : pct}
            className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-line"
          >
            <div
              className={cn('h-full transition-[width]', item.status === 'paused' ? 'bg-amber-500' : 'bg-brand-600')}
              style={{ width: `${item.status === 'verifying' ? 100 : pct}%` }}
            />
          </div>
        )}
        {item.status === 'error' && <p className="mt-0.5 text-rose-700">{item.error}</p>}
        {item.status === 'duplicate' && <p className="mt-0.5 text-muted">Already in this event - skipped.</p>}
        {item.status === 'done' && item.processing === 'failed' && (
          <p className="mt-0.5 text-rose-700">The photo was saved but could not be prepared. Open the Processing page to retry.</p>
        )}
        {item.status === 'done' && item.processing === 'quarantined' && (
          <p className="mt-0.5 text-rose-700">The file could not be read as a photo and was set aside.</p>
        )}
      </div>
      <span className="shrink-0 text-muted">{formatBytes(item.size)}</span>
      <span className="flex shrink-0 items-center justify-end gap-1">
        <StatusBadge item={item} onRetry={actions.onRetry} />
        {(item.status === 'queued' || item.status === 'uploading') && (
          <Button size="sm" variant="ghost" onClick={actions.onPause} aria-label={`Pause ${item.name}`}>
            Pause
          </Button>
        )}
        {item.status === 'paused' && (
          <Button size="sm" variant="ghost" onClick={actions.onResume} aria-label={`Resume ${item.name}`}>
            Resume
          </Button>
        )}
        {(item.status === 'queued' || item.status === 'uploading' || item.status === 'paused') && (
          <Button size="sm" variant="ghost" onClick={actions.onCancel} aria-label={`Cancel ${item.name}`}>
            Cancel
          </Button>
        )}
      </span>
    </li>
  )
}
