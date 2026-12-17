import { useMutation } from '@tanstack/react-query'
import { useState } from 'react'
import { accountMailApi } from '../../api/billing'
import { Alert, Badge, Button } from '../../components/ui'
import { useMe } from '../../lib/session'

/** Phase 22 (P14-2): is this sign-in address confirmed, and a way to ask for the confirmation again.
 *  When the server has no mail server set up it says so instead of pretending a message was sent. */
function useResend() {
  const [note, setNote] = useState<string | null>(null)
  const m = useMutation({
    mutationFn: accountMailApi.sendVerification,
    onSuccess: (r) => {
      if (r.status === 'already_verified') setNote('This address is already confirmed.')
      else if (r.mail_configured === false) setNote('This server cannot send e-mail yet, so no message was sent. Ask the platform administrator.')
      else setNote('We sent a confirmation link. It is valid for 48 hours. Check your inbox.')
    },
  })
  return { m, note }
}

/** A slim banner at the top of the studio portal while the address is not confirmed. */
export function UnverifiedBanner() {
  const me = useMe()
  const { m, note } = useResend()
  if (!me.data || me.data.email_verified !== false) return null
  return (
    <Alert tone="neutral" className="mb-4 flex flex-wrap items-center gap-3">
      <span className="flex-1">
        {note ?? <>Please confirm your e-mail address (<strong>{me.data.email}</strong>). Plan and payment e-mails are only sent to confirmed addresses.</>}
      </span>
      {!note && (
        <Button size="sm" variant="secondary" loading={m.isPending} onClick={() => m.mutate()}>
          Send the link
        </Button>
      )}
      {m.error && <span className="text-rose-700">{m.error.message}</span>}
    </Alert>
  )
}

/** The same state inside Settings, next to the address. */
export function EmailStatus() {
  const me = useMe()
  const { m, note } = useResend()
  if (!me.data) return null
  const ok = me.data.email_verified !== false
  return (
    <div className="mt-2 flex flex-wrap items-center gap-2 text-sm" data-testid="email-status">
      {ok ? <Badge tone="good">Confirmed</Badge> : <Badge tone="warn">Not confirmed</Badge>}
      {!ok && (
        <Button size="sm" variant="secondary" loading={m.isPending} onClick={() => m.mutate()}>
          Send the confirmation link again
        </Button>
      )}
      {note && <span className="text-muted">{note}</span>}
      {m.error && <span className="text-rose-700">{m.error.message}</span>}
    </div>
  )
}
