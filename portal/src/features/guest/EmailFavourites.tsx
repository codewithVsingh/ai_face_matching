import { useMutation } from '@tanstack/react-query'
import { useState } from 'react'
import { guestExtras } from '../../api/guest'
import { Alert, Button, CheckField, TextField } from '../../components/ui'
import { useGuestSession } from '../../lib/session'

/**
 * Phase 27.2: "E-mail me my favourites". The first thing is for the guest alone: a link to their own picks.
 * Sharing the picks with the studio is a separate box, unticked, and does nothing until the address owner
 * says yes on the page in the e-mail. Only offered when the server can really send mail.
 */
export function EmailFavourites({ count }: { count: number }) {
  const s = useGuestSession().data
  const [email, setEmail] = useState('')
  const [share, setShare] = useState(false)
  const send = useMutation({ mutationFn: () => guestExtras.emailFavourites(email.trim(), share) })
  if (!s?.alerts_available || count === 0) return null
  return (
    <section className="mt-6 rounded-2xl border border-line bg-surface p-5" aria-labelledby="fav-mail-title">
      <h2 id="fav-mail-title" className="guest-serif text-xl font-medium">
        E-mail me my favourites
      </h2>
      {send.isSuccess ? (
        <Alert tone="good" className="mt-3">
          Check your inbox for <strong>{email.trim()}</strong>: we sent a link to your {count === 1 ? 'photo' : `${count} photos`}. If it doesn’t arrive in a few minutes, look in your spam folder.
        </Alert>
      ) : (
        <form
          className="mt-3 space-y-3"
          onSubmit={(e) => {
            e.preventDefault()
            send.mutate()
          }}
        >
          <p className="text-sm text-muted">We send you one e-mail with a link to the photos you hearted (it works for about 30 days). Your address is not kept unless you also tick the box below.</p>
          <TextField label="Your e-mail address" type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
          <CheckField
            label={`Also share my picks with ${s.studio.name}`}
            hint={`${s.studio.name} may then see which photos I picked and contact me at this address about prints or albums. Nothing is shared until I say yes on the page in the e-mail. Kept at most 90 days after the event; I can withdraw at any time.`}
            checked={share}
            onChange={(e) => setShare(e.target.checked)}
          />
          {send.error && <Alert>{send.error.message || 'That didn’t work. Check the address and try again.'}</Alert>}
          <Button type="submit" loading={send.isPending} disabled={!email.trim()}>
            E-mail me the link
          </Button>
        </form>
      )}
    </section>
  )
}
