import { useState } from 'react'
import { Alert, Button, Icon } from '../../components/ui'
import { cn, formatBytes } from '../../lib/format'
import { UploadItemRow, laneOf } from './UploadItemRow'
import type { Lane } from './UploadItemRow'
import { useUploads, useUploadStats } from './UploadContext'
import { busyElsewhere } from './uploadRegistry'

const ORDER: Lane[] = ['Waiting', 'Uploading', 'Paused', 'Verifying', 'Processing', 'Ready', 'Failed', 'Quarantined', 'Cancelled', 'Skipped']

const duration = (s: number) => (s < 90 ? `${Math.max(1, s)} s` : s < 5400 ? `${Math.round(s / 60)} min` : `${(s / 3600).toFixed(1)} h`)

/** Floating upload center: stays on screen while moving between Photo Drive, Processing, Trash and the other event pages. */
export function UploadCenter() {
  const { eventId, manager, items, interrupted, discardInterrupted } = useUploads()
  const [open, setOpen] = useState(false)
  const stats = useUploadStats(items)
  const elsewhere = busyElsewhere(eventId)
  if (items.length === 0 && interrupted.length === 0 && elsewhere === 0) return null

  const counts = new Map<Lane, number>()
  for (const it of items) counts.set(laneOf(it), (counts.get(laneOf(it)) ?? 0) + 1)
  const n = (l: Lane) => counts.get(l) ?? 0
  const sending = n('Waiting') + n('Uploading') + n('Verifying')
  const live = sending > 0
  const counted = items.filter((i) => i.status !== 'canceled')
  const settled = counted.length - sending - n('Paused')
  const pct = stats.total > 0 ? Math.min(100, Math.round((stats.sent / stats.total) * 100)) : 0
  const problems = n('Failed') + n('Quarantined')
  const headline = live
    ? `Uploading ${settled} of ${counted.length}`
    : n('Paused') > 0
      ? `Paused · ${n('Paused')} waiting to resume`
      : n('Processing') > 0
        ? `Uploaded · ${n('Processing')} being prepared`
        : items.length > 0
          ? `Finished · ${n('Ready')} ready${problems ? ` · ${problems} need attention` : ''}`
          : 'Uploads'
  return (
    <section
      aria-label="Upload center"
      className="fixed bottom-4 right-4 z-30 w-[min(28rem,calc(100vw-2rem))] rounded-2xl border border-line-strong bg-surface shadow-xl"
    >
      <button
        type="button"
        className="flex w-full items-center gap-3 px-4 py-3 text-left"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
      >
        <Icon name="upload" className="size-5 shrink-0 text-brand-700" />
        <span className="min-w-0 flex-1">
          <span className="block truncate text-sm font-semibold" role="status" aria-live="polite">
            {headline}
          </span>
          {live && (
            <span className="block text-xs text-muted">
              {formatBytes(stats.sent)} of {formatBytes(stats.total)}
              {stats.bps > 0 && ` · ${formatBytes(stats.bps)}/s`}
              {stats.etaSeconds !== null && ` · about ${duration(stats.etaSeconds)} left`}
            </span>
          )}
        </span>
        <Icon name="chevron" className={cn('size-4 shrink-0 transition-transform', !open && '-rotate-90')} />
      </button>
      {live && (
        <div
          role="progressbar"
          aria-label="Total upload progress"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={pct}
          className="mx-4 mb-3 h-1.5 overflow-hidden rounded-full bg-line"
        >
          <div className="h-full bg-brand-600 transition-[width]" style={{ width: `${pct}%` }} />
        </div>
      )}
      {open && (
        <div className="border-t border-line px-4 pb-4 pt-3">
          <p className="mb-2 flex flex-wrap gap-x-3 gap-y-1 text-xs text-muted">
            {ORDER.filter((l) => n(l) > 0).map((l) => (
              <span key={l}>
                {l} {n(l)}
              </span>
            ))}
          </p>
          {elsewhere > 0 && <p className="mb-2 text-xs text-muted">{elsewhere} more photo{elsewhere === 1 ? ' is' : 's are'} uploading in another event.</p>}
          {interrupted.length > 0 && (
            <Alert tone="warn" className="mb-2">
              <p>
                {interrupted.length} earlier upload{interrupted.length === 1 ? ' was' : 's were'} interrupted ({interrupted.slice(0, 3).map((s) => s.filename).join(', ')}
                {interrupted.length > 3 ? ', …' : ''}). A browser cannot keep files after a reload: choose the same photos again and they continue where they stopped, or discard them to free the space they hold.
              </p>
              <Button className="mt-2" size="sm" variant="secondary" onClick={() => void discardInterrupted()}>
                Discard interrupted uploads
              </Button>
            </Alert>
          )}
          <div className="mb-1 flex flex-wrap gap-1">
            {live && (
              <Button size="sm" variant="ghost" onClick={() => manager.pauseAll()}>
                Pause all
              </Button>
            )}
            {n('Paused') > 0 && (
              <Button size="sm" variant="ghost" onClick={() => manager.resumeAll()}>
                Resume all
              </Button>
            )}
            {!live && items.length > 0 && (
              <Button size="sm" variant="ghost" onClick={() => manager.clearFinished()}>
                Clear list
              </Button>
            )}
          </div>
          <ul className="max-h-72 divide-y divide-line overflow-y-auto">
            {items.map((it) => (
              <UploadItemRow
                key={it.id}
                item={it}
                actions={{
                  onRetry: () => manager.retry(it.id),
                  onPause: () => manager.pause(it.id),
                  onResume: () => manager.resume(it.id),
                  onCancel: () => manager.cancel(it.id),
                }}
              />
            ))}
          </ul>
        </div>
      )}
    </section>
  )
}
