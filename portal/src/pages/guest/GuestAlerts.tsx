import { useMutation } from '@tanstack/react-query'
import { useSearchParams } from 'react-router'
import { guestExtras } from '../../api/guest'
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

/** `/g/alerts/confirm?t=...` - a button, not an automatic action: mail scanners open links. */
export function GuestAlertConfirm() {
  const [params] = useSearchParams()
  const token = params.get('t') ?? ''
  const confirm = useMutation({ mutationFn: () => guestExtras.confirmAlerts(token) })
  return (
    <Shell>
      {confirm.isSuccess ? (
        <>
          <h1 className="font-display text-2xl font-semibold">Alerts are on</h1>
          <p className="mt-2 text-[15px] text-muted">
            We’ll e-mail you when more photos are added to <strong>{confirm.data.event_name}</strong>, at most a few times, and every e-mail has
            an unsubscribe link. Your address is used only for this event.
          </p>
        </>
      ) : (
        <>
          <h1 className="font-display text-2xl font-semibold">Turn on photo alerts?</h1>
          <p className="mt-2 text-[15px] text-muted">
            You asked to be told when more photos are added to an event gallery. Confirm to start. If this wasn’t you, just close this page.
          </p>
          {confirm.error && (
            <Alert className="mt-4">
              {confirm.error instanceof ApiError && confirm.error.status === 404
                ? 'This link isn’t working any more. It may have expired (after 2 days) or the gallery link was switched off.'
                : 'That didn’t work. Please try again.'}
            </Alert>
          )}
          <Button className="mt-5 w-full" size="lg" loading={confirm.isPending} disabled={!token} onClick={() => confirm.mutate()}>
            Yes, e-mail me
          </Button>
        </>
      )}
    </Shell>
  )
}

/** `/g/alerts/unsubscribe?t=...` */
export function GuestAlertUnsubscribe() {
  const [params] = useSearchParams()
  const token = params.get('t') ?? ''
  const stop = useMutation({ mutationFn: () => guestExtras.unsubscribeAlerts(token) })
  return (
    <Shell>
      {stop.isSuccess ? (
        <>
          <h1 className="font-display text-2xl font-semibold">You’re unsubscribed</h1>
          <p className="mt-2 text-[15px] text-muted">No more e-mails for this event, and your address has been deleted from it.</p>
        </>
      ) : (
        <>
          <h1 className="font-display text-2xl font-semibold">Stop photo alerts?</h1>
          <p className="mt-2 text-[15px] text-muted">We’ll delete your e-mail address from this event and send nothing more.</p>
          {stop.error && <Alert className="mt-4">That didn’t work. Please try again.</Alert>}
          <Button className="mt-5 w-full" size="lg" loading={stop.isPending} disabled={!token} onClick={() => stop.mutate()}>
            Unsubscribe
          </Button>
        </>
      )}
    </Shell>
  )
}
