import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router'
import { assets, events, workspacesApi } from '../../api/photographer'
import { Alert, Button, Card, CheckField, Icon, PageHeader, PermissionDenied, PhoneField, SelectField, TextAreaField, TextField, useToast } from '../../components/ui'
import { DescriptionAssist } from '../../features/ai/AiAssist'
import { CUSTOM_TYPE, EVENT_TYPES } from '../../lib/events'
import { PlanLimitNotice, planLimitOf } from '../../lib/plan'
import { useActiveWorkspace } from '../../lib/workspace'

const ASSIGNABLE = ['photographer', 'collaborator', 'organizer']

/** Two short steps. Only the event name is required: everything else can be filled in later. */
export default function NewEvent() {
  const { active, can } = useActiveWorkspace()
  const navigate = useNavigate()
  const qc = useQueryClient()
  const toast = useToast()
  const [step, setStep] = useState<1 | 2>(1)
  const [name, setName] = useState('')
  const [typeChoice, setTypeChoice] = useState('')
  const [customType, setCustomType] = useState('')
  const [date, setDate] = useState('')
  const [endDate, setEndDate] = useState('')
  const [location, setLocation] = useState('')
  const [description, setDescription] = useState('')
  const [cover, setCover] = useState<File | null>(null)
  const [clientName, setClientName] = useState('')
  const [clientEmail, setClientEmail] = useState('')
  const [clientPhone, setClientPhone] = useState('')
  const [notes, setNotes] = useState('')
  const [team, setTeam] = useState<Set<string>>(new Set())

  const coverUrl = useMemo(() => (cover ? URL.createObjectURL(cover) : null), [cover])
  useEffect(() => () => {
    if (coverUrl) URL.revokeObjectURL(coverUrl)
  }, [coverUrl])

  const members = useQuery({
    queryKey: ['members', active?.org_id],
    queryFn: () => workspacesApi.members(active!.org_id),
    enabled: !!active && can('team.view'),
  })
  const people = useMemo(
    () => (members.data ?? []).filter((m) => ASSIGNABLE.includes(m.role) && !m.is_you),
    [members.data],
  )
  const eventType = typeChoice === CUSTOM_TYPE ? customType.trim() : typeChoice

  const dateError = endDate && date && endDate < date ? 'The end date cannot be before the start date.' : null
  const create = useMutation({
    mutationFn: async () => {
      const ev = await events.create({
        name: name.trim(),
        event_type: eventType || undefined,
        event_date: date || null,
        end_date: endDate || undefined,
        location: location.trim() || undefined,
        description: description.trim() || undefined,
        client_name: clientName.trim() || undefined,
        client_email: clientEmail.trim() || undefined,
        client_phone: clientPhone.trim() || undefined,
        internal_notes: notes.trim() || undefined,
        assign_user_ids: [...team],
      })
      let coverFailed = false
      if (cover) {
        try {
          const a = await assets.upload(ev.id, cover)
          await events.patch(ev.id, { cover_asset_id: a.id })
        } catch {
          coverFailed = true
        }
      }
      return { ev, coverFailed }
    },
    onSuccess: ({ ev, coverFailed }) => {
      qc.invalidateQueries({ queryKey: ['events'] })
      qc.invalidateQueries({ queryKey: ['dashboard'] })
      if (coverFailed) toast.show('The event was created, but the cover photograph could not be added. You can add it in Settings.', 'info')
      else toast.show('Event created successfully.', 'success')
      navigate(`/app/events/${ev.id}`)
    },
  })

  if (active && !can('events.create'))
    return (
      <PermissionDenied title="Creating events is not enabled for you">
        Only the Studio owner (or members granted “Create events”) can create new events.
      </PermissionDenied>
    )

  return (
    <div className="wizard">
      <PageHeader title="Create an event" subtitle="Only the name is needed. Everything else can be added later." />
      <ol className="wizard-steps" aria-label="Steps">
        <li aria-current={step === 1 ? 'step' : undefined}>
          <span>1</span> Event details
        </li>
        <li aria-current={step === 2 ? 'step' : undefined}>
          <span>2</span> Client and team <em className="font-normal not-italic text-muted">(optional)</em>
        </li>
      </ol>
      <form
        onSubmit={(e) => {
          e.preventDefault()
          if (step === 1) setStep(2)
          else create.mutate()
        }}
      >
        {step === 1 && (
          <Card className="grid gap-4 sm:grid-cols-2">
            <TextField className="sm:col-span-2" label="Event name" value={name} onChange={(e) => setName(e.target.value)} required maxLength={200} autoFocus placeholder="Priya & Arjun’s wedding" />
            <SelectField label="Event type" value={typeChoice} onChange={(e) => setTypeChoice(e.target.value)}>
              <option value="">Not set</option>
              {EVENT_TYPES.map((t) => (
                <option key={t.value} value={t.value}>
                  {t.label}
                </option>
              ))}
              <option value={CUSTOM_TYPE}>Custom…</option>
            </SelectField>
            {typeChoice === CUSTOM_TYPE ? (
              <TextField label="Custom type" value={customType} onChange={(e) => setCustomType(e.target.value)} maxLength={60} placeholder="e.g. Naming ceremony" />
            ) : (
              <TextField label="Location (optional)" value={location} onChange={(e) => setLocation(e.target.value)} maxLength={160} />
            )}
            {typeChoice === CUSTOM_TYPE && (
              <TextField className="sm:col-span-2" label="Location (optional)" value={location} onChange={(e) => setLocation(e.target.value)} maxLength={160} />
            )}
            <TextField label="Date (optional)" type="date" value={date} onChange={(e) => setDate(e.target.value)} />
            <TextField label="End date, for several days (optional)" type="date" value={endDate} min={date || undefined} onChange={(e) => setEndDate(e.target.value)} error={dateError} />
            <div className="grid gap-3 sm:col-span-2">
              <TextAreaField
                label="Description (optional)"
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                maxLength={1500}
                rows={3}
                placeholder="Write short details (e.g. Outdoor 10K community run, 400 participants, live music) and refine it below."
                hint="Shown to your team. Keep names and contact details out of it if you plan to use the writing helper."
              />
              <DescriptionAssist eventType={eventType} place={location} currentText={description} onUse={setDescription} />
            </div>
            <div className="sm:col-span-2">
              <span className="mb-1.5 block text-sm font-medium">Cover photograph (optional)</span>
              <div className="cover-pick">
                {coverUrl ? <img className="cover-preview" src={coverUrl} alt="Selected cover" /> : <span className="cover-preview"><Icon name="photo" /></span>}
                <div className="grid gap-2">
                  <input
                    aria-label="Choose a cover photograph"
                    type="file"
                    accept="image/jpeg,image/png,image/webp"
                    onChange={(e) => setCover(e.target.files?.[0] ?? null)}
                    className="text-sm"
                  />
                  {cover && (
                    <button type="button" className="w-fit text-sm text-brand-700 underline" onClick={() => setCover(null)}>
                      Remove cover
                    </button>
                  )}
                </div>
              </div>
            </div>
          </Card>
        )}
        {step === 2 && (
          <Card className="grid gap-4 sm:grid-cols-2">
            <p className="text-sm text-muted sm:col-span-2">
              Client details and notes are for you and your team only. They are never shown to guests.
            </p>
            <TextField label="Client or organiser name" value={clientName} onChange={(e) => setClientName(e.target.value)} maxLength={120} />
            <TextField label="Contact email" type="email" value={clientEmail} onChange={(e) => setClientEmail(e.target.value)} maxLength={254} />
            <PhoneField label="Contact phone" value={clientPhone} onChange={setClientPhone} />
            <TextAreaField className="sm:col-span-2" label="Internal notes" value={notes} onChange={(e) => setNotes(e.target.value)} maxLength={2000} rows={3} />
            {can('team.view') && (
              <fieldset className="sm:col-span-2">
                <legend className="mb-1.5 text-sm font-medium">Assign team members</legend>
                {members.isPending && <p className="text-sm text-muted">Loading your team…</p>}
                {members.data && people.length === 0 && (
                  <p className="text-sm text-muted">
                    No other photographers, collaborators or organisers yet. You can invite people from the Team page and assign them to this event later.
                  </p>
                )}
                <ul className="person-pick">
                  {people.map((p) => (
                    <li key={p.user_id}>
                      <CheckField
                        label={`${p.display_name} · ${p.role_label}`}
                        hint={p.role === 'photographer' ? 'Photographers can already work on every event; this marks them on this one.' : 'Can open only the events they are assigned to.'}
                        checked={team.has(p.user_id)}
                        onChange={(e) => {
                          const next = new Set(team)
                          if (e.target.checked) next.add(p.user_id)
                          else next.delete(p.user_id)
                          setTeam(next)
                        }}
                      />
                    </li>
                  ))}
                </ul>
              </fieldset>
            )}
          </Card>
        )}
        {create.error && (planLimitOf(create.error) ? <PlanLimitNotice error={create.error} className="mt-4" /> : <Alert className="mt-4">{create.error.message}</Alert>)}
        <div className="mt-5 flex flex-wrap justify-between gap-2">
          <Button variant="ghost" onClick={() => (step === 2 ? setStep(1) : navigate('/app/events'))}>
            {step === 2 ? 'Back' : 'Cancel'}
          </Button>
          <div className="flex gap-2">
            {step === 1 && (
              <Button type="button" variant="secondary" disabled={!name.trim() || !!dateError} loading={create.isPending} onClick={() => create.mutate()}>
                Create without client details
              </Button>
            )}
            {step === 1 ? (
              <Button type="submit" disabled={!name.trim() || !!dateError}>
                Next
              </Button>
            ) : (
              <Button type="submit" loading={create.isPending} disabled={!name.trim()}>
                Create event
              </Button>
            )}
          </div>
        </div>
      </form>
    </div>
  )
}
