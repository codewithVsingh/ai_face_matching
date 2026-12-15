import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useOutletContext } from 'react-router'
import { highlights as api } from '../../api/photographer'
import type { EventItem } from '../../api/types'
import { Alert, Badge, Button, EmptyState, PageSpinner, useToast } from '../../components/ui'

/** The photographer's chosen first photos for guests. Nothing is picked automatically. */
export default function EventHighlights() {
  const { event } = useOutletContext<{ event: EventItem }>()
  const qc = useQueryClient()
  const toast = useToast()
  const key = ['highlights', event.id]
  const q = useQuery({ queryKey: key, queryFn: () => api.list(event.id) })
  const done = (list: Awaited<ReturnType<typeof api.list>>) => qc.setQueryData(key, list)
  const remove = useMutation({
    mutationFn: (id: string) => api.remove(event.id, [id]),
    onSuccess: (l) => {
      done(l)
      qc.invalidateQueries({ queryKey: ['drive', event.id] })
      toast.show('Removed from highlights.', 'success')
    },
    onError: (e) => toast.show(e.message, 'error'),
  })
  const reorder = useMutation({
    mutationFn: (ids: string[]) => api.order(event.id, ids),
    onSuccess: done,
    onError: (e) => {
      toast.show(e.message, 'error')
      qc.invalidateQueries({ queryKey: key })
    },
  })
  if (q.isPending) return <PageSpinner />
  if (q.error) return <Alert>{q.error.message}</Alert>
  const items = q.data.items
  const move = (i: number, d: -1 | 1) => {
    const ids = items.map((x) => x.asset_id)
    const j = i + d
    if (j < 0 || j >= ids.length) return
    ;[ids[i], ids[j]] = [ids[j], ids[i]]
    reorder.mutate(ids)
  }
  return (
    <div className="space-y-5">
      <p className="max-w-2xl text-[15px] text-muted">
        Highlights are the photos guests see first on the event page. Add up to {q.data.max} from the{' '}
        <Link to="../photos?lib=highlights" className="text-brand-700 underline">Photo Drive</Link> (select photos, then <em>Add to highlights</em>). A highlight that is hidden, in the trash or not ready disappears
        from guest views by itself and comes back when the photo does.
      </p>
      {items.length === 0 ? (
        <EmptyState title="No highlights yet">Nothing is chosen automatically. Select your best photos in the Photo Drive to feature them.</EmptyState>
      ) : (
        <ol className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3" aria-label="Highlights in order">
          {items.map((h, i) => (
            <li key={h.asset_id} className="overflow-hidden rounded-xl border border-line bg-surface">
              <img src={h.thumb_url} alt={`Highlight ${i + 1}`} className="aspect-[4/3] w-full object-cover" loading="lazy" />
              <div className="space-y-2 p-3">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-sm font-medium">#{i + 1}</span>
                  {h.visible_to_guests ? <Badge tone="good">Visible to guests</Badge> : <Badge tone="warn">{h.reason ?? 'Not visible to guests'}</Badge>}
                </div>
                <p className="truncate text-xs text-muted">{h.original_filename}</p>
                <div className="flex flex-wrap gap-2">
                  <Button size="sm" variant="secondary" onClick={() => move(i, -1)} disabled={i === 0 || reorder.isPending} aria-label={`Move highlight ${i + 1} earlier`}>
                    Earlier
                  </Button>
                  <Button size="sm" variant="secondary" onClick={() => move(i, 1)} disabled={i === items.length - 1 || reorder.isPending} aria-label={`Move highlight ${i + 1} later`}>
                    Later
                  </Button>
                  <Button size="sm" variant="ghost" onClick={() => remove.mutate(h.asset_id)} disabled={remove.isPending} aria-label={`Remove highlight ${i + 1}`}>
                    Remove
                  </Button>
                </div>
              </div>
            </li>
          ))}
        </ol>
      )}
    </div>
  )
}
