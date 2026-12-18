import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useOutletContext } from 'react-router'
import { crmApi } from '../../api/crm'
import type { EventItem } from '../../api/types'
import type { IconName } from '../../components/ui'
import { Badge, Card, Icon, SectionHeading, buttonClass, useToast } from '../../components/ui'
import { AlbumSuggestDialog } from '../../features/ai/AiAssist'
import { can, dateRange, eventStatus, eventTypeLabel, setupChecklist, STATUS_HELP } from '../../lib/events'
import { formatDate, formatDateTime } from '../../lib/format'
import { useAlbums, useEventTeam, useProcessing } from './queries'
import { EventAddOn } from '../../features/billing/EventAddOn'

const SETUP_ICONS: Record<string, IconName> = {
  info: 'settings',
  cover: 'photo',
  folders: 'folder',
  photos: 'upload',
  team: 'users',
  sharing: 'share',
}

export default function EventOverview() {
  const { event } = useOutletContext<{ event: EventItem }>()
  const toast = useToast()
  const [suggesting, setSuggesting] = useState(false)
  const team = useEventTeam(event.id)
  // the studio job this event belongs to (empty for anyone without the CRM permission)
  const job = useQuery({ queryKey: ['crm-job', event.id], queryFn: () => crmApi.eventJob(event.id), retry: false, staleTime: 60_000 }).data
  const albums = useAlbums(event.id)
  const proc = useProcessing(event.id).data
  const teamAssigned = (team.data?.members ?? []).some((m) => m.assigned)
  const list = setupChecklist(event, teamAssigned).filter((i) => {
    if (i.key === 'sharing') return can(event, 'sharing.manage')
    if (i.key === 'photos') return can(event, 'assets.read')
    if (i.key === 'folders') return can(event, 'assets.read')
    if (i.key === 'info' || i.key === 'cover') return can(event, 'event.edit')
    return true
  })
  const done = list.filter((i) => i.done).length
  const pct = list.length ? Math.round((done / list.length) * 100) : 0
  const st = eventStatus(event)
  const range = dateRange(event, formatDate)
  const pending = (proc?.assets.uploaded ?? 0) + (proc?.assets.processing ?? 0)
  return (
    <div className="grid gap-6">
      <div className="stat-row">
        <div>
          <small>Photographs</small>
          <strong>{event.asset_count}</strong>
        </div>
        <div>
          <small>Albums</small>
          <strong>{event.album_count ?? 0}</strong>
        </div>
        <div>
          <small>Status</small>
          <strong className="text-base">{st === 'published' ? 'Published' : st === 'archived' ? 'Archived' : 'Not published'}</strong>
          <small>{STATUS_HELP[st]}</small>
        </div>
        <div>
          <small>Last activity</small>
          <strong className="text-base">{event.last_activity_at ? formatDateTime(event.last_activity_at) : '—'}</strong>
          {pending > 0 && <small>{pending} photo{pending === 1 ? '' : 's'} being prepared</small>}
        </div>
      </div>

      {event.closes_at && (
        <Card>
          <SectionHeading icon="share" title={event.closed ? 'This gallery has closed to guests' : 'This gallery closes to guests'}>
            {event.closed
              ? `It closed on ${formatDate(event.closes_at)}. Every photo is still here for you.`
              : `Guests can open it until ${formatDate(event.closes_at)}. Your photos stay after that.`}{' '}
            A paid plan keeps your galleries open while it lasts.
          </SectionHeading>
          <div className="mt-3">
            <EventAddOn eventId={event.id} addon="keepsake" />
          </div>
        </Card>
      )}

      <Card>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <SectionHeading icon="check" title="Event setup">
            {done} of {list.length} steps ready. This is guidance only: nothing here stops you from working.
          </SectionHeading>
          <div className="flex items-center gap-2">
            <Badge tone={done === list.length && list.length > 0 ? 'accent' : 'neutral'}>
              {done === list.length && list.length > 0 ? 'All steps ready' : `${pct}% ready`}
            </Badge>
          </div>
        </div>
        <div
          className="mt-3 h-2 w-full overflow-hidden rounded-full bg-paper ring-1 ring-line"
          role="progressbar"
          aria-label="Event setup progress"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={pct}
        >
          <div
            className="h-full rounded-full bg-gradient-to-r from-[#263ee8] to-[#10b981] transition-all duration-300"
            style={{ width: `${pct}%` }}
          />
        </div>
        <ul className="setup-list">
          {list.map((i, idx) => (
            <li key={i.key}>
              <Link to={i.to} className={`setup-card ${i.done ? 'setup-card--done' : 'setup-card--pending'}`}>
                <div className="flex items-start justify-between gap-3">
                  <span className={`setup-mark${i.done ? ' is-done' : ''}`} aria-hidden="true">
                    <Icon name={i.done ? 'check' : (SETUP_ICONS[i.key] ?? 'check')} />
                  </span>
                  {i.done ? (
                    <span className="inline-flex items-center rounded-full bg-emerald-100 px-2 py-0.5 text-[11px] font-semibold text-emerald-800">
                      Done
                    </span>
                  ) : (
                    <span className="inline-flex items-center gap-1.5 rounded-full bg-brand-50 px-2 py-0.5 text-[11px] font-semibold text-brand-700">
                      <span className="size-1.5 animate-pulse rounded-full bg-brand-600" aria-hidden="true" />
                      Step {idx + 1}
                    </span>
                  )}
                </div>
                <div>
                  <span className="block text-[14px] font-semibold text-ink">{i.label}</span>
                  <small className="mt-0.5">{i.done ? 'Completed and ready' : i.hint}</small>
                </div>
                {!i.done && (
                  <span className="inline-flex items-center gap-1 text-xs font-medium text-brand-700">
                    <span>Set up</span>
                    <Icon name="arrow" className="size-3" />
                  </span>
                )}
                <span className="sr-only">{i.done ? 'Completed' : 'Not yet done'}</span>
              </Link>
            </li>
          ))}
        </ul>
      </Card>

      <section aria-label="Quick actions">
        <div className="quick-actions">
          {can(event, 'assets.upload') && event.state === 'active' && (
            <Link to="photos" className="quick-action">
              <Icon name="upload" />
              <span>
                Upload photographs
                <small>Add photos to the Photo Drive</small>
              </span>
            </Link>
          )}
          {can(event, 'assets.read') && (
            <Link to="albums" className="quick-action">
              <Icon name="folder" />
              <span>
                Manage albums
                <small>{event.album_count ? `${event.album_count} so far` : 'Organise the photos'}</small>
              </span>
            </Link>
          )}
          {can(event, 'sharing.manage') && (
            <Link to="sharing" className="quick-action">
              <Icon name="eye" />
              <span>
                Preview guest experience
                <small>Create a link and open it in a private window</small>
              </span>
            </Link>
          )}
          {can(event, 'albums.write') && event.state === 'active' && (
            <button type="button" className="quick-action text-left" onClick={() => setSuggesting(true)}>
              <Icon name="brand" />
              <span>
                Suggest albums
                <small>Propose album names for this event</small>
              </span>
            </button>
          )}
        </div>
      </section>

      <Card>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <SectionHeading icon="folder" title="About this event">
            {[eventTypeLabel(event.event_type), range, event.location].filter(Boolean).join(' · ') || 'No details yet.'}
          </SectionHeading>
          {can(event, 'event.edit') && (
            <Link to="settings" className={buttonClass('secondary', 'sm')}>
              Edit details
            </Link>
          )}
        </div>
        {job && (
          <p className="mt-3 text-sm">
            <span className="text-muted">Studio job: </span>
            <Link to={`/app/crm/jobs/${job.job_id}`} className="font-medium text-brand-700 hover:underline">
              {job.job_name}
            </Link>
            <span className="text-muted"> for </span>
            <Link to={`/app/crm/contacts/${job.contact_id}`} className="font-medium text-brand-700 hover:underline">
              {job.contact_name}
            </Link>
          </p>
        )}
        {event.description ? <p className="mt-3 whitespace-pre-line text-[15px]">{event.description}</p> : <p className="mt-3 text-sm text-muted">No description yet.</p>}
        {event.state === 'archived' && <Badge tone="warn" className="mt-3">Archived: restore it in Settings to share or upload again</Badge>}
      </Card>

      <AlbumSuggestDialog
        open={suggesting}
        onClose={() => setSuggesting(false)}
        eventId={event.id}
        eventType={event.event_type ?? ''}
        existing={(albums.data ?? []).map((a) => a.title)}
        onCreated={(n) => toast.show(n === 1 ? '1 album created.' : `${n} albums created.`, 'success')}
      />
    </div>
  )
}
