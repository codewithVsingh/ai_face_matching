import { Link, NavLink, Outlet, useParams } from 'react-router'
import { Alert, Icon, PageSpinner, buttonClass } from '../../components/ui'
import type { IconName } from '../../components/ui'
import { StatusBadge } from '../../features/events/EventBits'
import { UploadCenter } from '../../features/upload/UploadCenter'
import { UploadProvider } from '../../features/upload/UploadContext'
import { can, dateRange, eventTypeLabel } from '../../lib/events'
import { cn, formatDate } from '../../lib/format'
import { useEvent, useRemovalCount, useTrashCount } from './queries'

type Item = { to: string; label: string; icon: IconName; needs?: string; end?: boolean }

/** The event control center: one workspace per event. What shows follows what the server lets this person do. */
const ITEMS: Item[] = [
  { to: '', label: 'Overview', icon: 'home', end: true },
  { to: 'invitation', label: 'Invitation', icon: 'mail', needs: 'invitation.view' },
  { to: 'photos', label: 'Photo Drive', icon: 'photo', needs: 'assets.read' },
  { to: 'processing', label: 'Processing', icon: 'activity', needs: 'assets.read' },
  { to: 'people', label: 'AI Delivery', icon: 'user', needs: 'people.manage' },
  { to: 'albums', label: 'Albums', icon: 'folder', needs: 'assets.read' },
  { to: 'collections', label: 'Collections', icon: 'panel', needs: 'assets.read' },
  { to: 'design', label: 'Gallery design', icon: 'brand', needs: 'settings.manage' },
  { to: 'sharing', label: 'Sharing', icon: 'qr', needs: 'sharing.manage' },
  { to: 'analytics', label: 'Analytics', icon: 'activity', needs: 'analytics.view' },
  { to: 'sponsors', label: 'Sponsors & branding', icon: 'brand', needs: 'sponsors.manage' },
  { to: 'leads', label: 'Leads', icon: 'tag', needs: 'leads.manage' },
  { to: 'proofing', label: 'Proofing', icon: 'check', needs: 'proofing.view' },
  { to: 'highlights', label: 'Highlights', icon: 'star', needs: 'settings.manage' },
  { to: 'preview', label: 'Guest preview', icon: 'eye', needs: 'sharing.manage' },
  { to: 'team', label: 'Team & Clients', icon: 'users', needs: 'event.view' },
  { to: 'activity', label: 'Activity', icon: 'clock', needs: 'activity.view' },
  { to: 'requests', label: 'Requests', icon: 'bell', needs: 'settings.manage' },
  { to: 'trash', label: 'Trash', icon: 'trash', needs: 'settings.manage' },
  { to: 'settings', label: 'Settings', icon: 'settings', needs: 'event.edit' },
]

export default function EventLayout() {
  const { eventId = '' } = useParams()
  const event = useEvent(eventId)
  const writer = can(event.data ?? {}, 'settings.manage')
  const trashCount = useTrashCount(writer ? eventId : '').data ?? 0
  const requestCount = useRemovalCount(writer ? eventId : '').data ?? 0
  if (event.isPending) return <PageSpinner />
  if (event.error || !event.data)
    return (
      <div className="space-y-4">
        <Alert>We couldn’t open that event or gallery. It may not exist, or you are not assigned to it.</Alert>
        <Link to="/app/events" className="text-brand-700 underline">
          Back to your events
        </Link>
      </div>
    )
  const ev = event.data
  const gallery = ev.kind === 'gallery'
  // a standalone gallery has no face matching, so no AI Delivery
  // an invitation is for an event, so a standalone gallery has no Invitation tab
  const items = ITEMS.filter((i) => (!i.needs || can(ev, i.needs)) && !(gallery && (i.to === 'people' || i.to === 'invitation')))
  const range = dateRange(ev, formatDate)
  return (
    <UploadProvider eventId={eventId}>
      <nav aria-label="Breadcrumb" className="event-breadcrumb mb-2 text-sm text-muted">
        <Link to={gallery ? '/app/galleries' : '/app/events'} className="hover:underline">
          {gallery ? 'Galleries' : 'Events'}
        </Link>{' '}
        / <span aria-current="page">{ev.name}</span>
      </nav>
      <div className="event-heading">
        <span className="event-heading-mark">
          <Icon name="photo" />
        </span>
        <div className="event-heading-copy">
          <p className="section-eyebrow">{gallery ? 'GALLERY CONTROL CENTER' : 'EVENT CONTROL CENTER'}</p>
          <h1 className="font-display text-3xl font-semibold tracking-tight">{ev.name}</h1>
          <div className="event-heading-meta">
            {eventTypeLabel(ev.event_type) && <span>{eventTypeLabel(ev.event_type)}</span>}
            {range && <span className="text-muted">{range}</span>}
            {ev.location && <span className="text-muted">{ev.location}</span>}
            <span>{ev.asset_count} photos</span>
            <StatusBadge ev={ev} />
          </div>
        </div>
        {can(ev, 'sharing.manage') && ev.state === 'active' && (
          <Link to="sharing" className={buttonClass('primary', 'md', 'event-share-action')}>
            <Icon name="share" />
            Share gallery
          </Link>
        )}
      </div>
      {ev.guest_paused && (
        <Alert tone="warn" className="mb-3">
          <strong>Guest access is paused.</strong> Guests see a “back soon” page{ev.guest_pause_note ? ` with your note: “${ev.guest_pause_note}”` : ''}.{' '}
          {can(ev, 'analytics.manage') ? (
            <Link to="analytics" className="underline">
              Resume from Analytics
            </Link>
          ) : (
            'Ask the photographer or an admin to resume.'
          )}
        </Alert>
      )}
      <div className="control-center">
        <nav aria-label="Event sections" className="control-nav">
          {items.map((t) => (
            <NavLink key={t.label} to={t.to} end={t.end} className={({ isActive }) => cn(isActive && 'is-active')}>
              <Icon name={t.icon} />
              {t.label}
              {t.label === 'Requests' && requestCount > 0 && (
                <span className="ml-auto rounded-full bg-amber-100 px-1.5 text-xs text-amber-900" aria-label={`${requestCount} removal requests waiting`}>
                  {requestCount}
                </span>
              )}
              {t.label === 'Trash' && trashCount > 0 && (
                <span className="ml-auto rounded-full bg-line px-1.5 text-xs" aria-label={`${trashCount} in the trash`}>
                  {trashCount}
                </span>
              )}
            </NavLink>
          ))}
        </nav>
        <div className="control-body event-content">
          <Outlet context={{ event: ev }} />
        </div>
      </div>
      <UploadCenter />
    </UploadProvider>
  )
}
