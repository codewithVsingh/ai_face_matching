import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { invitationApi } from '../../api/photographer'
import type { InvitationSettingsInput, InvitationState } from '../../api/types'
import { Alert, Button, Card, CheckField, TextField, useToast } from '../../components/ui'
import { instantToLocalInput, localInputToInstant } from './invitationModel'

const selectCls = 'select-control h-11 w-full rounded-lg border border-line-strong bg-surface pl-3 pr-9 text-[15px]'
const REMIND_CHOICES: { value: string; label: string }[] = [
  { value: '', label: 'No automatic reminder' },
  { value: '0', label: 'On the day' },
  ...[1, 2, 3, 4, 5, 6, 7, 10, 14].map((n) => ({ value: String(n), label: n === 1 ? '1 day before' : `${n} days before` })),
]

/** The RSVP rules and the password. They take effect immediately and are saved on their own (they are not part of the draft). */
export function RulesCard({ eventId, state, canManage, onState }: { eventId: string; state: InvitationState; canManage: boolean; onState: (s: InvitationState) => void }) {
  const toast = useToast()
  const qc = useQueryClient()
  const r = state.rules
  const [enabled, setEnabled] = useState(r.rsvp_enabled)
  const [deadline, setDeadline] = useState(instantToLocalInput(r.rsvp_deadline_at))
  const [capacity, setCapacity] = useState(r.capacity_total === null ? '' : String(r.capacity_total))
  const [maxGuests, setMaxGuests] = useState(String(r.max_guests_per_reply))
  const [remind, setRemind] = useState(r.remind_days_before === null ? '' : String(r.remind_days_before))
  const [password, setPassword] = useState('')
  const [dropPassword, setDropPassword] = useState(false)
  const [problem, setProblem] = useState<string | null>(null)

  const save = useMutation({
    mutationFn: () => {
      const body: InvitationSettingsInput = {}
      if (enabled !== r.rsvp_enabled) body.rsvp_enabled = enabled
      const nextDeadline = localInputToInstant(deadline)
      const sameDeadline = (nextDeadline === null && r.rsvp_deadline_at === null) || (nextDeadline !== null && r.rsvp_deadline_at !== null && new Date(nextDeadline).getTime() === new Date(r.rsvp_deadline_at).getTime())
      if (!sameDeadline) body.rsvp_deadline_at = nextDeadline
      const cap = capacity.trim() === '' ? null : Number(capacity)
      if (cap !== r.capacity_total) body.capacity_total = cap
      if (Number(maxGuests) !== r.max_guests_per_reply) body.max_guests_per_reply = Number(maxGuests)
      const days = remind === '' ? null : Number(remind)
      if (days !== r.remind_days_before) body.remind_days_before = days
      if (password) body.password = password
      else if (dropPassword) body.clear_password = true
      return invitationApi.settings(eventId, body)
    },
    onSuccess: (s) => {
      setPassword('')
      setDropPassword(false)
      onState(s)
      void qc.invalidateQueries({ queryKey: ['invitation', eventId] })
      toast.show('Reply rules saved. They apply to guests straight away.', 'success')
    },
  })

  const submit = () => {
    const cap = capacity.trim()
    if (cap !== '' && (!/^\d+$/.test(cap) || Number(cap) < 1 || Number(cap) > 5000)) return setProblem('Places must be a whole number from 1 to 5000, or empty for no limit.')
    if (password && password.length < 4) return setProblem('A password needs at least 4 characters.')
    if (deadline && localInputToInstant(deadline) === null) return setProblem('That deadline is not a valid date and time.')
    setProblem(null)
    save.mutate()
  }

  return (
    <Card>
      <h2 className="font-display text-lg font-semibold">Replies (RSVP) and access</h2>
      <p className="mt-1 text-sm text-muted">These rules apply to guests as soon as you save them. Your text and look above are a draft until you publish.</p>
      <fieldset disabled={!canManage || save.isPending} className="mt-4 space-y-4 disabled:opacity-70">
        <CheckField label="Collect replies" hint="Guests answer Yes, Maybe or No and say how many people are coming." checked={enabled} onChange={(e) => setEnabled(e.target.checked)} />
        <div className="grid gap-4 sm:grid-cols-2">
          <TextField label="Reply by" type="datetime-local" value={deadline} onChange={(e) => setDeadline(e.target.value)} hint="After this moment new replies and changes are refused. Guests can still withdraw. Empty = no deadline." />
          <TextField label="Places" inputMode="numeric" value={capacity} onChange={(e) => setCapacity(e.target.value)} placeholder="No limit" hint="Counts the people who said Yes, not the replies. When it is full, new Yes replies are refused." />
          <label className="block text-sm font-medium">
            Most people in one reply
            <select className={`${selectCls} mt-1.5`} value={maxGuests} onChange={(e) => setMaxGuests(e.target.value)}>
              {Array.from({ length: 10 }, (_, i) => i + 1).map((n) => (
                <option key={n} value={n}>
                  {n}
                </option>
              ))}
            </select>
          </label>
          <label className="block text-sm font-medium">
            Reminder e-mail
            <select className={`${selectCls} mt-1.5`} value={remind} onChange={(e) => setRemind(e.target.value)}>
              {REMIND_CHOICES.map((o) => (
                <option key={o.value} value={o.value}>
                  {o.label}
                </option>
              ))}
            </select>
            <span className="mt-1.5 block text-sm font-normal text-muted">Sent once, only to guests who said Yes or Maybe and confirmed their address.</span>
          </label>
        </div>
        {!state.mail_configured && <Alert tone="warn">E-mail is not set up on this server yet, so guests are not offered an e-mail box and no reminder can be sent. You can still copy a reminder text for WhatsApp from the replies page.</Alert>}
        <div>
          <TextField
            label={r.has_password ? 'New password' : 'Password (optional)'}
            type="password"
            autoComplete="new-password"
            value={password}
            onChange={(e) => (setPassword(e.target.value), e.target.value && setDropPassword(false))}
            hint={r.has_password ? 'A password is set. Type a new one to change it. Everyone must enter it again.' : 'Guests type it once to open the page. Anyone you tell can pass it on.'}
          />
          {r.has_password && (
            <CheckField className="mt-2" label="Remove the password" checked={dropPassword} disabled={!!password} onChange={(e) => setDropPassword(e.target.checked)} />
          )}
        </div>
      </fieldset>
      {(problem || save.error) && <Alert className="mt-3">{problem ?? save.error?.message}</Alert>}
      {canManage && (
        <div className="mt-4">
          <Button size="sm" onClick={submit} loading={save.isPending}>
            Save reply rules
          </Button>
        </div>
      )}
    </Card>
  )
}
