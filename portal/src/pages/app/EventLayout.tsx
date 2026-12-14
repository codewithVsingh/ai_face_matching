import { Link, NavLink, Outlet, useParams } from 'react-router'
import { Alert, Badge, PageSpinner } from '../../components/ui'
import { cn, formatDate } from '../../lib/format'
import { useEvent } from './queries'

const tabs = [
  { to: '', label: 'Photos', end: true },
  { to: 'albums', label: 'Albums' },
  { to: 'people', label: 'People' },
  { to: 'sharing', label: 'Sharing' },
  { to: 'settings', label: 'Settings' },
]

export default function EventLayout() {
  const { eventId = '' } = useParams()
  const event = useEvent(eventId)
  if (event.isPending) return <PageSpinner />
  if (event.error || !event.data)
    return (
      <div className="space-y-4">
        <Alert>We couldn’t open that event. It may not exist, or it belongs to another account.</Alert>
        <Link to="/app" className="text-brand-700 underline">
          Back to your events
        </Link>
      </div>
    )
  const ev = event.data
  return (
    <>
      <nav aria-label="Breadcrumb" className="mb-2 text-sm text-muted">
        <Link to="/app" className="hover:underline">
          Events
        </Link>{' '}
        / <span aria-current="page">{ev.name}</span>
      </nav>
      <div className="mb-5 flex flex-wrap items-center gap-3">
        <h1 className="font-display text-3xl font-semibold tracking-tight">{ev.name}</h1>
        {ev.event_date && <span className="text-muted">{formatDate(ev.event_date)}</span>}
        {ev.state === 'archived' && <Badge tone="warn">Archived</Badge>}
        <Badge tone={ev.face_search_enabled ? 'accent' : 'neutral'}>Face matching {ev.face_search_enabled ? 'on' : 'off'}</Badge>
      </div>
      <nav aria-label="Event sections" className="mb-6 flex gap-1 overflow-x-auto overflow-y-hidden border-b border-line">
        {tabs.map((t) => (
          <NavLink
            key={t.label}
            to={t.to}
            end={t.end}
            className={({ isActive }) =>
              cn(
                '-mb-px whitespace-nowrap border-b-2 px-4 py-2.5 text-[15px]',
                isActive ? 'border-brand-600 font-semibold' : 'border-transparent text-muted hover:text-ink',
              )
            }
          >
            {t.label}
          </NavLink>
        ))}
      </nav>
      <Outlet context={{ event: ev }} />
    </>
  )
}
