import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useOutletContext } from 'react-router'
import { events } from '../../api/photographer'
import type { EventItem } from '../../api/types'
import { Alert, Badge, Button, Card, ConfirmDialog, TextField, useToast } from '../../components/ui'
import { useMe } from '../../lib/session'
import { pendingCount, useProcessing } from './queries'

export default function EventSettings() {
  const { event } = useOutletContext<{ event: EventItem }>()
  const qc = useQueryClient()
  const toast = useToast()
  const me = useMe()
  const isOwner = me.data?.memberships.some((m) => m.org_id === event.org_id && m.role === 'owner') ?? false
  const [name, setName] = useState(event.name)
  const [date, setDate] = useState(event.event_date ?? '')
  const [confirmFace, setConfirmFace] = useState<'on' | 'off' | null>(null)
  const [confirmArchive, setConfirmArchive] = useState(false)

  const patch = useMutation({
    mutationFn: (b: Parameters<typeof events.patch>[1]) => events.patch(event.id, b),
    onSuccess: (ev) => {
      qc.setQueryData(['event', event.id], ev)
      qc.invalidateQueries({ queryKey: ['events'] })
      qc.invalidateQueries({ queryKey: ['assets', event.id] })
      qc.invalidateQueries({ queryKey: ['processing', event.id] })
      setConfirmFace(null)
      setConfirmArchive(false)
    },
  })
  const p = useProcessing(event.id).data

  const dirty = name.trim() !== event.name || (date || null) !== event.event_date
  return (
    <div className="grid max-w-3xl gap-6">
      <Card>
        <h2 className="font-display text-xl font-semibold">Event details</h2>
        <form
          className="mt-4 grid gap-4 sm:grid-cols-2"
          onSubmit={(e) => {
            e.preventDefault()
            patch.mutate({ name: name.trim(), event_date: date || null }, { onSuccess: () => toast.show('Saved.', 'success') })
          }}
        >
          <TextField label="Event name" value={name} onChange={(e) => setName(e.target.value)} maxLength={200} required />
          <TextField label="Date" type="date" value={date} onChange={(e) => setDate(e.target.value)} />
          <div className="sm:col-span-2">
            <Button type="submit" loading={patch.isPending && !confirmFace && !confirmArchive} disabled={!dirty || !name.trim()}>
              Save changes
            </Button>
          </div>
        </form>
      </Card>

      <Card>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="max-w-xl">
            <h2 className="font-display text-xl font-semibold">Face matching (“Find my photos”)</h2>
            <p className="mt-1 text-[15px] text-muted">
              Lets guests find their own photos with a selfie. It is <strong>off by default</strong>. When on, faces in this event’s photos are
              turned into numeric templates, used only for searches inside this event.
            </p>
          </div>
          <Badge tone={event.face_search_enabled ? 'accent' : 'neutral'}>{event.face_search_enabled ? 'On' : 'Off'}</Badge>
        </div>
        <ul className="mt-4 list-disc space-y-1 pl-5 text-[15px] text-muted">
          <li>Guests must agree to a notice before their selfie is used, and can withdraw at any time.</li>
          <li>Selfies are never stored. A guest only gets photos their link already lets them see.</li>
          <li>Turning it off deletes every face template of this event.</li>
          <li>Please make sure the people in the photos and your client are happy with face matching before you switch it on.</li>
        </ul>
        {event.face_search_enabled && p && (
          <p className="mt-4 text-sm" role="status" aria-live="polite">
            {p.faces_indexed} face{p.faces_indexed === 1 ? '' : 's'} indexed across {p.assets.ready ?? 0} ready photo{(p.assets.ready ?? 0) === 1 ? '' : 's'}
            {pendingCount(p) > 0 && ` · ${pendingCount(p)} still being prepared`}
            {(p.jobs.queued ?? 0) > 0 && ` · ${p.jobs.queued} job${p.jobs.queued === 1 ? '' : 's'} waiting for the worker`}.
          </p>
        )}
        <div className="mt-5">
          {isOwner ? (
            event.face_search_enabled ? (
              <Button variant="secondary" onClick={() => setConfirmFace('off')}>
                Turn face matching off…
              </Button>
            ) : (
              <Button onClick={() => setConfirmFace('on')} disabled={event.state !== 'active'}>
                Turn face matching on…
              </Button>
            )
          ) : (
            <Alert tone="neutral">Only an owner of this organisation can change face matching.</Alert>
          )}
        </div>
      </Card>

      <Card>
        <h2 className="font-display text-xl font-semibold">{event.state === 'active' ? 'Archive event' : 'Archived event'}</h2>
        <p className="mt-1 text-[15px] text-muted">
          {event.state === 'active'
            ? 'Archiving closes the gallery to guests (their links stop working) and stops new uploads. Nothing is deleted.'
            : 'This event is closed to guests and uploads. Restore it to open it again.'}
        </p>
        <div className="mt-4">
          {event.state === 'active' ? (
            <Button variant="secondary" onClick={() => setConfirmArchive(true)}>
              Archive this event…
            </Button>
          ) : (
            <Button variant="secondary" loading={patch.isPending} onClick={() => patch.mutate({ state: 'active' }, { onSuccess: () => toast.show('Event restored.', 'success') })}>
              Restore event
            </Button>
          )}
        </div>
      </Card>

      <ConfirmDialog
        open={confirmFace !== null}
        title={confirmFace === 'on' ? 'Turn on face matching?' : 'Turn off face matching?'}
        confirmLabel={confirmFace === 'on' ? 'Turn on' : 'Turn off and delete face data'}
        danger={confirmFace === 'off'}
        busy={patch.isPending}
        error={patch.error?.message}
        onClose={() => setConfirmFace(null)}
        onConfirm={() => patch.mutate({ face_search_enabled: confirmFace === 'on' }, { onSuccess: () => toast.show(confirmFace === 'on' ? 'Face matching is on. Photos are being indexed.' : 'Face matching is off. Face data deleted.', 'success') })}
      >
        {confirmFace === 'on' ? (
          <p>
            Every photo in this event will be scanned for faces in the background. Guests will see “Find my photos” and must consent first.
          </p>
        ) : (
          <p>
            All face templates for this event are deleted, pending indexing is cancelled, and guests’ saved “my photos” lists are cleared. Photos themselves are untouched.
          </p>
        )}
      </ConfirmDialog>
      <ConfirmDialog
        open={confirmArchive}
        title="Archive this event?"
        confirmLabel="Archive"
        busy={patch.isPending}
        error={patch.error?.message}
        onClose={() => setConfirmArchive(false)}
        onConfirm={() => patch.mutate({ state: 'archived' }, { onSuccess: () => toast.show('Event archived.', 'success') })}
      >
        <p>Guests with a link are locked out right away. You can restore the event later.</p>
      </ConfirmDialog>
    </div>
  )
}
