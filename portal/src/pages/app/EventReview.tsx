import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useOutletContext } from 'react-router'
import { reviewApi } from '../../api/billing'
import type { EventItem } from '../../api/types'
import { Alert, Button, EmptyState, ErrorState, PageSpinner, useToast } from '../../components/ui'
import { formatDateTime } from '../../lib/format'

/**
 * Phase 22 (P11-8): photos that collaborators and organizers uploaded while this event asks for approval first.
 * They stay hidden from guests until someone with the right approves them; a rejected photo goes to the trash,
 * where it can be restored (it then waits here again, it never goes live by itself).
 */
export default function EventReview() {
  const { event } = useOutletContext<{ event: EventItem }>()
  const qc = useQueryClient()
  const toast = useToast()
  const q = useQuery({ queryKey: ['review', event.id], queryFn: () => reviewApi.state(event.id), refetchInterval: 30_000 })
  const [picked, setPicked] = useState<Set<string>>(new Set())
  const done = (msg: string) => {
    toast.show(msg, 'success')
    setPicked(new Set())
    void qc.invalidateQueries({ queryKey: ['review', event.id] })
    void qc.invalidateQueries({ queryKey: ['event', event.id] })
    void qc.invalidateQueries({ queryKey: ['assets', event.id] })
  }
  const approve = useMutation({ mutationFn: (b: { ids?: string[]; all?: boolean }) => reviewApi.approve(event.id, b), onSuccess: (r) => done(`${r.approved} approved. Guests can see them now.`) })
  const reject = useMutation({ mutationFn: (b: { ids?: string[]; all?: boolean }) => reviewApi.reject(event.id, b), onSuccess: (r) => done(`${r.rejected} moved to the trash.`) })
  if (q.isPending) return <PageSpinner />
  if (q.error || !q.data) return <ErrorState message={q.error?.message} onRetry={() => q.refetch()} />
  const { items, pending, enabled } = q.data
  const ids = [...picked]
  const toggle = (id: string) =>
    setPicked((s) => {
      const n = new Set(s)
      if (n.has(id)) n.delete(id)
      else n.add(id)
      return n
    })
  const busy = approve.isPending || reject.isPending
  return (
    <div className="space-y-4">
      <div>
        <h2 className="font-display text-xl font-semibold">Needs approval</h2>
        <p className="text-sm text-muted">
          {enabled
            ? 'New photos from collaborators and organizers wait here, and so does every photo a guest adds. Guests cannot see them until you approve them.'
            : 'Approval is switched off for team uploads, so those go live straight away. Photos guests add always wait here, and so do photos still waiting from before.'}
        </p>
      </div>
      {(approve.error || reject.error) && <Alert>{(approve.error ?? reject.error)?.message}</Alert>}
      {items.length === 0 ? (
        <EmptyState title="Nothing is waiting">When a collaborator or organizer uploads photos, or a guest adds photos through a link that allows it, they appear here for you to approve or reject.</EmptyState>
      ) : (
        <>
          <div className="flex flex-wrap items-center gap-2">
            <Button disabled={busy || ids.length === 0} loading={approve.isPending} onClick={() => approve.mutate({ ids })}>Approve {ids.length || ''}</Button>
            <Button variant="secondary" disabled={busy || ids.length === 0} loading={reject.isPending} onClick={() => reject.mutate({ ids })}>Reject {ids.length || ''}</Button>
            <span className="mx-1 text-sm text-muted">or</span>
            <Button variant="secondary" disabled={busy} onClick={() => approve.mutate({ all: true })}>Approve all {pending}</Button>
          </div>
          <ul role="list" className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
            {items.map((i) => (
              <li key={i.id}>
                <label className={`block cursor-pointer overflow-hidden rounded-xl border-2 bg-surface ${picked.has(i.id) ? 'border-brand-600' : 'border-line'}`}>
                  <img src={i.thumb_url} alt={i.filename} loading="lazy" className="aspect-[4/3] w-full object-cover" />
                  <span className="flex items-start gap-2 p-2 text-xs">
                    <input type="checkbox" className="mt-0.5" checked={picked.has(i.id)} onChange={() => toggle(i.id)} aria-label={`Choose ${i.filename}`} />
                    <span className="min-w-0">
                      <span className="block truncate font-medium">{i.filename}</span>
                      <span className="block text-muted">{i.uploaded_by ?? 'A team member'} · {formatDateTime(i.uploaded_at)}</span>
                    </span>
                  </span>
                </label>
              </li>
            ))}
          </ul>
          {pending > items.length && <p className="text-sm text-muted">Showing the first {items.length} of {pending}. Decide these and the rest appear.</p>}
        </>
      )}
    </div>
  )
}
