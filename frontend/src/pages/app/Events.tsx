import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { events } from '../../api/photographer'
import { Alert, Badge, Button, Card, Dialog, EmptyState, PageHeader, PageSpinner, TextField } from '../../components/ui'
import { formatDate } from '../../lib/format'

function NewEventDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const qc = useQueryClient()
  const navigate = useNavigate()
  const [name, setName] = useState('')
  const [date, setDate] = useState('')
  const create = useMutation({
    mutationFn: () => events.create({ name: name.trim(), event_date: date || null }),
    onSuccess: (ev) => {
      qc.invalidateQueries({ queryKey: ['events'] })
      onClose()
      setName('')
      setDate('')
      navigate(`/app/events/${ev.id}`)
    },
  })
  return (
    <Dialog open={open} onClose={onClose} title="New event" size="sm">
      <form
        onSubmit={(e) => {
          e.preventDefault()
          create.mutate()
        }}
        className="space-y-4"
      >
        <TextField label="Event name" value={name} onChange={(e) => setName(e.target.value)} placeholder="Priya & Arjun’s wedding" required maxLength={200} autoFocus />
        <TextField label="Date (optional)" type="date" value={date} onChange={(e) => setDate(e.target.value)} />
        <p className="text-sm text-muted">Face matching starts switched off. You can turn it on later in the event’s settings.</p>
        {create.error && <Alert>{create.error.message}</Alert>}
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" loading={create.isPending} disabled={!name.trim()}>
            Create event
          </Button>
        </div>
      </form>
    </Dialog>
  )
}

export default function Events() {
  const [creating, setCreating] = useState(false)
  const list = useQuery({ queryKey: ['events'], queryFn: events.list })
  return (
    <>
      <PageHeader
        title="Your events"
        subtitle="Each event has its own photos, links and settings."
        actions={<Button onClick={() => setCreating(true)}>New event</Button>}
      />
      {list.isPending && <PageSpinner />}
      {list.error && <Alert>{list.error.message}</Alert>}
      {list.data?.length === 0 && (
        <EmptyState title="No events yet" action={<Button onClick={() => setCreating(true)}>Create your first event</Button>}>
          An event holds the photos you upload, the links you share with guests, and the face-matching setting.
        </EmptyState>
      )}
      <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {list.data?.map((ev) => (
          <li key={ev.id}>
            <Link to={`/app/events/${ev.id}`} className="block h-full rounded-2xl focus-visible:outline-offset-4">
              <Card className="h-full transition-shadow hover:shadow-md">
                <div className="flex items-start justify-between gap-2">
                  <h2 className="font-display text-xl font-semibold leading-snug">{ev.name}</h2>
                  {ev.state === 'archived' && <Badge tone="warn">Archived</Badge>}
                </div>
                <p className="mt-1 text-sm text-muted">{ev.event_date ? formatDate(ev.event_date) : 'No date set'}</p>
                <div className="mt-5 flex flex-wrap items-center gap-2 text-sm">
                  <Badge>{ev.asset_count} photo{ev.asset_count === 1 ? '' : 's'}</Badge>
                  <Badge tone={ev.face_search_enabled ? 'accent' : 'neutral'}>
                    Face matching {ev.face_search_enabled ? 'on' : 'off'}
                  </Badge>
                </div>
              </Card>
            </Link>
          </li>
        ))}
      </ul>
      <NewEventDialog open={creating} onClose={() => setCreating(false)} />
    </>
  )
}
