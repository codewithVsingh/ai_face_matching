import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useOutletContext } from 'react-router'
import { eventTeam } from '../../api/photographer'
import type { EventItem, EventTeamMember } from '../../api/types'
import { Alert, Badge, Button, Card, SectionHeading, Skeleton, buttonClass, useToast } from '../../components/ui'
import { formatDate } from '../../lib/format'
import { can } from '../../lib/events'
import { useEventTeam } from './queries'

function MemberRow({ m, action }: { m: EventTeamMember; action?: React.ReactNode }) {
  return (
    <li className="flex flex-wrap items-center justify-between gap-3 px-4 py-3">
      <span>
        <span className="font-medium">{m.display_name}</span>
        {m.is_you && <span className="text-muted"> (you)</span>}
        <span className="block text-sm text-muted">
          {m.role_label}
          {m.email ? ` · ${m.email}` : ''}
        </span>
      </span>
      <span className="flex items-center gap-2">
        <Badge tone={m.access === 'assigned' ? 'accent' : 'neutral'}>
          {m.access === 'assigned' ? 'Assigned to this event' : m.assigned ? 'Marked on this event' : 'Through their workspace role'}
          {m.until ? ` until ${formatDate(m.until)}` : ''}
        </Badge>
        {action}
      </span>
    </li>
  )
}

export default function EventTeamPage() {
  const { event } = useOutletContext<{ event: EventItem }>()
  const qc = useQueryClient()
  const toast = useToast()
  const team = useEventTeam(event.id)
  const [until, setUntil] = useState('')
  const refresh = () => {
    qc.invalidateQueries({ queryKey: ['event-team', event.id] })
    qc.invalidateQueries({ queryKey: ['event', event.id] })
  }
  const assign = useMutation({
    mutationFn: (m: EventTeamMember) => eventTeam.assign(event.id, m.user_id, until ? new Date(`${until}T23:59:59`).toISOString() : null),
    onSuccess: (_, m) => {
      refresh()
      toast.show(`${m.display_name} was assigned and notified.`, 'success')
    },
  })
  const remove = useMutation({
    mutationFn: (m: EventTeamMember) => eventTeam.unassign(event.id, m.user_id),
    onSuccess: (_, m) => {
      refresh()
      toast.show(m.access === 'assigned' ? `${m.display_name} no longer has access to this event.` : `${m.display_name} is no longer marked on this event.`, 'success')
    },
  })
  const manage = team.data?.can_manage ?? false
  const hasClient = event.client_name || event.client_email || event.client_phone || event.internal_notes
  return (
    <div className="grid max-w-3xl gap-6">
      <Card>
        <SectionHeading icon="users" title="Team on this event">
          Owners and admins always have access. Photographers can open every event of the workspace. Collaborators and
          event organisers can open only the events they are assigned to, and lose access the moment they are removed.
        </SectionHeading>
        {team.isPending && <Skeleton lines={3} />}
        {team.error && <Alert className="mt-3">{team.error.message}</Alert>}
        {(assign.error || remove.error) && <Alert className="mt-3">{(assign.error ?? remove.error)!.message}</Alert>}
        {team.data && (
          <ul className="mt-4 divide-y divide-line rounded-xl border border-line">
            {team.data.members.map((m) => (
              <MemberRow
                key={m.user_id}
                m={m}
                action={
                  manage && m.assigned ? (
                    <Button size="sm" variant="secondary" loading={remove.isPending && remove.variables?.user_id === m.user_id} onClick={() => remove.mutate(m)}>
                      Remove
                    </Button>
                  ) : undefined
                }
              />
            ))}
          </ul>
        )}
        {manage && team.data && team.data.candidates.length > 0 && (
          <>
            <h3 className="mt-6 text-sm font-semibold">Assign someone</h3>
            <label className="mt-2 flex flex-wrap items-center gap-2 text-sm">
              Only until (optional)
              <input
                type="date"
                value={until}
                min={new Date(Date.now() + 86_400_000).toISOString().slice(0, 10)}
                onChange={(e) => setUntil(e.target.value)}
                className="h-9 rounded-lg border border-line-strong bg-surface px-2"
              />
              <span className="text-muted">Access ends by itself at the end of that day.</span>
            </label>
            <ul className="mt-2 divide-y divide-line rounded-xl border border-line">
              {team.data.candidates.map((m) => (
                <MemberRow
                  key={m.user_id}
                  m={m}
                  action={
                    <Button size="sm" loading={assign.isPending && assign.variables?.user_id === m.user_id} onClick={() => assign.mutate(m)}>
                      Assign
                    </Button>
                  }
                />
              ))}
            </ul>
          </>
        )}
        {manage && team.data && team.data.candidates.length === 0 && (
          <p className="mt-4 text-sm text-muted">
            Everyone in the workspace already has access. To bring someone new in, invite them from the{' '}
            <Link to="/app/team" className="text-brand-700 underline">
              Team page
            </Link>
            .
          </p>
        )}
        {!manage && team.data && <p className="mt-4 text-sm text-muted">Only owners and admins change who is assigned.</p>}
      </Card>

      {can(event, 'event.edit') && (
        <Card>
          <div className="flex flex-wrap items-start justify-between gap-3">
            <SectionHeading icon="user" title="Client and notes">
              Visible to your team. Never shown to guests.
            </SectionHeading>
            <Link to="../settings" relative="path" className={buttonClass('secondary', 'sm')}>
              Edit
            </Link>
          </div>
          {hasClient ? (
            <dl className="mt-4 grid gap-3 text-[15px] sm:grid-cols-2">
              {event.client_name && (
                <div>
                  <dt className="text-sm text-muted">Client or organiser</dt>
                  <dd>{event.client_name}</dd>
                </div>
              )}
              {event.client_email && (
                <div>
                  <dt className="text-sm text-muted">Email</dt>
                  <dd>{event.client_email}</dd>
                </div>
              )}
              {event.client_phone && (
                <div>
                  <dt className="text-sm text-muted">Phone</dt>
                  <dd>{event.client_phone}</dd>
                </div>
              )}
              {event.internal_notes && (
                <div className="sm:col-span-2">
                  <dt className="text-sm text-muted">Internal notes</dt>
                  <dd className="whitespace-pre-line">{event.internal_notes}</dd>
                </div>
              )}
            </dl>
          ) : (
            <p className="mt-4 text-sm text-muted">No client details yet.</p>
          )}
        </Card>
      )}
      {!can(event, 'event.edit') && (
        <p className="text-sm text-muted">Client contact details are visible to organisers and photographers, not to collaborators.</p>
      )}
    </div>
  )
}
