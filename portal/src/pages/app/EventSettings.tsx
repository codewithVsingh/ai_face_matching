import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useNavigate, useOutletContext } from 'react-router'
import { assets, events } from '../../api/photographer'
import type { EventItem } from '../../api/types'
import { DescriptionAssist } from '../../features/ai/AiAssist'
import { CoverPickerDialog } from '../../features/gallery/CoverPickerDialog'
import { CUSTOM_TYPE, EVENT_TYPES, can } from '../../lib/events'
import { Alert, Badge, Button, Card, ConfirmDialog, Dialog, PhoneField, SelectField, Switch, TextAreaField, TextField, useToast } from '../../components/ui'
import { useMe } from '../../lib/session'
import { useActiveWorkspace } from '../../lib/workspace'
import { pendingCount, useProcessing } from './queries'

export default function EventSettings() {
  const { event } = useOutletContext<{ event: EventItem }>()
  const qc = useQueryClient()
  const toast = useToast()
  const me = useMe()
  const writer = can(event, 'settings.manage')
  const isOwner = me.data?.memberships.some((m) => m.org_id === event.org_id && m.role === 'owner') ?? false
  const canToggleFace = event.can_manage_face_search ?? isOwner
  const ownerList = (event.owner_names ?? []).filter(Boolean)
  const [confirmFace, setConfirmFace] = useState<'on' | 'off' | null>(null)
  const [confirmArchive, setConfirmArchive] = useState(false)

  const patch = useMutation({
    mutationFn: (b: Parameters<typeof events.patch>[1]) => events.patch(event.id, b),
    onSuccess: (ev) => {
      qc.invalidateQueries({ queryKey: ['account-usage'] })
      qc.setQueryData(['event', event.id], ev)
      qc.invalidateQueries({ queryKey: ['events'] })
      qc.invalidateQueries({ queryKey: ['assets', event.id] })
      qc.invalidateQueries({ queryKey: ['processing', event.id] })
      setConfirmFace(null)
      setConfirmArchive(false)
    },
  })
  const p = useProcessing(event.id).data

  return (
    <div className="grid max-w-3xl gap-6">
      <DetailsCard event={event} />
      {can(event, 'event.edit') && <CoverCard event={event} />}

      {writer && (
        <>
      <WatermarkCard event={event} />
      <ReviewCard event={event} />

      <Card>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="max-w-xl">
            <h2 className="font-display text-xl font-semibold">Face matching (“Find my photos”)</h2>
            <p className="mt-1 text-[15px] text-muted">
              Lets guests find their own photos with a selfie. It is <strong>off by default</strong>. When on,
              faces in this event’s photos are turned into numeric templates, used only for searches inside
              this event.
            </p>
          </div>
          {canToggleFace ? (
            <Switch
              checked={event.face_search_enabled}
              disabled={patch.isPending || event.state !== 'active'}
              label="Toggle face matching"
              statusText={event.face_search_enabled ? 'On' : 'Off'}
              onChange={() => setConfirmFace(event.face_search_enabled ? 'off' : 'on')}
            />
          ) : (
            <Badge tone={event.face_search_enabled ? 'accent' : 'neutral'}>
              {event.face_search_enabled ? 'On' : 'Off'}
            </Badge>
          )}
        </div>
        <ul className="mt-4 list-disc space-y-1 pl-5 text-[15px] text-muted">
          <li>Guests must agree to a notice before their selfie is used, and can withdraw at any time.</li>
          <li>Selfies are never stored. A guest only gets photos their link already lets them see.</li>
          <li>Turning it off deletes every face template of this event.</li>
          <li>
            Please make sure the people in the photos and your client are happy with face matching before you
            switch it on.
          </li>
        </ul>
        {event.face_search_enabled && p && (
          <p className="mt-4 text-sm" role="status" aria-live="polite">
            {p.faces_indexed} face{p.faces_indexed === 1 ? '' : 's'} indexed across {p.assets.ready ?? 0}{' '}
            ready photo{(p.assets.ready ?? 0) === 1 ? '' : 's'}
            {pendingCount(p) > 0 && ` · ${pendingCount(p)} still being prepared`}
            {(p.jobs.queued ?? 0) > 0 &&
              ` · ${p.jobs.queued} job${p.jobs.queued === 1 ? '' : 's'} waiting for the worker`}
            .
          </p>
        )}
        <div className="mt-5">
          {canToggleFace ? (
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
            <Alert tone="neutral">
              {ownerList.length > 0
                ? `Only a workspace owner (${ownerList.join(', ')}) or the event creator can change face matching.`
                : 'Only a workspace owner or a team member granted face-matching permission can change face matching.'}
            </Alert>
          )}
        </div>
      </Card>

      <Card>
        <h2 className="font-display text-xl font-semibold">
          {event.state === 'active' ? 'Archive event' : 'Archived event'}
        </h2>
        <p className="mt-1 text-[15px] text-muted">
          {event.state === 'active'
            ? 'Archiving closes the gallery to guests (their links stop working), stops new uploads, deletes this event’s face templates and removes any download ZIPs. Your photos are kept.'
            : 'This event is closed to guests and uploads, and holds no face templates. Restoring opens it again and, if face matching is on, scans the photos again.'}
        </p>
        <div className="mt-4">
          {event.state === 'active' ? (
            <Button variant="secondary" onClick={() => setConfirmArchive(true)}>
              Archive this event…
            </Button>
          ) : (
            <Button
              variant="secondary"
              loading={patch.isPending}
              onClick={() =>
                patch.mutate(
                  { state: 'active' },
                  { onSuccess: () => toast.show('Event restored.', 'success') },
                )
              }
            >
              Restore event
            </Button>
          )}
        </div>
      </Card>

      {isOwner && <DeleteEventCard event={event} />}
        </>
      )}

      <ConfirmDialog
        open={confirmFace !== null}
        title={confirmFace === 'on' ? 'Turn on face matching?' : 'Turn off face matching?'}
        confirmLabel={confirmFace === 'on' ? 'Turn on' : 'Turn off and delete face data'}
        danger={confirmFace === 'off'}
        busy={patch.isPending}
        error={patch.error?.message}
        onClose={() => setConfirmFace(null)}
        onConfirm={() =>
          patch.mutate(
            { face_search_enabled: confirmFace === 'on' },
            {
              onSuccess: () =>
                toast.show(
                  confirmFace === 'on'
                    ? 'Face matching is on. Photos are being indexed.'
                    : 'Face matching is off. Face data deleted.',
                  'success',
                ),
            },
          )
        }
      >
        {confirmFace === 'on' ? (
          <p>
            Every photo in this event will be scanned for faces in the background. Guests will see “Find my
            photos” and must consent first.
          </p>
        ) : (
          <p>
            All face templates for this event are deleted, pending indexing is cancelled, and guests’ saved
            “my photos” lists are cleared. Photos themselves are untouched.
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
        onConfirm={() =>
          patch.mutate({ state: 'archived' }, { onSuccess: () => toast.show('Event archived.', 'success') })
        }
      >
        <p>
          Guests with a link are locked out right away, face templates and download ZIPs are deleted, and you
          can restore the event later.
        </p>
      </ConfirmDialog>
    </div>
  )
}

/** Text stamped over the photos guests see. Originals and the photographer's own views stay clean. */
function WatermarkCard({ event }: { event: EventItem }) {
  const qc = useQueryClient()
  const toast = useToast()
  const { active } = useActiveWorkspace()
  const [text, setText] = useState(event.watermark_text ?? '')
  const [lastText, setLastText] = useState(event.watermark_text ?? '')
  const save = useMutation({
    mutationFn: (value: string | null) => events.patch(event.id, { watermark_text: value }),
    onSuccess: (ev) => {
      qc.setQueryData(['event', event.id], ev)
      qc.invalidateQueries({ queryKey: ['events'] })
      qc.invalidateQueries({ queryKey: ['overlay', event.id] })
      setText(ev.watermark_text ?? '')
      if (ev.watermark_text) setLastText(ev.watermark_text)
      toast.show(ev.watermark_text ? 'Watermark saved.' : 'Watermark turned off.', 'success')
    },
  })
  const on = Boolean(event.watermark_text)
  const fallbackDefault = (active?.org_name ?? '').replace(/[^\x20-\xFF]/g, '').trim().slice(0, 60) || '© Studio'
  const handleToggle = () => {
    if (on) {
      if (text.trim()) setLastText(text.trim())
      else if (event.watermark_text) setLastText(event.watermark_text)
      save.mutate(null)
    } else {
      const next = text.trim() || lastText.trim() || fallbackDefault
      setText(next)
      save.mutate(next)
    }
  }
  const dirty = text.trim() !== (event.watermark_text ?? '')
  return (
    <Card>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="max-w-xl">
          <h2 className="font-display text-xl font-semibold">Watermark</h2>
          <p className="mt-1 text-[15px] text-muted">
            Text stamped across the photos guests see: the gallery, previews and web-size downloads. Your own
            views and the original files are never stamped. Guests whose link offers full-size originals get
            those clean.
          </p>
        </div>
        <Switch
          checked={on}
          disabled={save.isPending}
          label="Toggle watermark"
          statusText={on ? 'On' : 'Off'}
          onChange={handleToggle}
        />
      </div>
      <form
        className="mt-4 flex flex-wrap items-end gap-3"
        onSubmit={(e) => {
          e.preventDefault()
          save.mutate(text.trim() || null)
        }}
      >
        <TextField
          className="min-w-64 flex-1"
          label="Watermark text"
          value={text}
          onChange={(e) => setText(e.target.value)}
          maxLength={60}
          placeholder="© Studio Rao 2026"
          hint="Up to 60 characters: letters, digits and common punctuation."
          error={save.error?.message}
        />
        <Button type="submit" loading={save.isPending} disabled={!dirty}>
          Save
        </Button>
      </form>
      <p className="mt-3 text-xs text-muted">
        Want to adjust text placement, opacity, or add a logo? Open{' '}
        <Link to="../sponsors" relative="path" className="text-brand-700 underline">
          Sponsors &amp; branding
        </Link>
        .
      </p>
    </Card>
  )
}

/** Phase 22 (P11-8): hold photos from collaborators and organizers until someone approves them. */
function ReviewCard({ event }: { event: EventItem }) {
  const qc = useQueryClient()
  const toast = useToast()
  const on = event.review_new_uploads === true
  const save = useMutation({
    mutationFn: (v: boolean) => events.patch(event.id, { review_new_uploads: v }),
    onSuccess: (ev) => {
      qc.setQueryData(['event', event.id], ev)
      qc.invalidateQueries({ queryKey: ['events'] })
      toast.show(ev.review_new_uploads ? 'New uploads from collaborators and organizers now wait for approval.' : 'New uploads go live straight away.', 'success')
    },
  })
  return (
    <Card>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="max-w-xl">
          <h2 className="font-display text-xl font-semibold">Approve new uploads first</h2>
          <p className="mt-1 text-[15px] text-muted">
            Photos that collaborators and organizers upload stay hidden from guests until someone with the right approves them under
            “Needs approval”. Your own and your photographers’ uploads are never held. Turning this on does not hide photos that are already shown.
          </p>
        </div>
        <Switch checked={on} onChange={(v) => save.mutate(v)} label="Approve new uploads first" statusText={on ? 'On' : 'Off'} disabled={save.isPending} />
      </div>
      {save.error && <Alert className="mt-3">{save.error.message}</Alert>}
    </Card>
  )
}

/** Delete for good: only after archiving, and only by typing the event's exact name. */
function DeleteEventCard({ event }: { event: EventItem }) {
  const [open, setOpen] = useState(false)
  const archived = event.state === 'archived'
  return (
    <Card className="border-rose-700/30">
      <h2 className="font-display text-xl font-semibold text-rose-700">Delete event</h2>
      <p className="mt-1 text-[15px] text-muted">
        Permanently deletes all {event.asset_count} photo{event.asset_count === 1 ? '' : 's'} (originals and
        previews), share links, guest data and downloads of this event. A short record stays in your activity
        log saying it was deleted, by whom and when - never the photos or any face data.
      </p>
      <div className="mt-4">
        {archived ? (
          <Button variant="danger" onClick={() => setOpen(true)}>
            Delete this event…
          </Button>
        ) : (
          <Alert tone="neutral">
            Archive the event first. That closes it to guests and deletes its face data; then it can be
            deleted for good.
          </Alert>
        )}
      </div>
      <Dialog open={open} onClose={() => setOpen(false)} title="Delete this event for good?" size="sm">
        <DeleteForm event={event} onClose={() => setOpen(false)} />
      </Dialog>
    </Card>
  )
}

function DeleteForm({ event, onClose }: { event: EventItem; onClose: () => void }) {
  const qc = useQueryClient()
  const toast = useToast()
  const navigate = useNavigate()
  const [typed, setTyped] = useState('')
  const remove = useMutation({
    mutationFn: () => events.remove(event.id, typed),
    onSuccess: () => {
      qc.removeQueries({ queryKey: ['event', event.id] })
      qc.invalidateQueries({ queryKey: ['events'] })
      toast.show('Event deleted.', 'success')
      navigate('/app/events', { replace: true })
    },
  })
  const matches = typed.trim() === event.name
  return (
    <form
      className="space-y-4"
      onSubmit={(e) => {
        e.preventDefault()
        if (matches) remove.mutate()
      }}
    >
      <Alert tone="warn">This cannot be undone. Photos, links and downloads are removed for good.</Alert>
      <TextField
        label={`Type “${event.name}” to confirm`}
        value={typed}
        onChange={(e) => setTyped(e.target.value)}
        autoComplete="off"
        autoFocus
      />
      {remove.error && <Alert>{remove.error.message}</Alert>}
      <div className="flex justify-end gap-2 pt-1">
        <Button variant="ghost" onClick={onClose}>
          Cancel
        </Button>
        <Button type="submit" variant="danger" loading={remove.isPending} disabled={!matches}>
          Delete for good
        </Button>
      </div>
    </form>
  )
}

/** Everything about the event that is not a switch: name, type, dates, place, description, client, notes. */
function DetailsCard({ event }: { event: EventItem }) {
  const qc = useQueryClient()
  const toast = useToast()
  const editable = can(event, 'event.edit')
  const preset = EVENT_TYPES.some((t) => t.value === event.event_type)
  const initial = () => ({
    name: event.name,
    typeChoice: event.event_type ? (preset ? event.event_type : CUSTOM_TYPE) : '',
    customType: event.event_type && !preset ? event.event_type : '',
    date: event.event_date ?? '',
    endDate: event.end_date ?? '',
    location: event.location ?? '',
    description: event.description ?? '',
    clientName: event.client_name ?? '',
    clientEmail: event.client_email ?? '',
    clientPhone: event.client_phone ?? '',
    notes: event.internal_notes ?? '',
  })
  const [f, setF] = useState(initial)
  const set = (k: keyof ReturnType<typeof initial>) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value })
  const eventType = f.typeChoice === CUSTOM_TYPE ? f.customType.trim() : f.typeChoice
  const body = {
    name: f.name.trim(),
    event_type: eventType,
    event_date: f.date || null,
    end_date: f.endDate || null,
    location: f.location.trim(),
    description: f.description.trim(),
    client_name: f.clientName.trim(),
    client_email: f.clientEmail.trim(),
    client_phone: f.clientPhone.trim(),
    internal_notes: f.notes.trim(),
  }
  const dirty = JSON.stringify(f) !== JSON.stringify(initial())
  const dateError = f.endDate && f.date && f.endDate < f.date ? 'The end date cannot be before the start date.' : null
  const save = useMutation({
    mutationFn: () => events.patch(event.id, body),
    onSuccess: (ev) => {
      qc.setQueryData(['event', event.id], ev)
      qc.invalidateQueries({ queryKey: ['events'] })
      qc.invalidateQueries({ queryKey: ['dashboard'] })
      toast.show('Changes saved successfully.', 'success')
    },
  })
  return (
    <Card>
      <h2 className="font-display text-xl font-semibold">Event details</h2>
      {!editable && <p className="mt-1 text-sm text-muted">You can view these details but not change them.</p>}
      <form
        className="mt-4 grid gap-4 sm:grid-cols-2"
        onSubmit={(e) => {
          e.preventDefault()
          if (editable) save.mutate()
        }}
      >
        <fieldset disabled={!editable} className="contents">
          <TextField className="sm:col-span-2" label="Event name" value={f.name} onChange={set('name')} maxLength={200} required />
          <SelectField label="Event type" value={f.typeChoice} onChange={set('typeChoice')}>
            <option value="">Not set</option>
            {EVENT_TYPES.map((t) => (
              <option key={t.value} value={t.value}>
                {t.label}
              </option>
            ))}
            <option value={CUSTOM_TYPE}>Custom…</option>
          </SelectField>
          {f.typeChoice === CUSTOM_TYPE ? (
            <TextField label="Custom type" value={f.customType} onChange={set('customType')} maxLength={60} />
          ) : (
            <TextField label="Location" value={f.location} onChange={set('location')} maxLength={160} />
          )}
          {f.typeChoice === CUSTOM_TYPE && <TextField className="sm:col-span-2" label="Location" value={f.location} onChange={set('location')} maxLength={160} />}
          <TextField label="Date" type="date" value={f.date} onChange={set('date')} />
          <TextField label="End date (several days)" type="date" value={f.endDate} min={f.date || undefined} onChange={set('endDate')} error={dateError} />
          <div className="grid gap-3 sm:col-span-2">
            <TextAreaField
              label="Description"
              value={f.description}
              onChange={set('description')}
              maxLength={1500}
              rows={3}
              placeholder="Write short details (e.g. Outdoor 10K community run in Anchetty, 400 runners, morning awards) and click Refine / Rewrite below."
            />
            {editable && (
              <DescriptionAssist
                eventId={event.id}
                eventType={eventType}
                place={f.location}
                currentText={f.description}
                onUse={(t) => setF({ ...f, description: t })}
              />
            )}
          </div>
          <h3 className="sm:col-span-2 text-sm font-semibold">Client and notes (your team only, never shown to guests)</h3>
          <TextField label="Client or organiser name" value={f.clientName} onChange={set('clientName')} maxLength={120} />
          <TextField label="Contact email" type="email" value={f.clientEmail} onChange={set('clientEmail')} maxLength={254} />
          <PhoneField
            label="Contact phone"
            value={f.clientPhone}
            disabled={!editable}
            onChange={(v) => setF({ ...f, clientPhone: v })}
          />
          <TextAreaField className="sm:col-span-2" label="Internal notes" value={f.notes} onChange={set('notes')} maxLength={2000} rows={3} />
        </fieldset>
        {save.error && <Alert className="sm:col-span-2">{save.error.message}</Alert>}
        {editable && (
          <div className="sm:col-span-2">
            <Button type="submit" loading={save.isPending} disabled={!dirty || !f.name.trim() || !!dateError}>
              Save changes
            </Button>
          </div>
        )}
      </form>
    </Card>
  )
}

/** Pick the cover from this event's own ready photos. */
function CoverCard({ event }: { event: EventItem }) {
  const qc = useQueryClient()
  const toast = useToast()
  const [pickerOpen, setPickerOpen] = useState(false)
  const photos = useQuery({
    queryKey: ['assets', event.id, 'cover-choices'],
    queryFn: () => assets.page(event.id, { status: 'ready' }, 0, 24),
  })
  const set = useMutation({
    mutationFn: (id: string | null) => events.patch(event.id, { cover_asset_id: id }),
    onSuccess: (ev) => {
      qc.setQueryData(['event', event.id], ev)
      qc.invalidateQueries({ queryKey: ['events'] })
      qc.invalidateQueries({ queryKey: ['dashboard'] })
      toast.show(ev.cover_asset_id ? 'Cover photograph set.' : 'Cover photograph removed.', 'success')
    },
  })
  return (
    <Card>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="font-display text-xl font-semibold">Cover photograph</h2>
          <p className="mt-1 text-[15px] text-muted">Shown on event cards and the dashboard. Choose one of this event’s photos.</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button variant="secondary" size="sm" onClick={() => setPickerOpen(true)}>
            Choose from album…
          </Button>
          {event.cover_asset_id && (
            <Button variant="secondary" size="sm" loading={set.isPending} onClick={() => set.mutate(null)}>
              Remove cover
            </Button>
          )}
        </div>
      </div>
      {photos.data?.items.length === 0 && <p className="mt-3 text-sm text-muted">Upload photos first, then choose one here.</p>}
      {set.error && <Alert className="mt-3">{set.error.message}</Alert>}
      <ul className="cover-grid">
        {photos.data?.items.map((a) => (
          <li key={a.id}>
            <button type="button" aria-pressed={event.cover_asset_id === a.id} aria-label={`Use ${a.original_filename} as the cover`} onClick={() => set.mutate(a.id)}>
              <img src={a.thumb_url} alt="" loading="lazy" />
            </button>
          </li>
        ))}
      </ul>
      <CoverPickerDialog
        open={pickerOpen}
        eventId={event.id}
        selectedId={event.cover_asset_id ?? null}
        onClose={() => setPickerOpen(false)}
        onSelect={(a) => set.mutate(a.id)}
      />
    </Card>
  )
}
