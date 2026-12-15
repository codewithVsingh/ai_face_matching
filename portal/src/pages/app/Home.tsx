import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router'
import { activityApi, events } from '../../api/photographer'
import { Badge, Card, Icon, PageHeader, PermissionDenied, SectionHeading, Skeleton } from '../../components/ui'
import type { IconName } from '../../components/ui'
import { describeActivity } from '../../lib/activity'
import { formatDate, formatDateTime } from '../../lib/format'
import { useActiveWorkspace, useWorkspaceProfile } from '../../lib/workspace'

function QuickAction({ to, icon, title, hint }: { to: string; icon: IconName; title: string; hint: string }) {
  return (
    <Link to={to} className="quick-action">
      <Icon name={icon} />
      <span>
        {title}
        <small>{hint}</small>
      </span>
    </Link>
  )
}

export default function Home() {
  const { me, active, can } = useActiveWorkspace()
  const profile = useWorkspaceProfile()
  const canWrite = can('events.write')
  const list = useQuery({ queryKey: ['events'], queryFn: events.list, enabled: canWrite })
  const log = useQuery({
    queryKey: ['activity', 'home'],
    queryFn: () => activityApi.list({}),
    enabled: can('activity.view'),
  })
  const first = me?.display_name.split(' ')[0]
  return (
    <>
      <PageHeader
        title="Welcome to your studio"
        subtitle={active ? `${first ? `${first}, you are` : 'You are'} working in ${active.org_name} as ${active.role_label ?? active.role}.` : undefined}
      />

      {can('workspace.manage') && profile.data && profile.data.completeness < 100 && (
        <Card className="mb-6">
          <SectionHeading icon="brand" title="Complete your studio profile">
            Your profile is {profile.data.completeness}% complete. A full profile makes your studio easier to
            recognise for clients and teammates.
          </SectionHeading>
          <div
            className="progress-bar"
            role="progressbar"
            aria-label="Studio profile completeness"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={profile.data.completeness}
          >
            <span style={{ width: `${profile.data.completeness}%` }} />
          </div>
          <ul className="check-list">
            {profile.data.missing.slice(0, 4).map((m) => (
              <li key={m}>
                <Link to="/app/brand" className="text-brand-700 underline">
                  Add: {m.toLowerCase()}
                </Link>
              </li>
            ))}
          </ul>
        </Card>
      )}

      <section aria-label="Quick actions" className="mb-8">
        <div className="quick-actions">
          {canWrite && <QuickAction to="/app/events?new=1" icon="plus" title="Create event" hint="Start a new gallery" />}
          {canWrite && <QuickAction to="/app/events" icon="upload" title="Upload photos" hint="Open an event to add photos" />}
          {can('team.view') && <QuickAction to="/app/team" icon="users" title="Manage team" hint="Invite people and set roles" />}
          <QuickAction
            to={can('workspace.manage') ? '/app/brand' : '/app/settings'}
            icon="settings"
            title="Studio settings"
            hint={can('workspace.manage') ? 'Profile, logo and brand' : 'Your account and notifications'}
          />
        </div>
      </section>

      {!canWrite && active && (
        <PermissionDenied title="Events are not assigned to you yet">
          As a {active.role_label ?? active.role} in {active.org_name} you can see the workspace and your account
          settings. Assigning individual events to collaborators and event organisers is planned for a later update.
        </PermissionDenied>
      )}

      {canWrite && (
        <section aria-label="Recent events" className="mb-8">
          <div className="mb-3 flex items-center justify-between">
            <h2 className="text-lg font-semibold">Recent events</h2>
            <Link to="/app/events" className="text-sm text-brand-700 underline">
              All events
            </Link>
          </div>
          {list.isPending && <Skeleton lines={3} />}
          {list.data?.length === 0 && (
            <p className="text-[15px] text-muted">No events yet. Create your first one to start uploading.</p>
          )}
          <ul className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
            {list.data?.slice(0, 3).map((ev) => (
              <li key={ev.id}>
                <Link to={`/app/events/${ev.id}`} className="quick-action">
                  <Icon name="folder" />
                  <span>
                    {ev.name}
                    <small>
                      {ev.event_date ? formatDate(ev.event_date) : 'Date to be confirmed'} · {ev.asset_count} photo
                      {ev.asset_count === 1 ? '' : 's'}
                    </small>
                  </span>
                  {ev.state === 'archived' && <Badge tone="warn">Archived</Badge>}
                </Link>
              </li>
            ))}
          </ul>
        </section>
      )}

      {can('activity.view') && (
        <section aria-label="Recent activity">
          <div className="mb-3 flex items-center justify-between">
            <h2 className="text-lg font-semibold">Recent activity</h2>
            <Link to="/app/activity" className="text-sm text-brand-700 underline">
              Full activity log
            </Link>
          </div>
          {log.isPending && <Skeleton lines={3} />}
          {log.data?.items.length === 0 && <p className="text-[15px] text-muted">Nothing has happened yet.</p>}
          <ul className="divide-y divide-line rounded-2xl border border-line bg-surface">
            {log.data?.items.slice(0, 5).map((a) => (
              <li key={a.id} className="flex flex-wrap items-baseline justify-between gap-2 px-4 py-3 text-[15px]">
                <span>
                  {describeActivity(a)}
                  {a.event_name && <span className="text-muted"> · {a.event_name}</span>}
                </span>
                <span className="text-sm text-muted">{formatDateTime(a.created_at)}</span>
              </li>
            ))}
          </ul>
        </section>
      )}
    </>
  )
}
