import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { guestCorporate } from '../../api/guest'
import { ApiError } from '../../api/http'
import type { GuestSession } from '../../api/types'
import { Alert, Button, CheckField, PageSpinner, TextField } from '../../components/ui'
import { useGuestCorporate } from '../../pages/guest/hooks'

/**
 * The studio asks for a name and e-mail before the gallery opens. What the guest agrees to in order to open
 * it is one ticked sentence; being contacted is a SEPARATE box that starts unticked and may stay that way, so
 * nobody is made to agree to marketing to see their photos. Nothing here is linked to what they look at.
 */
export function LeadGate({ session, onLeave }: { session: GuestSession; onLeave: () => void }) {
  const qc = useQueryClient()
  const q = useGuestCorporate()
  const card = q.data?.lead
  const [email, setEmail] = useState('')
  const [name, setName] = useState('')
  const [company, setCompany] = useState('')
  const [agree, setAgree] = useState(false)
  const [marketing, setMarketing] = useState(false)
  const send = useMutation({
    mutationFn: () =>
      guestCorporate.sendLead({
        email: email.trim(),
        name: card?.ask_name ? name.trim() || null : null,
        company: card?.ask_company ? company.trim() || null : null,
        consent: agree,
        marketing,
        notice_version: card?.notice_version ?? 0,
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['guest'] }), // the session now says the gallery is open
    onError: (e) => {
      if (e instanceof ApiError && e.status === 409 && e.code === 'notice_changed') void q.refetch()
    },
  })
  if (q.isPending) return <PageSpinner label="Loading" />
  const err = send.error instanceof ApiError ? send.error : null
  const message = !err
    ? null
    : err.code === 'notice_changed'
      ? 'The wording was just updated. Please read it again and tick the box if you still agree.'
      : err.status === 429
        ? 'Too many tries for now. Please wait a while and try again.'
        : 'That didn’t work. Check the address and try again.'
  return (
    <div className="guest-root">
      <main id="main" className="mx-auto flex min-h-dvh max-w-md flex-col justify-center gap-4 p-5">
        <div>
          <p className="text-sm text-muted">{session.studio.name}</p>
          <h1 className="guest-serif text-3xl">{session.event.name}</h1>
        </div>
        <section className="rounded-2xl border border-line bg-surface p-5" aria-labelledby="gate-title">
          <h2 id="gate-title" className="guest-serif text-xl font-medium">
            Open the gallery
          </h2>
          <p className="mt-1 text-sm text-muted">Give your e-mail address to see the photos.</p>
          <form
            className="mt-3 space-y-3"
            onSubmit={(e) => {
              e.preventDefault()
              send.mutate()
            }}
          >
            <TextField label="Your e-mail address" type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
            {card?.ask_name && <TextField label="Your name" autoComplete="name" maxLength={100} value={name} onChange={(e) => setName(e.target.value)} />}
            {card?.ask_company && <TextField label="Your company (optional)" autoComplete="organization" maxLength={100} value={company} onChange={(e) => setCompany(e.target.value)} />}
            <CheckField label={card?.gate_notice ?? ''} checked={agree} onChange={(e) => setAgree(e.target.checked)} />
            <CheckField label={card?.notice ?? ''} checked={marketing} onChange={(e) => setMarketing(e.target.checked)} />
            <p className="text-xs text-muted">The second box is optional: leave it empty and you still see all the photos.</p>
            {message && <Alert>{message}</Alert>}
            <Button type="submit" loading={send.isPending} disabled={!agree || !email.trim()}>
              Open the gallery
            </Button>
          </form>
        </section>
        <button type="button" className="self-start text-sm underline" onClick={onLeave}>
          Leave this event
        </button>
      </main>
    </div>
  )
}
