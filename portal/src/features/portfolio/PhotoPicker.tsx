import { useQuery } from '@tanstack/react-query'
import { useMemo, useState } from 'react'
import { events } from '../../api/photographer'
import { Alert, Button, Dialog } from '../../components/ui'
import { cn } from '../../lib/format'
import { useAssets } from '../../pages/app/queries'

type Props = {
  open: boolean
  title: string
  onClose: () => void
  /** photos already chosen for this place: shown as taken, not offered again */
  taken: string[]
  /** how many more may be chosen here */
  room: number
  /** pick exactly one (a cover or share image) */
  single?: boolean
  onPick: (ids: string[]) => void
}

/**
 * Choose photos from the workspace's own events and galleries. Only photos that are ready and not hidden or in the
 * trash are offered: those are the only ones a portfolio is allowed to show. Nothing is chosen for you.
 */
export function PhotoPicker({ open, title, onClose, taken, room, single, onPick }: Props) {
  const list = useQuery({ queryKey: ['events'], queryFn: events.list, enabled: open })
  const [picked, setEventId] = useState('')
  const eventId = picked || list.data?.[0]?.id || ''
  const [chosen, setChosen] = useState<string[]>([])
  const takenSet = useMemo(() => new Set(taken), [taken])
  const limit = single ? 1 : room
  const toggle = (id: string) =>
    setChosen((c) => {
      if (single) return c[0] === id ? [] : [id]
      if (c.includes(id)) return c.filter((x) => x !== id)
      return c.length >= limit ? c : [...c, id]
    })

  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={title}
      size="xl"
      footer={
        <>
          <span className="mr-auto self-center text-sm text-muted" aria-live="polite">
            {single ? (chosen.length ? '1 photo chosen' : 'Choose a photo') : `${chosen.length} chosen${room < 1000 ? `, room for ${Math.max(0, room - chosen.length)} more` : ''}`}
          </span>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button disabled={chosen.length === 0} onClick={() => onPick(chosen)}>
            {single ? 'Use this photo' : `Add ${chosen.length || ''} photo${chosen.length === 1 ? '' : 's'}`.replace('  ', ' ')}
          </Button>
        </>
      }
    >
      <p className="mb-3 text-sm text-muted">
        Only photos you choose appear on your portfolio, in web size and without any face data. Hidden photos and photos in the trash are not offered, and a photo you hide or trash later disappears from the page.
      </p>
      {list.error && <Alert>{list.error.message}</Alert>}
      {list.data && list.data.length === 0 && <p className="text-sm text-muted">There are no events or galleries yet. Create one and upload photos first.</p>}
      {list.data && list.data.length > 0 && (
        <label className="mb-3 block text-sm font-medium">
          From
          <select className="select-control mt-1.5 h-11 w-full rounded-lg border border-line-strong bg-surface pl-3 pr-9 text-[15px] sm:w-80" value={eventId} onChange={(e) => setEventId(e.target.value)}>
            {list.data.map((ev) => (
              <option key={ev.id} value={ev.id}>
                {ev.name}
                {ev.kind === 'gallery' ? ' (gallery)' : ''}
              </option>
            ))}
          </select>
        </label>
      )}
      {eventId && <PickerGrid eventId={eventId} chosen={chosen} taken={takenSet} limit={limit} single={single} onToggle={toggle} />}
    </Dialog>
  )
}

/** The photos of one event or gallery. It only exists once an event is chosen, so nothing is requested for "no event". */
function PickerGrid({ eventId, chosen, taken, limit, single, onToggle }: { eventId: string; chosen: string[]; taken: Set<string>; limit: number; single?: boolean; onToggle: (id: string) => void }) {
  const photos = useAssets(eventId, { status: 'ready' }, {})
  const items = useMemo(() => photos.data?.pages.flatMap((p) => p.items).filter((a) => a.status === 'ready' && !a.deleted && !a.hidden) ?? [], [photos.data])
  return (
    <>
      {photos.isPending && <p className="text-sm text-muted">Loading photos…</p>}
      {photos.error && <Alert>{photos.error.message}</Alert>}
      {!photos.isPending && items.length === 0 && <p className="rounded-lg border border-dashed border-line-strong p-6 text-center text-sm text-muted">There are no photos here that can be shown. Photos must be ready and not hidden.</p>}
      <div className="grid grid-cols-3 gap-1.5 sm:grid-cols-5 lg:grid-cols-7" role="group" aria-label="Available photos">
        {items.map((a, i) => {
          const on = chosen.includes(a.id)
          const used = taken.has(a.id)
          return (
            <button
              key={a.id}
              type="button"
              aria-pressed={on}
              aria-label={`Photo ${i + 1}${used ? ' (already added)' : ''}`}
              disabled={used || (!on && !single && chosen.length >= limit)}
              onClick={() => onToggle(a.id)}
              className={cn('relative aspect-square overflow-hidden rounded-lg border-2 disabled:opacity-40', on ? 'border-brand-600' : 'border-transparent')}
            >
              <img src={a.thumb_url} alt="" loading="lazy" className="size-full object-cover" />
              {on && <span aria-hidden="true" className="absolute right-1 top-1 grid size-5 place-items-center rounded-full bg-brand-600 text-xs text-white">✓</span>}
            </button>
          )
        })}
      </div>
      {photos.hasNextPage && (
        <div className="mt-3 text-center">
          <Button variant="secondary" size="sm" loading={photos.isFetchingNextPage} onClick={() => photos.fetchNextPage()}>
            Show more photos
          </Button>
        </div>
      )}
    </>
  )
}
