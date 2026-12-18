import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useId, useState } from 'react'
import { inviteApi } from '../../api/invite'
import { ApiError } from '../../api/http'
import type { OwnReply, PublicGuest, PublicRsvpRules, RsvpAnswer, RsvpInput, RsvpSaved } from '../../api/types'
import { ANSWERS, CLOSED_WORDS, answerLabel, deadlineText, remembered, replyProblem, spotsText } from './invitationModel'

type Props = {
  token: string
  pass: string | null
  rules: PublicRsvpRules
  mailAvailable: boolean
  /** 22.7: the guest-list person this personal link is for, and the signature that proves it */
  guest?: PublicGuest | null
  guestSig?: string | null
  /** called after any change so the page can refresh the places left */
  onChanged: () => void
}

const mailNote = (saved: RsvpSaved | null, reply: OwnReply) => {
  if (saved?.email === 'not_available') return 'E-mail is not set up for this invitation, so no message will be sent.'
  if (reply.email_state === 'pending') return `We sent a message to ${reply.email_hint ?? 'your address'}. Press Confirm in it to get a reminder. Until then we keep nothing but the address.`
  if (reply.email_state === 'active') return `You will get one reminder at ${reply.email_hint ?? 'your address'} before the event.`
  return null
}

/** The RSVP card: reply, see your reply, change it, withdraw it. */
export function RsvpForm({ token, pass, rules, mailAvailable, guest = null, guestSig = null, onChanged }: Props) {
  const qc = useQueryClient()
  const [edit, setEdit] = useState<string | null>(() => remembered.edit(token))
  const [editing, setEditing] = useState(false)
  const [saved, setSaved] = useState<RsvpSaved | null>(null)
  const own = useQuery({ queryKey: ['invite-reply', token, edit], queryFn: () => inviteApi.ownReply(token, pass, edit as string), enabled: !!edit, retry: false })
  const gone = own.error instanceof ApiError && own.error.status === 404
  useEffect(() => {
    // the host removed it, or it was withdrawn on another device: forget the stored key
    if (gone) {
      remembered.setEdit(token, null)
      setEdit(null)
    }
  }, [gone, token])

  const withdraw = useMutation({
    mutationFn: () => inviteApi.withdraw(token, pass, edit as string),
    onSuccess: () => {
      remembered.setEdit(token, null)
      setEdit(null)
      setSaved(null)
      setEditing(false)
      onChanged()
    },
  })
  const [asking, setAsking] = useState(false)
  const headingId = useId()
  const reply = edit ? own.data : undefined

  if (edit && own.isPending) return <section className="iv-card iv-rsvp" aria-busy="true" aria-label="Your reply"><p className="iv-note">Loading your reply…</p></section>

  if (reply && !editing) {
    const note = mailNote(saved, reply)
    return (
      <section className="iv-card iv-rsvp" aria-labelledby={headingId}>
        <h2 id={headingId} className="iv-h2">
          {reply.attending === 'no' ? 'Thank you for letting us know' : 'You are on the list'}
        </h2>
        <p className="iv-strong" data-testid="reply-summary">
          {reply.name}: {answerLabel(reply.attending)}
          {reply.attending !== 'no' && ` · ${reply.guests} ${reply.guests === 1 ? 'person' : 'people'}`}
        </p>
        {reply.note && <p className="iv-note">“{reply.note}”</p>}
        {note && (
          <p className="iv-notice" role="status">
            {note}
          </p>
        )}
        <p className="iv-note">This reply is saved on this device. Open the invitation here again to change or withdraw it.</p>
        {withdraw.error && (
          <p role="alert" className="iv-error">
            {replyProblem(withdraw.error)}
          </p>
        )}
        <div className="iv-actions">
          {rules.open && (
            <button type="button" className="iv-btn" onClick={() => setEditing(true)}>
              Change my reply
            </button>
          )}
          {asking ? (
            <>
              <button type="button" className="iv-btn iv-btn-danger" disabled={withdraw.isPending} onClick={() => withdraw.mutate()}>
                Yes, withdraw it
              </button>
              <button type="button" className="iv-btn iv-btn-ghost" onClick={() => setAsking(false)}>
                Keep my reply
              </button>
            </>
          ) : (
            <button type="button" className="iv-btn iv-btn-ghost" onClick={() => setAsking(true)}>
              Withdraw my reply
            </button>
          )}
        </div>
        {!rules.open && rules.reason && <p className="iv-note">{CLOSED_WORDS[rules.reason]} You can still withdraw your reply.</p>}
      </section>
    )
  }

  const declineOnly = !rules.open && !reply && rules.reason === 'full' && !!rules.can_decline
  if (!rules.open && !reply && !declineOnly) {
    if (rules.reason === 'disabled' || !rules.reason) return null
    return (
      <section className="iv-card iv-rsvp" aria-labelledby={headingId}>
        <h2 id={headingId} className="iv-h2">
          RSVP
        </h2>
        <p className="iv-strong">{CLOSED_WORDS[rules.reason]}</p>
      </section>
    )
  }

  return (
    <ReplyForm
      key={editing ? 'edit' : 'new'}
      token={token}
      pass={pass}
      rules={rules}
      mailAvailable={mailAvailable}
      editToken={editing ? edit : null}
      initial={editing ? (reply ?? null) : null}
      guest={guest}
      guestSig={guestSig}
      declineOnly={declineOnly}
      onCancel={editing ? () => setEditing(false) : null}
      onSaved={(s) => {
        remembered.setEdit(token, s.edit_token)
        setEdit(s.edit_token)
        setSaved(s)
        setEditing(false)
        // refresh by key: the query for the new edit token starts by itself, and an unchanged token is refetched here
        void qc.invalidateQueries({ queryKey: ['invite-reply', token] })
        onChanged()
      }}
    />
  )
}

type FormProps = {
  token: string
  pass: string | null
  rules: PublicRsvpRules
  mailAvailable: boolean
  editToken: string | null
  initial: OwnReply | null
  guest: PublicGuest | null
  guestSig: string | null
  declineOnly: boolean
  onCancel: (() => void) | null
  onSaved: (s: RsvpSaved) => void
}

function ReplyForm({ token, pass, rules, mailAvailable, editToken, initial, guest, guestSig, declineOnly, onCancel, onSaved }: FormProps) {
  const [name, setName] = useState(initial?.name ?? guest?.name ?? '')
  const maxPeople = guest ? guest.max_people : rules.max_guests
  const [companions, setCompanions] = useState<string[]>(initial?.companions ?? [])
  const [answer, setAnswer] = useState<RsvpAnswer | null>(initial?.attending ?? null)
  const [guests, setGuests] = useState(initial && initial.attending !== 'no' ? initial.guests : 1)
  const [note, setNote] = useState(initial?.note ?? '')
  const [wantMail, setWantMail] = useState(false)
  const [email, setEmail] = useState('')
  const [stopMail, setStopMail] = useState(false)
  const [local, setLocal] = useState<string | null>(null)
  const id = useId()
  const spots = spotsText(rules)
  const hasAddress = !!initial && initial.email_state !== 'none'

  const send = useMutation({
    mutationFn: () => {
      const body: RsvpInput = {
        name: name.trim(),
        attending: answer as RsvpAnswer,
        guests: answer === 'no' ? 0 : guests,
        note: note.trim() || null,
        email: wantMail && email.trim() ? email.trim() : null,
        email_consent: wantMail && !!email.trim(),
        companions: answer === 'no' ? [] : companions.slice(0, Math.max(guests - 1, 0)).map((c) => c.trim()).filter(Boolean),
        guest: guestSig ?? undefined,
      }
      return editToken ? inviteApi.changeReply(token, pass, editToken, { ...body, remove_email: stopMail }) : inviteApi.reply(token, pass, body)
    },
    onSuccess: onSaved,
  })

  const submit = (e: React.FormEvent) => {
    e.preventDefault()
    if (!name.trim()) return setLocal('Please type your name.')
    if (!answer) return setLocal('Please choose Yes, Maybe or No.')
    if (wantMail && !email.trim()) return setLocal('Type the e-mail address, or untick the box.')
    setLocal(null)
    send.mutate()
  }

  return (
    <section className="iv-card iv-rsvp" aria-labelledby={`${id}-h`}>
      <h2 id={`${id}-h`} className="iv-h2">
        {editToken ? 'Change your reply' : declineOnly ? 'Let the hosts know' : guest ? `Will you come, ${guest.name}?` : 'Will you come?'}
      </h2>
      {declineOnly && <p className="iv-strong">Every place is taken, but you can still tell the hosts you cannot come.</p>}
      {guest?.replied && !editToken && <p className="iv-notice" role="status">You already replied. Sending again changes that reply.</p>}
      <p className="iv-note">
        {[spots, rules.deadline_at ? `Please reply by ${deadlineText(rules.deadline_at)}` : null].filter(Boolean).join(' · ') || 'Let the hosts know.'}
      </p>
      <form onSubmit={submit} noValidate className="iv-form">
        <div>
          <label htmlFor={`${id}-name`} className="iv-field-label">
            Your name
          </label>
          <input id={`${id}-name`} className="iv-input" value={name} maxLength={100} autoComplete="name" onChange={(e) => setName(e.target.value)} />
        </div>

        <fieldset className="iv-choices">
          <legend className="iv-field-label">Your answer</legend>
          {ANSWERS.filter((a) => !declineOnly || a.id === 'no').map((a) => (
            <label key={a.id} className="iv-choice">
              <input type="radio" name={`${id}-answer`} className="sr-only" checked={answer === a.id} onChange={() => setAnswer(a.id)} />
              <span>{a.label}</span>
            </label>
          ))}
        </fieldset>

        {answer && answer !== 'no' && (
          <div>
            <p className="iv-field-label" id={`${id}-count`}>
              How many people, including you?
            </p>
            <div className="iv-stepper" role="group" aria-labelledby={`${id}-count`}>
              <button type="button" className="iv-step" aria-label="One person fewer" disabled={guests <= 1} onClick={() => setGuests((g) => Math.max(1, g - 1))}>
                −
              </button>
              <output aria-live="polite" className="iv-count">
                {guests}
              </output>
              <button type="button" className="iv-step" aria-label="One person more" disabled={guests >= maxPeople} onClick={() => setGuests((g) => Math.min(maxPeople, g + 1))}>
                +
              </button>
              <span className="iv-note">up to {maxPeople}</span>
            </div>
            {guests > 1 && (
              <div className="iv-form">
                <p className="iv-note">Who is coming with you? (optional)</p>
                {Array.from({ length: guests - 1 }, (_, i) => (
                  <input key={i} className="iv-input" aria-label={`Name of guest ${i + 2}`} maxLength={80} value={companions[i] ?? ''} onChange={(e) => setCompanions((c) => Object.assign([...c], { [i]: e.target.value }))} />
                ))}
              </div>
            )}
          </div>
        )}

        <div>
          <label htmlFor={`${id}-note`} className="iv-field-label">
            A note for the hosts <span className="iv-note">(optional)</span>
          </label>
          <textarea id={`${id}-note`} className="iv-input iv-textarea" rows={2} maxLength={300} value={note} onChange={(e) => setNote(e.target.value)} />
        </div>

        {mailAvailable && (
          <div className="iv-mail">
            {hasAddress && (
              <label className="iv-check">
                <input type="checkbox" checked={stopMail} onChange={(e) => (setStopMail(e.target.checked), e.target.checked && setWantMail(false))} />
                <span>Stop e-mails and delete my address ({initial?.email_hint})</span>
              </label>
            )}
            {!stopMail && (
              <>
                <label className="iv-check">
                  <input type="checkbox" checked={wantMail} onChange={(e) => setWantMail(e.target.checked)} />
                  <span>{hasAddress ? 'Use a different address' : 'E-mail me a confirmation and one reminder'}</span>
                </label>
                {wantMail && (
                  <div>
                    <label htmlFor={`${id}-email`} className="iv-field-label">
                      Your e-mail address
                    </label>
                    <input id={`${id}-email`} type="email" className="iv-input" value={email} maxLength={200} autoComplete="email" onChange={(e) => setEmail(e.target.value)} />
                    <p className="iv-note">
                      Used only to send you one confirmation (press Confirm in it) and one reminder before the event. It is deleted when you unsubscribe or withdraw, and 14 days after the event.
                    </p>
                  </div>
                )}
              </>
            )}
          </div>
        )}

        {(local || send.error) && (
          <p role="alert" className="iv-error">
            {local ?? replyProblem(send.error)}
          </p>
        )}
        <div className="iv-actions">
          <button type="submit" className="iv-btn" disabled={send.isPending}>
            {send.isPending ? 'Sending…' : editToken ? 'Save my reply' : 'Send my reply'}
          </button>
          {onCancel && (
            <button type="button" className="iv-btn iv-btn-ghost" onClick={onCancel}>
              Cancel
            </button>
          )}
        </div>
        <p className="iv-note">Only the hosts see your reply. You can change or withdraw it from this device at any time.</p>
      </form>
    </section>
  )
}
