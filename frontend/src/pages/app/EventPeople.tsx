import { useInfiniteQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useMemo, useState } from 'react'
import { useOutletContext } from 'react-router'
import { peopleApi } from '../../api/photographer'
import type { EventItem, Person } from '../../api/types'
import { Alert, Button, Card, ConfirmDialog, Dialog, EmptyState, PageSpinner, SelectField, useToast } from '../../components/ui'

/** Distinct photos of one group, in the order their best faces were found. */
const photosOf = (p: Person) => [...new Set(p.faces.map((f) => f.asset_id))]

type Action = { kind: 'remove' | 'hide'; person: Person } | null

export default function EventPeople() {
  const { event } = useOutletContext<{ event: EventItem }>()
  const qc = useQueryClient()
  const toast = useToast()
  const [minFaces, setMinFaces] = useState(2)
  const [viewing, setViewing] = useState<Person | null>(null)
  const [action, setAction] = useState<Action>(null)

  const enabled = event.face_search_enabled && event.state === 'active'
  const q = useInfiniteQuery({
    queryKey: ['people', event.id, minFaces],
    initialPageParam: 0,
    enabled,
    queryFn: ({ pageParam }) => peopleApi.list(event.id, minFaces, pageParam),
    getNextPageParam: (last) => (last.items.length === last.limit ? last.offset + last.limit : undefined),
  })
  const people = useMemo(() => q.data?.pages.flatMap((p) => p.items) ?? [], [q.data])
  const head = q.data?.pages[0]

  const done = () => {
    qc.invalidateQueries({ queryKey: ['people', event.id] })
    qc.invalidateQueries({ queryKey: ['assets', event.id] })
    qc.invalidateQueries({ queryKey: ['processing', event.id] })
    setAction(null)
    setViewing(null)
  }
  const run = useMutation({
    mutationFn: async (a: NonNullable<Action>) => {
      const ids = a.person.faces.map((f) => f.id)
      if (a.kind === 'remove') {
        const r = await peopleApi.remove(event.id, ids)
        return `Deleted ${r.faces_removed} face template${r.faces_removed === 1 ? '' : 's'} from ${r.photos_affected} photo${r.photos_affected === 1 ? '' : 's'}.`
      }
      const r = await peopleApi.hide(event.id, ids)
      return `Hid ${r.photos_hidden} photo${r.photos_hidden === 1 ? '' : 's'} from guests.`
    },
    onSuccess: (message) => {
      done()
      toast.show(message, 'success')
    },
  })

  if (event.state !== 'active')
    return <EmptyState title="This event is archived">Archived events hold no face data. Restore the event in Settings to use People.</EmptyState>
  if (!event.face_search_enabled)
    return (
      <EmptyState title="Face matching is off">
        People groups faces that look alike, so it needs face matching. Turn it on in Settings (guests will be asked for consent before using it).
      </EmptyState>
    )

  return (
    <div className="space-y-5">
      <Card>
        <h2 className="font-display text-xl font-semibold">People in this event</h2>
        <p className="mt-1 max-w-3xl text-[15px] text-muted">
          Faces that look alike are grouped so you can answer a request like “please take me out” in one step. Nobody is named, nothing here is saved
          (groups are worked out each time you open this page) and only you can see it. Groups are suggestions: check “Photos” before you act.
        </p>
      </Card>

      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="w-60">
          <SelectField label="Show people in at least" value={String(minFaces)} onChange={(e) => setMinFaces(Number(e.target.value))}>
            <option value="1">1 photo (everyone)</option>
            <option value="2">2 photos</option>
            <option value="3">3 photos</option>
            <option value="5">5 photos</option>
          </SelectField>
        </div>
        {head && (
          <p className="text-sm text-muted" role="status" aria-live="polite">
            {head.faces} face{head.faces === 1 ? '' : 's'} found · {head.seen_once} seen only once
          </p>
        )}
      </div>

      {q.isPending && <PageSpinner label="Grouping faces" />}
      {q.error && <Alert>{q.error.message}</Alert>}
      {q.isSuccess && people.length === 0 && (
        <EmptyState title={head && head.faces > 0 ? 'No one appears that often' : 'No faces yet'}>
          {head && head.faces > 0
            ? 'Try “1 photo” to see everyone.'
            : 'Faces appear here once photos have been scanned. This can take a little while after uploading.'}
        </EmptyState>
      )}

      <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3" aria-label="People">
        {people.map((p, i) => (
          <li key={p.faces[0]?.id ?? i}>
            <Card className="h-full">
              <div className="flex gap-1.5" aria-hidden="true">
                {p.faces.slice(0, 4).map((f) => (
                  <img key={f.id} src={peopleApi.cropUrl(event.id, f.id, 96)} alt="" loading="lazy" className="size-16 flex-1 rounded-lg bg-line object-cover" />
                ))}
              </div>
              <p className="mt-3 font-medium">
                {p.photo_count} photo{p.photo_count === 1 ? '' : 's'}
                <span className="font-normal text-muted"> · {p.face_count} face{p.face_count === 1 ? '' : 's'}</span>
              </p>
              {p.truncated && <p className="mt-1 text-xs text-muted">Large group: actions apply to the first {p.faces.length} faces.</p>}
              <div className="mt-3 flex flex-wrap gap-2">
                <Button size="sm" variant="secondary" onClick={() => setViewing(p)} aria-label={`See the photos of person ${i + 1}`}>
                  Photos
                </Button>
                <Button size="sm" variant="secondary" onClick={() => setAction({ kind: 'hide', person: p })} aria-label={`Hide the photos of person ${i + 1} from guests`}>
                  Hide from guests…
                </Button>
                <Button size="sm" variant="danger" onClick={() => setAction({ kind: 'remove', person: p })} aria-label={`Delete the face data of person ${i + 1}`}>
                  Delete face data…
                </Button>
              </div>
            </Card>
          </li>
        ))}
      </ul>
      {q.hasNextPage && (
        <div className="flex justify-center">
          <Button variant="secondary" loading={q.isFetchingNextPage} onClick={() => void q.fetchNextPage()}>
            Show more
          </Button>
        </div>
      )}

      <Dialog open={viewing !== null} onClose={() => setViewing(null)} title="Photos of this person" size="lg" footer={<Button onClick={() => setViewing(null)}>Close</Button>}>
        {viewing && (
          <div>
            <p className="mb-3 text-sm text-muted">Check that these all show the same person before deleting anything.</p>
            <ul className="grid grid-cols-3 gap-2 sm:grid-cols-4 md:grid-cols-5">
              {photosOf(viewing)
                .slice(0, 60)
                .map((id) => (
                  <li key={id}>
                    <img src={`/api/assets/${id}/thumb`} alt="" loading="lazy" className="aspect-square w-full rounded-md bg-line object-cover" />
                  </li>
                ))}
            </ul>
            {photosOf(viewing).length > 60 && <p className="mt-2 text-sm text-muted">…and {photosOf(viewing).length - 60} more.</p>}
          </div>
        )}
      </Dialog>

      <ConfirmDialog
        open={action?.kind === 'remove'}
        title="Delete this person’s face data?"
        confirmLabel="Delete face data"
        danger
        busy={run.isPending}
        error={run.error?.message}
        onClose={() => setAction(null)}
        onConfirm={() => action && run.mutate(action)}
      >
        <p>
          The face templates of these {action?.person.face_count ?? 0} faces are deleted for good, and the event remembers only <em>where</em> each face was (a plain rectangle) so it
          isn’t picked up again if photos are re-scanned. The photos stay visible to guests.
        </p>
        <p>Guests’ saved “my photos” lists lose these photos. If you also want the photos gone from the gallery, hide them as well.</p>
      </ConfirmDialog>
      <ConfirmDialog
        open={action?.kind === 'hide'}
        title="Hide these photos from guests?"
        confirmLabel="Hide photos"
        busy={run.isPending}
        error={run.error?.message}
        onClose={() => setAction(null)}
        onConfirm={() => action && run.mutate(action)}
      >
        <p>
          The {action ? photosOf(action.person).length : 0} photos this person appears in disappear from every guest’s gallery. You still see them here and can show them again later.
          Face data is kept; use “Delete face data” to remove that.
        </p>
      </ConfirmDialog>
    </div>
  )
}
