import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useOutletContext } from 'react-router'
import { assets } from '../../api/photographer'
import type { EventItem } from '../../api/types'
import { Alert, Button, Card, SectionHeading, Skeleton, useToast } from '../../components/ui'
import { failureText } from '../../features/drive/driveModel'
import { can } from '../../lib/events'
import { formatDateTime } from '../../lib/format'
import { pendingCount, useProcessing } from './queries'

const LABELS: [string, string][] = [
  ['ready', 'Ready'],
  ['processing', 'Being prepared'],
  ['uploaded', 'Waiting to be prepared'],
  ['failed', 'Could not be processed'],
  ['quarantined', 'Held back for safety'],
]

const wait = (s: number) => (s < 90 ? `${s} seconds` : s < 5400 ? `${Math.round(s / 60)} minutes` : `${(s / 3600).toFixed(1)} hours`)

/** Processing center: what the background worker has done, what it is doing, and what went wrong. All numbers come from the server. */
export default function EventProcessing() {
  const { event } = useOutletContext<{ event: EventItem }>()
  const qc = useQueryClient()
  const toast = useToast()
  const proc = useProcessing(event.id)
  const p = proc.data
  const total = p ? Object.values(p.assets).reduce((a, b) => a + (b ?? 0), 0) : 0
  const failedCount = (p?.assets.failed ?? 0) + (p?.assets.quarantined ?? 0)
  const failed = useQuery({
    queryKey: ['assets', event.id, 'failed-list'],
    queryFn: () => assets.page(event.id, { status: 'failed,quarantined' }, 0, 50),
    enabled: failedCount > 0,
  })
  const refresh = () => {
    qc.invalidateQueries({ queryKey: ['processing', event.id] })
    qc.invalidateQueries({ queryKey: ['assets', event.id] })
    qc.invalidateQueries({ queryKey: ['drive-summary', event.id] })
  }
  const retry = useMutation({ mutationFn: (id: string) => assets.retry(id), onSuccess: refresh })
  const retryAll = useMutation({
    mutationFn: async (ids: string[]) => (await Promise.allSettled(ids.map((id) => assets.retry(id)))).filter((r) => r.status === 'fulfilled').length,
    onSuccess: (ok) => {
      refresh()
      toast.show(`Queued ${ok} photo${ok === 1 ? '' : 's'} for processing again.`, 'success')
    },
  })
  const canRetry = can(event, 'assets.upload')
  const workerDown = !!p && p.worker !== undefined && !p.worker.alive
  const waiting = p ? pendingCount(p) : 0
  return (
    <div className="grid max-w-3xl gap-6">
      {workerDown && (
        <Alert tone="warn">
          <p className="font-medium">The photo processing service is not running.</p>
          <p className="mt-1 text-sm">
            {p?.worker?.last_seen_at ? `It was last seen ${formatDateTime(p.worker.last_seen_at)}. ` : 'It has not reported in yet. '}
            Uploads are safe and wait in a queue{waiting > 0 ? ` (${waiting} waiting)` : ''}; they become ready once the service is started again. This is not something you can fix from here; contact whoever runs this installation.
          </p>
        </Alert>
      )}
      <Card>
        <SectionHeading icon="activity" title="Photo processing">
          Every upload is checked and turned into a thumbnail and a preview before guests can see it.
        </SectionHeading>
        {proc.isPending && <Skeleton lines={3} />}
        {proc.error && <Alert className="mt-3">{proc.error.message}</Alert>}
        {p && (
          <>
            <div className="stat-row mt-4" role="list">
              <div role="listitem">
                <small>Total photos</small>
                <strong>{total}</strong>
              </div>
              {LABELS.map(([k, label]) => (
                <div key={k} role="listitem">
                  <small>{label}</small>
                  <strong>{p.assets[k as keyof typeof p.assets] ?? 0}</strong>
                </div>
              ))}
              {p.active_uploads !== undefined && (
                <div role="listitem">
                  <small>Uploads in progress</small>
                  <strong>{p.active_uploads}</strong>
                </div>
              )}
            </div>
            <p className="mt-4 text-sm text-muted" role="status">
              {waiting > 0 ? `${waiting} photo${waiting === 1 ? ' is' : 's are'} still being prepared. This page refreshes by itself.` : 'Nothing is waiting.'}
              {(p.jobs.queued ?? 0) > 0 && ` ${p.jobs.queued} job${p.jobs.queued === 1 ? '' : 's'} waiting for the background worker.`}
              {!!p.oldest_queued_seconds && p.oldest_queued_seconds > 30 && ` The longest wait so far is ${wait(p.oldest_queued_seconds)}.`}
            </p>
            {p.worker && !workerDown && <p className="mt-1 text-sm text-muted">Processing service: running.</p>}
            <p className="mt-1 text-sm text-muted">
              Face matching is {p.face_search_enabled ? 'on' : 'off'} for this event
              {p.face_search_enabled ? ` · ${p.faces_indexed} face${p.faces_indexed === 1 ? '' : 's'} indexed` : ''}.
            </p>
          </>
        )}
      </Card>
      {failedCount > 0 && (
        <Card>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2 className="font-display text-lg font-semibold">Photos that need attention</h2>
            {canRetry && failed.data && failed.data.items.some((a) => a.status === 'failed') && (
              <Button size="sm" variant="secondary" loading={retryAll.isPending} onClick={() => retryAll.mutate(failed.data!.items.filter((a) => a.status === 'failed').map((a) => a.id))}>
                Try all again
              </Button>
            )}
          </div>
          {failed.data && (
            <ul className="mt-3 divide-y divide-line rounded-xl border border-line">
              {failed.data.items.map((a) => (
                <li key={a.id} className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 text-[15px]">
                  <span className="min-w-0">
                    <span className="block truncate">{a.original_filename}</span>
                    <span className="block text-sm text-muted">{a.status === 'quarantined' ? 'Held back: the file could not be read as a photo.' : failureText(a.failure_code)}</span>
                  </span>
                  {canRetry && a.status === 'failed' && (
                    <Button size="sm" variant="secondary" loading={retry.isPending && retry.variables === a.id} onClick={() => retry.mutate(a.id)}>
                      Try again
                    </Button>
                  )}
                </li>
              ))}
            </ul>
          )}
          {failed.data && failed.data.total > failed.data.items.length && (
            <p className="mt-2 text-sm text-muted">
              Showing {failed.data.items.length} of {failed.data.total}.{' '}
              <Link to="../photos?lib=failed" className="text-brand-700 underline">
                See all in the Photo Drive
              </Link>
            </p>
          )}
          {retry.error && <Alert className="mt-3">{retry.error.message}</Alert>}
        </Card>
      )}
    </div>
  )
}
