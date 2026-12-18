import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { publicCrmApi } from '../../api/crm'
import type { PublicDoc, StudioCheckout } from '../../api/crm'
import { Alert, Button } from '../../components/ui'
import { openRazorpay } from '../../lib/razorpay'
import { formatMoney } from './money'

/** 22.4: a client pays the invoice through the studio's own payment account. */
export function PayNow({ token, d }: { token: string; d: PublicDoc }) {
  const qc = useQueryClient()
  const [order, setOrder] = useState<StudioCheckout | null>(null)
  const [outcome, setOutcome] = useState<'paid' | 'waiting' | 'failed' | null>(null)
  const refresh = () => void qc.invalidateQueries({ queryKey: ['public-doc', token] })

  const start = useMutation({
    mutationFn: async () => {
      setOutcome(null)
      const o = await publicCrmApi.pay(token)
      if (o.kind === 'simulated') return o
      const done = await openRazorpay({ key: o.key_id!, order_id: o.order_ref, name: d.studio_name, description: `Invoice ${d.number}` })
      if (done) {
        const r = await publicCrmApi.payConfirm(token, { order_ref: o.order_ref, ...done })
        setOutcome(r.state === 'paid' ? 'paid' : 'waiting')
        refresh()
      }
      return null
    },
    onSuccess: (o) => setOrder(o),
  })
  const simulate = useMutation({
    mutationFn: (result: 'paid' | 'failed') => publicCrmApi.paySimulate(token, order!.order_ref, result),
    onSuccess: (_r, result) => {
      setOrder(null)
      setOutcome(result)
      refresh()
    },
  })

  if (!d.online_pay && !outcome) return null
  return (
    <section className="no-print mt-6 space-y-3 rounded-lg border border-line p-4" aria-label="Pay online">
      <h2 className="font-display text-lg font-semibold">Pay online</h2>
      {outcome === 'paid' && <Alert tone="good">Thank you. Your payment was received.</Alert>}
      {outcome === 'waiting' && <Alert tone="neutral">Your payment is being confirmed. It shows here in a few minutes; please do not pay again.</Alert>}
      {outcome === 'failed' && <Alert tone="warn">The payment did not go through, so nothing was charged. You can try again.</Alert>}
      {d.online_pay && outcome !== 'waiting' && (
        <>
          <p className="text-sm text-muted">
            The money goes to {d.studio_name} through Razorpay. Your card or bank details are typed into Razorpay’s window, not into this page.
          </p>
          {start.error && <Alert>{start.error.message}</Alert>}
          {order ? (
            <>
              <Alert tone="warn">
                <strong>SIMULATED: no money moves.</strong> This is a practice payment service for testing.
              </Alert>
              {simulate.error && <Alert>{simulate.error.message}</Alert>}
              <div className="flex flex-wrap gap-2">
                <Button loading={simulate.isPending} onClick={() => simulate.mutate('paid')}>Simulate a successful payment</Button>
                <Button variant="secondary" disabled={simulate.isPending} onClick={() => simulate.mutate('failed')}>Simulate a failed payment</Button>
              </div>
            </>
          ) : (
            <Button loading={start.isPending} onClick={() => start.mutate()}>
              Pay {formatMoney(d.balance_minor, d.currency)} now
            </Button>
          )}
        </>
      )}
    </section>
  )
}
