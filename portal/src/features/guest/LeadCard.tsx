import { useMutation } from '@tanstack/react-query'
import { useState } from 'react'
import { guestCorporate } from '../../api/guest'
import { ApiError } from '../../api/http'
import { Alert, Button, CheckField, TextField } from '../../components/ui'
import { useGuestCorporate } from '../../pages/guest/hooks'

/**
 * The host's optional "stay in touch" card. Never needed to see or download photos. The words next to
 * the box are exactly what the host set (and what is stored with the answer); the box starts unticked.
 * Nothing here is connected to which photos the guest looked at or searched for.
 */
export function LeadCard() {
  const q = useGuestCorporate()
  const card = q.data?.lead
  const [email, setEmail] = useState('')
  const [name, setName] = useState('')
  const [company, setCompany] = useState('')
  const [agree, setAgree] = useState(false)
  const send = useMutation({
    mutationFn: () =>
      guestCorporate.sendLead({
        email: email.trim(),
        name: card?.ask_name ? name.trim() || null : null,
        company: card?.ask_company ? company.trim() || null : null,
        consent: agree,
        notice_version: card?.notice_version ?? 0,
      }),
    onError: (e) => {
      if (e instanceof ApiError && e.status === 409 && e.code === 'notice_changed') void q.refetch() // the host changed the words: show the new ones
    },
  })
  if (!card) return null
  const err = send.error instanceof ApiError ? send.error : null
  const message = !err
    ? null
    : err.code === 'notice_changed'
      ? 'The wording was just updated. Please read it again and tick the box if you still agree.'
      : err.code === 'preview'
        ? 'This is a preview, so nothing is sent.'
        : err.code === 'closed'
          ? 'This is not taking more details right now.'
          : err.status === 429
            ? 'Too many tries for now. Please wait a while and try again.'
            : 'That didn’t work. Check the address and try again.'
  return (
    <section className="rounded-2xl border border-line bg-surface p-5" aria-labelledby="lead-title">
      <h2 id="lead-title" className="guest-serif text-xl font-medium">
        {card.headline}
      </h2>
      {send.isSuccess ? (
        <Alert tone="good" className="mt-3">
          {send.data.verification === 'email' ? (
            <>
              Thank you. We sent a message to <strong>{email.trim()}</strong> to confirm it is really you. Nothing is shared until you confirm; if it does not arrive in a few minutes, look in your spam folder.
            </>
          ) : (
            <>Thank you. Your details were saved for {card.recipient}. This server cannot send e-mail, so your address was not confirmed. You can ask {card.recipient} to delete your details at any time.</>
          )}
        </Alert>
      ) : (
        <form
          className="mt-3 space-y-3"
          onSubmit={(e) => {
            e.preventDefault()
            send.mutate()
          }}
        >
          <p className="text-sm text-muted">Optional. You can see and download photos without this.</p>
          <TextField label="Your e-mail address" type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
          {card.ask_name && <TextField label="Your name (optional)" autoComplete="name" maxLength={100} value={name} onChange={(e) => setName(e.target.value)} />}
          {card.ask_company && <TextField label="Your company (optional)" autoComplete="organization" maxLength={100} value={company} onChange={(e) => setCompany(e.target.value)} />}
          <CheckField label={card.notice} checked={agree} onChange={(e) => setAgree(e.target.checked)} />
          {message && <Alert>{message}</Alert>}
          {card.preview && <Alert tone="neutral">Preview: the card is shown as guests see it, but it cannot be sent.</Alert>}
          <Button type="submit" loading={send.isPending} disabled={!agree || !email.trim() || card.preview}>
            Send my details
          </Button>
        </form>
      )}
    </section>
  )
}
