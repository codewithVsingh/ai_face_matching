import { useMutation } from '@tanstack/react-query'
import { useSearchParams } from 'react-router'
import { leadMailApi } from '../../api/guest'
import { ApiError } from '../../api/http'
import { Alert, Button, Card } from '../../components/ui'
import { APP_NAME } from '../../lib/brand'

function Shell({ children }: { children: React.ReactNode }) {
  return (
    <main className="mx-auto max-w-md px-4 py-16">
      <p className="text-center font-display text-lg font-semibold">{APP_NAME}</p>
      <Card className="mt-6">{children}</Card>
    </main>
  )
}

/** `/l/mail/confirm?t=...` - a button, not an automatic action: mail scanners open links. */
export function LeadMailConfirm() {
  const [params] = useSearchParams()
  const token = params.get('t') ?? ''
  const confirm = useMutation({ mutationFn: () => leadMailApi.confirm(token) })
  return (
    <Shell>
      {confirm.isSuccess ? (
        <>
          <h1 className="font-display text-2xl font-semibold">Thank you, you’re confirmed</h1>
          <p className="mt-2 text-[15px] text-muted">
            <strong>{confirm.data.recipient}</strong> may contact you about <strong>{confirm.data.event_name}</strong>, as you agreed. You can withdraw at any time from the link in any message they send you.
          </p>
        </>
      ) : (
        <>
          <h1 className="font-display text-2xl font-semibold">Confirm it’s you?</h1>
          <p className="mt-2 text-[15px] text-muted">You gave your e-mail address at an event so the hosts can stay in touch. Confirm to complete it. If this wasn’t you, just close this page and nothing happens.</p>
          {confirm.error && (
            <Alert className="mt-4">
              {confirm.error instanceof ApiError && confirm.error.status === 404
                ? 'This link isn’t working any more. It may have expired (after 2 days) or you already withdrew your details.'
                : 'That didn’t work. Please try again.'}
            </Alert>
          )}
          <Button className="mt-5 w-full" size="lg" loading={confirm.isPending} disabled={!token} onClick={() => confirm.mutate()}>
            Yes, that was me
          </Button>
        </>
      )}
    </Shell>
  )
}

/** `/l/mail/withdraw?t=...` */
export function LeadMailWithdraw() {
  const [params] = useSearchParams()
  const token = params.get('t') ?? ''
  const stop = useMutation({ mutationFn: () => leadMailApi.withdraw(token) })
  return (
    <Shell>
      {stop.isSuccess ? (
        <>
          <h1 className="font-display text-2xl font-semibold">Your details are deleted</h1>
          <p className="mt-2 text-[15px] text-muted">Your e-mail address and anything else you gave were removed, and you won’t hear from them through this event.</p>
        </>
      ) : (
        <>
          <h1 className="font-display text-2xl font-semibold">Delete your details?</h1>
          <p className="mt-2 text-[15px] text-muted">We’ll delete your e-mail address and anything else you gave at this event, and any message still waiting to be sent to you is cancelled.</p>
          {stop.error && <Alert className="mt-4">That didn’t work. Please try again.</Alert>}
          <Button className="mt-5 w-full" size="lg" loading={stop.isPending} disabled={!token} onClick={() => stop.mutate()}>
            Delete my details
          </Button>
        </>
      )}
    </Shell>
  )
}
