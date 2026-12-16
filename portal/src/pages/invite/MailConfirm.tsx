import { useMutation } from '@tanstack/react-query'
import { useSearchParams } from 'react-router'
import { inviteApi } from '../../api/invite'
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

/** `/i/mail/confirm?t=...` - a button, not an automatic action: mail scanners open links. */
export function InviteMailConfirm() {
  const [params] = useSearchParams()
  const token = params.get('t') ?? ''
  const confirm = useMutation({ mutationFn: () => inviteApi.confirmEmail(token) })
  return (
    <Shell>
      {confirm.isSuccess ? (
        <>
          <h1 className="font-display text-2xl font-semibold">Reminder is on</h1>
          <p className="mt-2 text-[15px] text-muted">
            We’ll send you one reminder before <strong>{confirm.data.title}</strong>. Your address is used only for this event, and every message has an
            unsubscribe link.
          </p>
        </>
      ) : (
        <>
          <h1 className="font-display text-2xl font-semibold">Send me a reminder?</h1>
          <p className="mt-2 text-[15px] text-muted">
            You asked for an e-mail reminder about an event you replied to. Confirm to switch it on. If this wasn’t you, just close this page.
          </p>
          {confirm.error && (
            <Alert className="mt-4">
              {confirm.error instanceof ApiError && confirm.error.status === 404
                ? 'This link isn’t working any more. It may have expired (after 2 days), or you changed your reply or the hosts replaced the invitation link.'
                : 'That didn’t work. Please try again.'}
            </Alert>
          )}
          <Button className="mt-5 w-full" size="lg" loading={confirm.isPending} disabled={!token} onClick={() => confirm.mutate()}>
            Yes, remind me
          </Button>
        </>
      )}
    </Shell>
  )
}

/** `/i/mail/unsubscribe?t=...` */
export function InviteMailUnsubscribe() {
  const [params] = useSearchParams()
  const token = params.get('t') ?? ''
  const stop = useMutation({ mutationFn: () => inviteApi.unsubscribe(token) })
  return (
    <Shell>
      {stop.isSuccess ? (
        <>
          <h1 className="font-display text-2xl font-semibold">You’re unsubscribed</h1>
          <p className="mt-2 text-[15px] text-muted">No more e-mails about this event, and your address has been deleted. Your reply itself is still with the hosts.</p>
        </>
      ) : (
        <>
          <h1 className="font-display text-2xl font-semibold">Stop these e-mails?</h1>
          <p className="mt-2 text-[15px] text-muted">We’ll delete your e-mail address from this event and send nothing more. Your reply stays with the hosts.</p>
          {stop.error && <Alert className="mt-4">That didn’t work. Please try again.</Alert>}
          <Button className="mt-5 w-full" size="lg" loading={stop.isPending} disabled={!token} onClick={() => stop.mutate()}>
            Unsubscribe
          </Button>
        </>
      )}
    </Shell>
  )
}
