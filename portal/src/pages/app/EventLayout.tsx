import { Link, NavLink, Outlet, useParams } from 'react-router'
import { Alert, Badge, Icon, PageSpinner, buttonClass } from '../../components/ui'
import { cn, formatDate } from '../../lib/format'
import { useEvent, useTrashCount } from './queries'

const tabs = [
  { to: '', label: 'Photos', end: true },
  { to: 'albums', label: 'Albums' },
  { to: 'people', label: 'People' },
  { to: 'sharing', label: 'Sharing' },
  { to: 'trash', label: 'Trash' },
  { to: 'settings', label: 'Settings' },
]

export default function EventLayout() {
  const { eventId = '' } = useParams()
  const event = useEvent(eventId)
  const trashCount = useTrashCount(eventId).data ?? 0
  if (event.isPending) return <PageSpinner />
  if (event.error || !event.data)
    return (
      <div className="space-y-4">
        <Alert>We couldn’t open that event. It may not exist, or it belongs to another account.</Alert>
        <Link to="/app/events" className="text-brand-700 underline">
          Back to your events
        </Link>
      </div>
    )
  const ev = event.data
  return (
    <>
      <nav aria-label="Breadcrumb" className="event-breadcrumb mb-2 text-sm text-muted">
        <Link to="/app/events" className="hover:underline">
          Events
        </Link>{' '}
        / <span aria-current="page">{ev.name}</span>
      </nav>
      <div className="event-heading">
        <span className="event-heading-mark">
          <Icon name="photo" />
        </span>
        <div className="event-heading-copy">
          <p className="section-eyebrow">EVENT GALLERY</p>
          <h1 className="font-display text-3xl font-semibold tracking-tight">{ev.name}</h1>
          <div className="event-heading-meta">
            {ev.event_date && <span className="text-muted">{formatDate(ev.event_date)}</span>}
            <span>{ev.asset_count} photos</span>
            {ev.state === 'archived' && <Badge tone="warn">Archived</Badge>}
            <Badge tone={ev.face_search_enabled ? 'accent' : 'neutral'}>
              Face matching {ev.face_search_enabled ? 'on' : 'off'}
            </Badge>
          </div>
        </div>
        <Link to="sharing" className={buttonClass('primary', 'md', 'event-share-action')}>
          <Icon name="share" />
          Share gallery
        </Link>
      </div>
      <nav aria-label="Event sections" className="section-tabs event-tabs">
        {tabs.map((t) => (
          <NavLink
            key={t.label}
            to={t.to}
            end={t.end}
            className={({ isActive }) => cn('whitespace-nowrap', isActive && 'is-active')}
          >
            <Icon
              name={
                t.label === 'Photos'
                  ? 'photo'
                  : t.label === 'Albums'
                    ? 'folder'
                    : t.label === 'People'
                      ? 'user'
                      : t.label === 'Sharing'
                        ? 'qr'
                        : t.label === 'Trash'
                          ? 'trash'
                          : 'settings'
              }
            />
            {t.label}
            {t.label === 'Trash' && trashCount > 0 && (
              <span className="ml-1 rounded-full bg-line px-1.5 text-xs" aria-label={`${trashCount} in the trash`}>
                {trashCount}
              </span>
            )}
          </NavLink>
        ))}
      </nav>
      <div className="event-content">
        <Outlet context={{ event: ev }} />
      </div>
    </>
  )
}
