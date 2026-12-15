import { useMutation } from '@tanstack/react-query'
import { useState } from 'react'
import { guestExtras } from '../../api/guest'
import { ApiError } from '../../api/http'
import { Alert, Button, TextField } from '../../components/ui'
import { useGuestSession } from '../../lib/session'

/**
 * "Tell me when more photos are added" - optional, per event, no account. Only offered when the
 * platform can really send e-mail. The address is kept for this event only and deleted when the guest
 * unsubscribes, the link is switched off or the event closes. No face data is involved: finding new
 * photos of yourself still means searching again with a selfie.
 */
export function AlertsCard() {
  const s = useGuestSession().data
  const [email, setEmail] = useState('')
  const sub = useMutation({ mutationFn: () => guestExtras.subscribeAlerts(email.trim()) })
  if (!s?.alerts_available) return null
  return (
    <section className="rounded-2xl border border-line bg-surface p-5" aria-labelledby="alerts-title">
      <h2 id="alerts-title" className="guest-serif text-xl font-medium">
        Get an e-mail when more photos are added
      </h2>
      {sub.isSuccess ? (
        <Alert tone="good" className="mt-3">
          Check your inbox for <strong>{email.trim()}</strong>: we sent a confirmation link. Alerts only start once you confirm. If it
          doesn’t arrive in a few minutes, look in your spam folder.
        </Alert>
      ) : (
        <form
          className="mt-3 space-y-3"
          onSubmit={(e) => {
            e.preventDefault()
            sub.mutate()
          }}
        >
          <p className="text-sm text-muted">
            Optional. Your address is used only for this event, is never shared or used for anything else, and is deleted when you
            unsubscribe (every e-mail has a link), when the link is switched off or when the event closes. It is not connected to your
            selfie: to find new photos of yourself, search again.
          </p>
          <TextField label="Your e-mail address" type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
          {sub.error && (
            <Alert>
              {sub.error instanceof ApiError && sub.error.status === 429
                ? 'Too many tries for now. Please wait a while and try again.'
                : 'That didn’t work. Check the address and try again.'}
            </Alert>
          )}
          <Button type="submit" loading={sub.isPending} disabled={!email.trim()}>
            Send me a confirmation
          </Button>
        </form>
      )}
    </section>
  )
}
