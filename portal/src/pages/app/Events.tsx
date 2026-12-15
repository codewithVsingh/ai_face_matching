import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router'
import { events } from '../../api/photographer'
import {
  Alert,
  Badge,
  Button,
  Card,
  Dialog,
  EmptyState,
  Icon,
  PageHeader,
  PageSpinner,
  PermissionDenied,
  SelectField,
  TextField,
} from '../../components/ui'
import { formatBytes, formatDate } from '../../lib/format'
import { useAccountUsage } from '../../lib/account'
import { useActiveWorkspace } from '../../lib/workspace'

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
        <TextField
          label="Event name"
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder="Priya & Arjun’s wedding"
          required
          maxLength={200}
          autoFocus
        />
        <TextField
          label="Date (optional)"
          type="date"
          value={date}
          onChange={(e) => setDate(e.target.value)}
        />
        <p className="text-sm text-muted">
          Face matching starts switched off. You can turn it on later in the event’s settings.
        </p>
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
  const { active, can } = useActiveWorkspace()
  const canWrite = can('events.write')
  const [params] = useSearchParams()
  const [creating, setCreating] = useState(params.get('new') === '1' && canWrite)
  const list = useQuery({ queryKey: ['events'], queryFn: events.list })
  const usage = useAccountUsage()
  const [search, setSearch] = useState('')
  const [state, setState] = useState('all')
  const visible = list.data?.filter(
    (ev) =>
      (state === 'all' || ev.state === state) &&
      ev.name.toLocaleLowerCase().includes(search.trim().toLocaleLowerCase()),
  )
  return (
    <>
      <PageHeader
        title="Your events"
        subtitle="Each event has its own photos, links and settings."
        actions={
          canWrite && (
            <Button onClick={() => setCreating(true)} icon={<Icon name="plus" />}>
              New event
            </Button>
          )
        }
      />
      {active && !canWrite && (
        <PermissionDenied title={`Events are not available to the ${active.role_label ?? active.role} role yet`}>
          You are a member of {active.org_name}, but event access is not assigned to you. Assigning individual events
          to collaborators and event organisers is planned for a later update, so until then only owners, admins and
          photographers see events.
        </PermissionDenied>
      )}
      {canWrite && (<>
      <div className="workspace-metrics">
        {[
          ['Events', list.data?.length, 'grid'],
          ['Photographs', list.data?.reduce((n, e) => n + e.asset_count, 0), 'photo'],
          ['Active events', list.data?.filter((e) => e.state === 'active').length, 'folder'],
          [
            'Storage used',
            usage.data ? formatBytes(usage.data.total_bytes) : usage.error ? 'Unavailable' : undefined,
            'storage',
          ],
        ].map(([label, value, icon]) => (
          <div className="metric" key={label}>
            <span className="metric-icon">
              <Icon name={icon as 'grid' | 'photo' | 'folder' | 'storage'} />
            </span>
            <span>
              <small>{label}</small>
              <strong>{value ?? '—'}</strong>
            </span>
          </div>
        ))}
      </div>
      <div className="collection-toolbar">
        <div>
          <h2>Your collections</h2>
          <p>Every event, from first upload to final delivery.</p>
        </div>
        <div className="collection-filters">
          <TextField
            label="Search events"
            type="search"
            placeholder="Find an event…"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
          <SelectField label="Event status" value={state} onChange={(e) => setState(e.target.value)}>
            <option value="all">All events</option>
            <option value="active">Active events</option>
            <option value="archived">Archived events</option>
          </SelectField>
        </div>
      </div>
      {list.isPending && <PageSpinner />}
      {list.error && <Alert>{list.error.message}</Alert>}
      {list.data?.length === 0 && (
        <EmptyState
          title="No events yet"
          action={<Button onClick={() => setCreating(true)}>Create your first event</Button>}
        >
          An event holds the photos you upload, the links you share with guests, and the face-matching
          setting.
        </EmptyState>
      )}
      {list.data && list.data.length > 0 && visible?.length === 0 && (
        <EmptyState title="No matching events">Try another name or change the status filter.</EmptyState>
      )}
      <ul className="event-grid grid gap-5 sm:grid-cols-2 xl:grid-cols-3">
        {visible?.map((ev) => (
          <li key={ev.id}>
            <Link
              to={`/app/events/${ev.id}`}
              className="block h-full rounded-2xl focus-visible:outline-offset-4"
            >
              <Card className="event-card h-full transition-shadow hover:shadow-md">
                <div className="event-card-art">
                  <span>
                    <Icon name="folder" />
                  </span>
                  <span className="event-card-date">
                    {ev.event_date ? formatDate(ev.event_date) : 'Date to be confirmed'}
                  </span>
                </div>
                <div className="flex items-start justify-between gap-2">
                  <h2 className="font-display text-xl font-semibold leading-snug">{ev.name}</h2>
                  {ev.state === 'archived' && <Badge tone="warn">Archived</Badge>}
                </div>
                <p className="mt-2 text-sm text-muted">Your event gallery</p>
                <div className="mt-5 flex flex-wrap items-center gap-2 text-sm">
                  <Badge>
                    {ev.asset_count} photo{ev.asset_count === 1 ? '' : 's'}
                  </Badge>
                  <Badge tone={ev.face_search_enabled ? 'accent' : 'neutral'}>
                    Face matching {ev.face_search_enabled ? 'on' : 'off'}
                  </Badge>
                </div>
                <div className="event-card-footer">
                  <span>Open event</span>
                  <Icon name="arrow" />
                </div>
              </Card>
            </Link>
          </li>
        ))}
      </ul>
      </>)}
      <NewEventDialog open={creating} onClose={() => setCreating(false)} />
    </>
  )
}
