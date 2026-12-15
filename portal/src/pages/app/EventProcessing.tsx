import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useOutletContext } from 'react-router'
import { assets } from '../../api/photographer'
import type { EventItem } from '../../api/types'
import { Alert, Button, Card, SectionHeading, Skeleton } from '../../components/ui'
import { can } from '../../lib/events'
import { pendingCount, useProcessing } from './queries'

const LABELS: [string, string][] = [
  ['ready', 'Ready'],
  ['processing', 'Being prepared'],
  ['uploaded', 'Waiting to be prepared'],
  ['failed', 'Could not be processed'],
  ['quarantined', 'Held back for safety'],
]

export default function EventProcessing() {
  const { event } = useOutletContext<{ event: EventItem }>()
  const qc = useQueryClient()
  const proc = useProcessing(event.id)
  const p = proc.data
  const failed = useQuery({
    queryKey: ['assets', event.id, 'failed-list'],
    queryFn: () => assets.page(event.id, { status: 'failed' }, 0, 20),
    enabled: (p?.assets.failed ?? 0) > 0,
  })
  const retry = useMutation({
    mutationFn: (id: string) => assets.retry(id),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['processing', event.id] })
      qc.invalidateQueries({ queryKey: ['assets', event.id] })
    },
  })
  return (
    <div className="grid max-w-3xl gap-6">
      <Card>
        <SectionHeading icon="activity" title="Photo processing">
          Every upload is checked and turned into a thumbnail and a preview before guests can see it.
        </SectionHeading>
        {proc.isPending && <Skeleton lines={3} />}
        {proc.error && <Alert className="mt-3">{proc.error.message}</Alert>}
        {p && (
          <>
            <div className="stat-row mt-4" role="list">
              {LABELS.map(([k, label]) => (
                <div key={k} role="listitem">
                  <small>{label}</small>
                  <strong>{p.assets[k as keyof typeof p.assets] ?? 0}</strong>
                </div>
              ))}
            </div>
            <p className="mt-4 text-sm text-muted" role="status">
              {pendingCount(p) > 0
                ? `${pendingCount(p)} photo${pendingCount(p) === 1 ? ' is' : 's are'} still being prepared. This page refreshes by itself.`
                : 'Nothing is waiting.'}
              {(p.jobs.queued ?? 0) > 0 && ` ${p.jobs.queued} job${p.jobs.queued === 1 ? '' : 's'} waiting for the background worker.`}
            </p>
            <p className="mt-1 text-sm text-muted">
              Face matching is {p.face_search_enabled ? 'on' : 'off'} for this event
              {p.face_search_enabled ? ` · ${p.faces_indexed} face${p.faces_indexed === 1 ? '' : 's'} indexed` : ''}.
            </p>
          </>
        )}
      </Card>
      {(p?.assets.failed ?? 0) > 0 && (
        <Card>
          <h2 className="font-display text-lg font-semibold">Photos that need attention</h2>
          {failed.data && (
            <ul className="mt-3 divide-y divide-line rounded-xl border border-line">
              {failed.data.items.map((a) => (
                <li key={a.id} className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 text-[15px]">
                  <span>
                    {a.original_filename}
                    <span className="block text-sm text-muted">{a.failure_reason ?? a.failure_code ?? 'Processing failed'}</span>
                  </span>
                  {can(event, 'assets.write') && (
                    <Button size="sm" variant="secondary" loading={retry.isPending && retry.variables === a.id} onClick={() => retry.mutate(a.id)}>
                      Try again
                    </Button>
                  )}
                </li>
              ))}
            </ul>
          )}
          {retry.error && <Alert className="mt-3">{retry.error.message}</Alert>}
        </Card>
      )}
    </div>
  )
}
