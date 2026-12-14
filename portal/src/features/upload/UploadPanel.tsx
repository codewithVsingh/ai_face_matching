import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useMemo, useRef, useState, useSyncExternalStore } from 'react'
import type { DragEvent } from 'react'
import { Alert, Badge, Button } from '../../components/ui'
import { cn, formatBytes } from '../../lib/format'
import { UploadManager, xhrSender } from './uploadManager'
import type { Target, UploadItem } from './uploadManager'

type Props = { eventId: string; target: Target; targetLabel: string; disabled?: boolean }

function ItemRow({ item, onRetry }: { item: UploadItem; onRetry: () => void }) {
  return (
    <li className="flex items-center gap-3 py-2 text-sm">
      <div className="min-w-0 flex-1">
        <p className="truncate font-medium">{item.name}</p>
        {item.status === 'uploading' && (
          <div
            role="progressbar"
            aria-label={`Uploading ${item.name}`}
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={Math.round(item.progress * 100)}
            className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-line"
          >
            <div className="h-full bg-ember-600 transition-[width]" style={{ width: `${Math.round(item.progress * 100)}%` }} />
          </div>
        )}
        {item.status === 'error' && <p className="mt-0.5 text-rose-700">{item.error}</p>}
        {item.status === 'duplicate' && <p className="mt-0.5 text-muted">Already in this event - skipped.</p>}
      </div>
      <span className="shrink-0 text-muted">{formatBytes(item.size)}</span>
      <span className="w-24 shrink-0 text-right">
        {item.status === 'queued' && <Badge>Waiting</Badge>}
        {item.status === 'uploading' && (
          <Badge tone="accent">{item.attempts > 1 ? `Retry ${item.attempts - 1}` : `${Math.round(item.progress * 100)}%`}</Badge>
        )}
        {item.status === 'done' && <Badge tone="good">Uploaded</Badge>}
        {item.status === 'duplicate' && <Badge tone="warn">Duplicate</Badge>}
        {item.status === 'error' &&
          (item.permanent ? (
            <Badge tone="bad">Skipped</Badge>
          ) : (
            <Button size="sm" variant="secondary" onClick={onRetry}>
              Retry
            </Button>
          ))}
      </span>
    </li>
  )
}

/** Drag-and-drop + file picker. Photos go to `target` (album/folder) as picked at the time of dropping. */
export function UploadPanel({ eventId, target, targetLabel, disabled }: Props) {
  const qc = useQueryClient()
  const inputRef = useRef<HTMLInputElement>(null)
  const [dragging, setDragging] = useState(false)
  const manager = useMemo(
    () =>
      new UploadManager({
        send: xhrSender(eventId),
        onFinished: () => {
          qc.invalidateQueries({ queryKey: ['assets', eventId] })
          qc.invalidateQueries({ queryKey: ['albums', eventId] })
          qc.invalidateQueries({ queryKey: ['event', eventId] })
          qc.invalidateQueries({ queryKey: ['processing', eventId] })
        },
      }),
    [eventId, qc],
  )
  const items = useSyncExternalStore(manager.subscribe, manager.getSnapshot)

  // warn before closing the tab while photos are still going up
  useEffect(() => {
    const warn = (e: BeforeUnloadEvent) => {
      if (manager.busy) e.preventDefault()
    }
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [manager])

  const accept = (list: FileList | File[]) => {
    const files = Array.from(list)
    if (files.length) manager.add(files, target)
  }
  const onDrop = (e: DragEvent) => {
    e.preventDefault()
    setDragging(false)
    if (!disabled) accept(e.dataTransfer.files)
  }

  const done = items.filter((i) => i.status === 'done' || i.status === 'duplicate').length
  const failed = items.filter((i) => i.status === 'error').length
  const active = items.some((i) => i.status === 'queued' || i.status === 'uploading')

  return (
    <section aria-label="Upload photos" className="mb-6">
      <div
        onDragOver={(e) => {
          e.preventDefault()
          if (!disabled) setDragging(true)
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
        className={cn(
          'rounded-2xl border-2 border-dashed px-6 py-8 text-center transition-colors',
          dragging ? 'border-ember-600 bg-ember-50' : 'border-line-strong bg-surface',
          disabled && 'opacity-60',
        )}
      >
        <p className="font-display text-lg font-semibold">Drop photos here</p>
        <p className="mt-1 text-sm text-muted">
          JPEG, PNG or WebP, up to 100 MB each. They will be filed in <strong className="text-ink">{targetLabel}</strong>.
        </p>
        <input
          ref={inputRef}
          type="file"
          multiple
          accept="image/jpeg,image/png,image/webp"
          className="sr-only"
          aria-label="Choose photos to upload"
          onChange={(e) => {
            if (e.target.files) accept(e.target.files)
            e.target.value = '' // allow choosing the same files again
          }}
          disabled={disabled}
        />
        <Button className="mt-4" onClick={() => inputRef.current?.click()} disabled={disabled}>
          Choose photos
        </Button>
        {disabled && <p className="mt-3 text-sm text-muted">This event is archived. Restore it in Settings to add photos.</p>}
      </div>

      {items.length > 0 && (
        <div className="mt-3 rounded-2xl border border-line bg-surface p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-sm font-medium" role="status" aria-live="polite">
              {active ? `Uploading… ${done} of ${items.length} done` : `Finished: ${done} uploaded${failed ? `, ${failed} need attention` : ''}`}
            </p>
            {!active && (
              <Button size="sm" variant="ghost" onClick={() => manager.clearFinished()}>
                Clear list
              </Button>
            )}
          </div>
          {failed > 0 && !active && <Alert tone="warn" className="mt-3">Some files were not uploaded. Fix the problem and retry, or ignore them.</Alert>}
          <ul className="mt-2 max-h-72 divide-y divide-line overflow-y-auto">
            {items.map((it) => (
              <ItemRow key={it.id} item={it} onRetry={() => manager.retry(it.id)} />
            ))}
          </ul>
        </div>
      )}
    </section>
  )
}
