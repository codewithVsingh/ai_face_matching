import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useMemo, useState } from 'react'
import { Link } from 'react-router'
import { events } from '../../api/photographer'
import type { EventItem } from '../../api/types'
import {
  Alert,
  Badge,
  Button,
  Card,
  ConfirmDialog,
  EmptyState,
  Icon,
  Menu,
  PageHeader,
  PageSpinner,
  PermissionDenied,
  SelectField,
  TextField,
  buttonClass,
  useToast,
} from '../../components/ui'
import { useAccountUsage } from '../../lib/account'
import { can as eventCan, dateRange, eventStatus, eventTypeLabel } from '../../lib/events'
import type { EventStatus } from '../../lib/events'
import { formatBytes, formatDate } from '../../lib/format'
import { PlanLimitNotice, planLimitOf } from '../../lib/plan'
import { useActiveWorkspace } from '../../lib/workspace'
import { EventCover, StatusBadge } from '../../features/events/EventBits'

type Sort = 'recent' | 'date-new' | 'date-old' | 'name'
type View = 'grid' | 'list'
const VIEW_KEY = 'afm.events.view'

const activityOf = (e: EventItem) => e.last_activity_at ?? e.created_at

export default function Events() {
  const { active, can } = useActiveWorkspace()
  const canCreate = can('events.create')
  const canWrite = canCreate || can('events.write')
  const qc = useQueryClient()
  const toast = useToast()
  const all = useQuery({ queryKey: ['events'], queryFn: events.list })
  // standalone galleries have their own page; this page is for events
  const eventRows = useMemo(() => all.data?.filter((e) => (e.kind ?? 'event') === 'event'), [all.data])
  const list = { data: eventRows, isPending: all.isPending, error: all.error }
  const usage = useAccountUsage()
  const [search, setSearch] = useState('')
  const [status, setStatus] = useState<'all' | EventStatus>('all')
  const [sort, setSort] = useState<Sort>('recent')
  const [view, setView] = useState<View>(() => {
    try {
      return localStorage.getItem(VIEW_KEY) === 'list' ? 'list' : 'grid'
    } catch {
      return 'grid'
    }
  })
  const [archiving, setArchiving] = useState<EventItem | null>(null)
  const chooseView = (v: View) => {
    setView(v)
    try {
      localStorage.setItem(VIEW_KEY, v)
    } catch {
      /* ignore */
    }
  }
  const setState = useMutation({
    mutationFn: ({ id, state }: { id: string; state: 'active' | 'archived' }) => events.patch(id, { state }),
    onSuccess: (ev) => {
      qc.invalidateQueries({ queryKey: ['events'] })
      qc.invalidateQueries({ queryKey: ['dashboard'] })
      qc.setQueryData(['event', ev.id], ev)
      toast.show(ev.state === 'archived' ? `“${ev.name}” was archived.` : `“${ev.name}” was restored. It is not published until you share a link.`, 'success')
      setArchiving(null)
    },
  })
  const visible = useMemo(() => {
    const q = search.trim().toLocaleLowerCase()
    const rows = (list.data ?? []).filter(
      (ev) =>
        (status === 'all' || eventStatus(ev) === status) &&
        [ev.name, ev.location, eventTypeLabel(ev.event_type)].some((f) => (f ?? '').toLocaleLowerCase().includes(q)),
    )
    const byDate = (a: EventItem, b: EventItem) => (a.event_date ?? '').localeCompare(b.event_date ?? '')
    return [...rows].sort((a, b) =>
      sort === 'name'
        ? a.name.localeCompare(b.name)
        : sort === 'date-new'
          ? byDate(b, a) || a.name.localeCompare(b.name)
          : sort === 'date-old'
            ? // events without a date go last when sorting oldest first
              (a.event_date ? 0 : 1) - (b.event_date ? 0 : 1) || byDate(a, b)
            : activityOf(b).localeCompare(activityOf(a)),
    )
  }, [list.data, search, status, sort])
  const total = list.data?.length ?? 0

  const menu = (ev: EventItem) =>
    eventCan(ev, 'event.edit') || canWrite ? (
      <Menu
        label={`Actions for ${ev.name}`}
        trigger={
          <span className="inline-flex items-center gap-1.5 font-medium text-ink">
            <Icon name="more" className="size-3.5" />
            <span>Actions</span>
          </span>
        }
        align="end"
        className="event-card-menu"
      >
        {({ close }) => (
          <div className="grid">
            <Link to={`/app/events/${ev.id}/settings`} onClick={close} className="px-3 py-2 text-sm hover:bg-paper">
              Edit details
            </Link>
            {eventCan(ev, 'event.edit') && ev.state === 'active' && (
              <button className="px-3 py-2 text-left text-sm hover:bg-paper" onClick={() => { close(); setArchiving(ev) }}>
                Archive…
              </button>
            )}
            {eventCan(ev, 'event.edit') && ev.state === 'archived' && (
              <button className="px-3 py-2 text-left text-sm hover:bg-paper" onClick={() => { close(); setState.mutate({ id: ev.id, state: 'active' }) }}>
                Restore
              </button>
            )}
          </div>
        )}
      </Menu>
    ) : null

  const meta = (ev: EventItem) =>
    [eventTypeLabel(ev.event_type), dateRange(ev, formatDate) ?? 'Date to be confirmed', ev.location].filter(Boolean).join(' · ')

  return (
    <>
      <PageHeader
        title="Your events"
        subtitle="Each event has its own photos, albums, team and links."
        actions={
          canCreate && (
            <Link to="/app/events/new" className={buttonClass('primary')}>
              <Icon name="plus" /> New event
            </Link>
          )
        }
      />
      {active && !canCreate && list.data?.length === 0 && (
        <PermissionDenied title="No events are ready to show yet">
          As a {active.role_label ?? active.role} in {active.org_name}, creating or viewing events depends on the permissions and assignments granted by the Studio owner.
        </PermissionDenied>
      )}
      {canWrite && (
        <div className="workspace-metrics">
          {[
            ['Events', list.data?.length, 'grid'],
            ['Photographs', list.data?.reduce((n, e) => n + e.asset_count, 0), 'photo'],
            ['Published', list.data?.filter((e) => eventStatus(e) === 'published').length, 'share'],
            ['Storage used', usage.data ? formatBytes(usage.data.total_bytes) : usage.error ? 'Unavailable' : undefined, 'storage'],
          ].map(([label, value, icon]) => (
            <div className="metric" key={label}>
              <span className="metric-icon">
                <Icon name={icon as 'grid' | 'photo' | 'share' | 'storage'} />
              </span>
              <span>
                <small>{label}</small>
                <strong>{value ?? '—'}</strong>
              </span>
            </div>
          ))}
        </div>
      )}
      {total > 0 && (
        <div className="events-toolbar">
          <div className="collection-filters">
            <TextField label="Search events" type="search" placeholder="Name, place or type…" value={search} onChange={(e) => setSearch(e.target.value)} />
            <SelectField label="Status" value={status} onChange={(e) => setStatus(e.target.value as 'all' | EventStatus)}>
              <option value="all">All events</option>
              <option value="published">Published</option>
              <option value="unpublished">Not published</option>
              <option value="archived">Archived</option>
            </SelectField>
            <SelectField label="Sort by" value={sort} onChange={(e) => setSort(e.target.value as Sort)}>
              <option value="recent">Recent activity</option>
              <option value="date-new">Event date, newest first</option>
              <option value="date-old">Event date, oldest first</option>
              <option value="name">Name</option>
            </SelectField>
          </div>
          <div className="view-toggle" role="group" aria-label="Layout">
            <button type="button" aria-pressed={view === 'grid'} onClick={() => chooseView('grid')}>
              <Icon name="grid" /> Grid
            </button>
            <button type="button" aria-pressed={view === 'list'} onClick={() => chooseView('list')}>
              <Icon name="menu" /> List
            </button>
          </div>
        </div>
      )}
      {list.isPending && <PageSpinner />}
      {list.error && <Alert>{list.error.message}</Alert>}
      {setState.error && (planLimitOf(setState.error) ? <PlanLimitNotice error={setState.error} className="mb-4" /> : <Alert className="mb-4">{setState.error.message}</Alert>)}
      {canWrite && list.data?.length === 0 && (
        <EmptyState title="No events yet" action={<Link to="/app/events/new" className={buttonClass('primary')}>Create your first event</Link>}>
          An event holds the photos you upload, the albums, your team and the links you share with guests.
        </EmptyState>
      )}
      {total > 0 && visible.length === 0 && <EmptyState title="No matching events">Try another word or change the filters.</EmptyState>}
      {view === 'grid' ? (
        <ul className="event-grid grid gap-5 sm:grid-cols-2 xl:grid-cols-3">
          {visible.map((ev) => (
            <li key={ev.id} className="event-card-wrap">
              {menu(ev)}
              <Link to={`/app/events/${ev.id}`} className="block h-full rounded-2xl focus-visible:outline-offset-4">
                <Card className="event-card h-full transition-shadow hover:shadow-md">
                  <EventCover ev={ev} />
                  <div className="flex items-start justify-between gap-2">
                    <h2 className="font-display text-xl font-semibold leading-snug">{ev.name}</h2>
                  </div>
                  <p className="event-meta">{meta(ev)}</p>
                  <div className="mt-4 flex flex-wrap items-center gap-2 text-sm">
                    <StatusBadge ev={ev} />
                    <Badge>
                      {ev.asset_count} photo{ev.asset_count === 1 ? '' : 's'}
                    </Badge>
                    <Badge>
                      {ev.album_count ?? 0} album{ev.album_count === 1 ? '' : 's'}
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
      ) : (
        <ul className="event-list">
          {visible.map((ev) => (
            <li key={ev.id} className="event-row">
              <EventCover ev={ev} className="event-row-cover" />
              <div className="min-w-0">
                <h2 className="truncate">
                  <Link to={`/app/events/${ev.id}`} className="hover:underline">
                    {ev.name}
                  </Link>
                </h2>
                <p className="event-meta truncate">{meta(ev)}</p>
              </div>
              <div className="event-row-actions">
                <StatusBadge ev={ev} />
                <Badge>{ev.asset_count} photos</Badge>
                <Badge>{ev.album_count ?? 0} albums</Badge>
                <span className="text-xs text-muted">Active {formatDate(activityOf(ev))}</span>
                {eventCan(ev, 'event.edit') && ev.state === 'active' && (
                  <Button size="sm" variant="secondary" onClick={() => setArchiving(ev)}>
                    Archive…
                  </Button>
                )}
                {eventCan(ev, 'event.edit') && ev.state === 'archived' && (
                  <Button size="sm" variant="secondary" onClick={() => setState.mutate({ id: ev.id, state: 'active' })}>
                    Restore
                  </Button>
                )}
                {eventCan(ev, 'event.edit') && (
                  <Link to={`/app/events/${ev.id}/settings`} className={buttonClass('ghost', 'sm')}>
                    Edit details
                  </Link>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
      <ConfirmDialog
        open={!!archiving}
        onClose={() => setArchiving(null)}
        title={`Archive “${archiving?.name ?? ''}”?`}
        confirmLabel="Archive event"
        busy={setState.isPending}
        onConfirm={() => archiving && setState.mutate({ id: archiving.id, state: 'archived' })}
      >
        <p>
          Guest links stop working, new uploads are switched off and this event’s face templates are deleted. Your photos
          are kept, and you can restore the event at any time. Restoring does not publish it again.
        </p>
      </ConfirmDialog>
    </>
  )
}
