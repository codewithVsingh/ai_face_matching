import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useMemo, useRef, useState, useSyncExternalStore } from 'react'
import type { DragEvent } from 'react'
import { assets as assetsApi, uploadSessions } from '../../api/photographer'
import { Alert, Badge, Button, Icon } from '../../components/ui'
import { cn, formatBytes } from '../../lib/format'
import { createDirectUploader } from './directUpload'
import { UploadManager, looksLikePhoto, xhrSender } from './uploadManager'
import type { Target, UploadItem } from './uploadManager'

type Props = { eventId: string; target: Target; targetLabel: string; disabled?: boolean }

type RowActions = {
  onRetry: () => void
  onPause: () => void
  onResume: () => void
  onCancel: () => void
}

function StatusBadge({ item, onRetry }: { item: UploadItem; onRetry: () => void }) {
  switch (item.status) {
    case 'queued':
      return <Badge>Waiting</Badge>
    case 'uploading':
      return (
        <Badge tone="accent">
          {item.attempts > 1 ? `Retry ${item.attempts - 1}` : `${Math.round(item.progress * 100)}%`}
        </Badge>
      )
    case 'paused':
      return <Badge tone="warn">Paused</Badge>
    case 'verifying':
      return <Badge tone="accent">Checking</Badge>
    case 'done':
      if (item.processing === 'ready') return <Badge tone="good">Ready</Badge>
      if (item.processing === 'failed') return <Badge tone="bad">Processing failed</Badge>
      return <Badge tone="good">{item.processing === 'pending' ? 'Processing' : 'Uploaded'}</Badge>
    case 'duplicate':
      return <Badge tone="warn">Duplicate</Badge>
    case 'canceled':
      return <Badge>Canceled</Badge>
    case 'error':
      return item.permanent ? (
        <Badge tone="bad">Skipped</Badge>
      ) : (
        <Button size="sm" variant="secondary" onClick={onRetry}>
          Retry
        </Button>
      )
  }
}

function ItemRow({ item, actions }: { item: UploadItem; actions: RowActions }) {
  const showBar = item.status === 'uploading' || item.status === 'paused' || item.status === 'verifying'
  const pct = Math.round(item.progress * 100)
  return (
    <li className="flex items-center gap-3 py-2 text-sm">
      <div className="min-w-0 flex-1">
        <p className="truncate font-medium" title={item.relativePath ?? item.name}>
          {item.name}
        </p>
        {item.relativePath && item.relativePath !== item.name && (
          <p className="truncate text-xs text-muted">{item.relativePath.split('/').slice(0, -1).join(' / ')}</p>
        )}
        {showBar && (
          <div
            role="progressbar"
            aria-label={`${item.status === 'verifying' ? 'Checking' : item.status === 'paused' ? 'Paused' : 'Uploading'} ${item.name}`}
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
          <p className="mt-0.5 text-rose-700">The photo was saved but could not be prepared. Open it to retry.</p>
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

/** Drag-and-drop + file picker + folder import. Photos go to `target` (album/folder) as picked at the time of dropping. */
export function UploadPanel({ eventId, target, targetLabel, disabled }: Props) {
  const qc = useQueryClient()
  const inputRef = useRef<HTMLInputElement>(null)
  const folderRef = useRef<HTMLInputElement>(null)
  const [dragging, setDragging] = useState(false)
  const [skipped, setSkipped] = useState(0)
  const [alreadyQueued, setAlreadyQueued] = useState(0)
  const manager = useMemo(() => {
    const direct = createDirectUploader(eventId, { fallback: xhrSender(eventId) })
    return new UploadManager({
      send: direct.send,
      cancel: direct.cancel,
      onFinished: () => {
        qc.invalidateQueries({ queryKey: ['account-usage'] })
        qc.invalidateQueries({ queryKey: ['assets', eventId] })
        qc.invalidateQueries({ queryKey: ['albums', eventId] })
        qc.invalidateQueries({ queryKey: ['event', eventId] })
        qc.invalidateQueries({ queryKey: ['processing', eventId] })
        qc.invalidateQueries({ queryKey: ['upload-sessions', eventId] })
      },
    })
  }, [eventId, qc])
  const items = useSyncExternalStore(manager.subscribe, manager.getSnapshot)

  // warn before closing the tab while photos are still going up
  useEffect(() => {
    const warn = (e: BeforeUnloadEvent) => {
      if (manager.busy) e.preventDefault()
    }
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [manager])

  // the folder picker needs a non-standard attribute that React's types do not know
  useEffect(() => {
    folderRef.current?.setAttribute('webkitdirectory', '')
  }, [])

  // uploads that were interrupted (page closed or reloaded): they still hold their place on the server
  const sessions = useQuery({
    queryKey: ['upload-sessions', eventId],
    queryFn: () => uploadSessions.active(eventId),
    staleTime: 0,
    retry: false,
  })
  const known = new Set(items.map((i) => i.sessionId).filter(Boolean))
  const interrupted = (sessions.data ?? []).filter((s) => !known.has(s.id) && !manager.busy)

  // after an upload: follow each photo until the server has prepared it (or failed to)
  const pendingIds = items.filter((i) => i.processing === 'pending' && i.assetId).map((i) => i.assetId!)
  const pendingKey = pendingIds.join(',')
  useEffect(() => {
    if (!pendingKey) return
    const ids = pendingKey.split(',').slice(0, 25)
    const timer = setInterval(() => {
      for (const id of ids) {
        assetsApi
          .get(id)
          .then((a) => {
            if (a.status === 'ready') manager.setProcessing(id, 'ready')
            else if (a.status === 'failed' || a.status === 'quarantined') manager.setProcessing(id, 'failed')
          })
          .catch(() => undefined)
      }
    }, 3000)
    return () => clearInterval(timer)
  }, [pendingKey, manager])

  const accept = (list: FileList | File[]) => {
    const files = Array.from(list)
    if (files.length) setAlreadyQueued(manager.add(files, target).skipped)
  }
  const acceptFolder = (list: FileList) => {
    const all = Array.from(list)
    const photos = all.filter(looksLikePhoto)
    setSkipped(all.length - photos.length)
    if (photos.length) setAlreadyQueued(manager.add(photos, target).skipped)
  }
  const onDrop = (e: DragEvent) => {
    e.preventDefault()
    setDragging(false)
    if (!disabled) accept(e.dataTransfer.files)
  }

  const done = items.filter((i) => i.status === 'done' || i.status === 'duplicate').length
  const failed = items.filter((i) => i.status === 'error').length
  const paused = items.filter((i) => i.status === 'paused').length
  const active = items.some((i) => i.status === 'queued' || i.status === 'uploading' || i.status === 'verifying')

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
          'upload-zone rounded-2xl border-2 border-dashed px-6 py-8 text-center transition-colors',
          dragging ? 'border-brand-600 bg-brand-50' : 'border-line-strong bg-surface',
          disabled && 'opacity-60',
        )}
      >
        <span className="upload-zone-icon">
          <Icon name="upload" />
        </span>
        <p className="font-display text-lg font-semibold">Drop photos here</p>
        <p className="mt-1 text-sm text-muted">
          JPEG, PNG or WebP, up to 100 MB each. They will be filed in{' '}
          <strong className="text-ink">{targetLabel}</strong>.
        </p>
        <input
          ref={inputRef}
          type="file"
          multiple
          accept="image/jpeg,image/png,image/webp"
          className="sr-only"
          aria-label="Choose photos to upload"
          tabIndex={-1}
          onChange={(e) => {
            if (e.target.files) accept(e.target.files)
            e.target.value = '' // allow choosing the same files again
          }}
          disabled={disabled}
        />
        <input
          ref={folderRef}
          type="file"
          multiple
          className="sr-only"
          aria-label="Choose a folder of photos to upload"
          tabIndex={-1}
          onChange={(e) => {
            if (e.target.files) acceptFolder(e.target.files)
            e.target.value = ''
          }}
          disabled={disabled}
        />
        <div className="mt-4 flex flex-wrap items-center justify-center gap-2">
          <Button onClick={() => inputRef.current?.click()} disabled={disabled}>
            Upload photos
          </Button>
          <Button variant="secondary" onClick={() => folderRef.current?.click()} disabled={disabled}>
            Upload a folder
          </Button>
        </div>
        <p className="mt-3 text-xs text-muted">
          Originals are kept. Smaller browsing copies are prepared automatically in the background. Folders
          keep their structure inside the chosen album.
        </p>
        <details className="upload-format-help">
          <summary>Using iPhone or camera formats?</summary>
          <p>
            Photos from any device work when saved as JPEG, PNG or WebP. HEIC/HEIF and camera RAW files (such
            as DNG, CR3, NEF or ARW) need exporting to a supported format first. Renaming the extension does
            not convert a file.
          </p>
        </details>
        {disabled && (
          <p className="mt-3 text-sm text-muted">
            This event is archived. Restore it in Settings to add photos.
          </p>
        )}
      </div>

      {skipped > 0 && (
        <p className="mt-2 text-xs text-muted" role="status">
          {skipped} file{skipped === 1 ? '' : 's'} in that folder {skipped === 1 ? 'is' : 'are'} not photos and{' '}
          {skipped === 1 ? 'was' : 'were'} skipped.
        </p>
      )}

      {alreadyQueued > 0 && (
        <p className="mt-2 text-xs text-muted" role="status">
          {alreadyQueued} file{alreadyQueued === 1 ? ' is' : 's are'} already in the queue and {alreadyQueued === 1 ? 'was' : 'were'} not
          added again.
        </p>
      )}

      {interrupted.length > 0 && (
        <Alert tone="warn" className="mt-3">
          <p>
            {interrupted.length} earlier upload{interrupted.length === 1 ? ' was' : 's were'} interrupted
            ({interrupted
              .slice(0, 3)
              .map((s) => s.filename)
              .join(', ')}
            {interrupted.length > 3 ? ', …' : ''}). Choose the same photos again and they continue where they
            stopped, or discard them to free the space they hold.
          </p>
          <Button
            className="mt-2"
            size="sm"
            variant="secondary"
            onClick={async () => {
              await Promise.allSettled(interrupted.map((s) => uploadSessions.cancel(s.id)))
              qc.invalidateQueries({ queryKey: ['upload-sessions', eventId] })
              qc.invalidateQueries({ queryKey: ['account-usage'] })
            }}
          >
            Discard interrupted uploads
          </Button>
        </Alert>
      )}

      {items.length > 0 && (
        <div className="mt-3 rounded-2xl border border-line bg-surface p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-sm font-medium" role="status" aria-live="polite">
              {active
                ? `Uploading… ${done} of ${items.length} done`
                : paused
                  ? `Paused: ${done} of ${items.length} done`
                  : `Finished: ${done} uploaded${failed ? `, ${failed} need attention` : ''}`}
            </p>
            <div className="flex gap-1">
              {active && (
                <Button size="sm" variant="ghost" onClick={() => manager.pauseAll()}>
                  Pause all
                </Button>
              )}
              {paused > 0 && (
                <Button size="sm" variant="ghost" onClick={() => manager.resumeAll()}>
                  Resume all
                </Button>
              )}
              {!active && (
                <Button size="sm" variant="ghost" onClick={() => manager.clearFinished()}>
                  Clear list
                </Button>
              )}
            </div>
          </div>
          {failed > 0 && !active && (
            <Alert tone="warn" className="mt-3">
              Some files were not uploaded. Fix the problem and retry, or ignore them.
            </Alert>
          )}
          <ul className="mt-2 max-h-72 divide-y divide-line overflow-y-auto">
            {items.map((it) => (
              <ItemRow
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
