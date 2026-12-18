import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useParams } from 'react-router'
import { adminApi } from '../../api/billing'
import { Alert, Badge, Button, Card, ErrorState, PageSpinner, StatusDot, TextField, useToast } from '../../components/ui'
import { invoiceStateText, paymentMethodSummary } from '../../features/billing/billingModel'
import { formatDate } from '../../lib/format'
import { rupees } from '../../lib/plan'
import { ReasonDialog } from './AdminShared'
import { CollectPaymentDialog } from './CollectPaymentDialog'

export default function AdminInvoiceDetail() {
  const { invoiceId = '' } = useParams()
  const qc = useQueryClient()
  const toast = useToast()
  const q = useQuery({ queryKey: ['admin', 'invoice', invoiceId], queryFn: () => adminApi.invoice(invoiceId) })
  const [settleOpen, setSettleOpen] = useState(false)
  const [dialogKind, setDialogKind] = useState<'void' | 'credit' | 'refund' | null>(null)
  const [amount, setAmount] = useState('')

  const voidMut = useMutation({
    mutationFn: (reason: string) => adminApi.voidInvoice(invoiceId, reason),
    onSuccess: () => {
      toast.show('Open order cancelled.', 'success')
      setDialogKind(null)
      void qc.invalidateQueries({ queryKey: ['admin'] })
    },
  })

  const paise = amount.trim() ? Math.round(Number(amount) * 100) : undefined
  const badAmount = paise !== undefined && !(paise > 0)

  const refundMut = useMutation({
    mutationFn: (reason: string) => adminApi.refundInvoice(invoiceId, reason, paise),
    onSuccess: (r) => {
      const done = r.state === 'processed' ? 'Money returned and a credit note issued.' : r.state === 'failed' ? 'The payment service refused the refund.' : 'Refund asked for. The credit note is made when it is confirmed.'
      toast.show(done, r.state === 'failed' ? 'error' : 'success')
      setDialogKind(null)
      void qc.invalidateQueries({ queryKey: ['admin'] })
    },
  })

  const creditMut = useMutation({
    mutationFn: (reason: string) => adminApi.creditNote(invoiceId, reason, paise),
    onSuccess: (cn) => {
      toast.show(`Credit note ${cn.number ?? ''} issued.`, 'success')
      setDialogKind(null)
      void qc.invalidateQueries({ queryKey: ['admin'] })
    },
  })

  if (q.isPending) return <PageSpinner label="Loading invoice" />
  if (q.error || !q.data) return <ErrorState title="Invoice not found" message={q.error?.message} onRetry={() => q.refetch()} />

  const i = q.data
  const credit = i.series === 'CN'
  const rate = i.gst_percent ?? 18
  const pd = i.payment_details ?? {}

  return (
    <div className="mx-auto max-w-4xl">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2 print:hidden">
        <div className="flex items-center gap-2 text-xs text-muted">
          <Link to="/admin/invoices" className="hover:text-ink hover:underline">Invoices</Link>
          <span aria-hidden="true">/</span>
          {i.org_name && (
            <>
              <Link to={`/admin/workspaces/${i.org_id}`} className="hover:text-ink hover:underline">
                {i.org_name}
              </Link>
              <span aria-hidden="true">/</span>
            </>
          )}
          <span className="font-medium text-ink">{i.number ?? 'Open order'}</span>
        </div>
        <div className="flex flex-wrap gap-2">
          {i.state === 'open' && (
            <>
              <Button size="sm" onClick={() => setSettleOpen(true)}>Collect / Mark paid</Button>
              <Button size="sm" variant="danger" onClick={() => setDialogKind('void')}>Void order</Button>
            </>
          )}
          {i.state === 'paid' && i.series === 'INV' && (
            <>
              {(i.refundable_paise ?? 0) > 0 && (
                <Button size="sm" variant="secondary" onClick={() => { setAmount(''); setDialogKind('refund') }}>Refund money</Button>
              )}
              <Button size="sm" variant="secondary" onClick={() => { setAmount(''); setDialogKind('credit') }}>Issue credit note</Button>
            </>
          )}
          <Button size="sm" variant="secondary" onClick={() => window.print()}>Print or save as PDF</Button>
        </div>
      </div>

      {i.review_note && <Alert tone="warn" className="mb-4 print:hidden">{i.review_note}</Alert>}

      {(i.refunds?.length ?? 0) + (i.credited_paise ?? 0) > 0 && (
        <p className="mb-3 text-sm text-muted print:hidden" data-testid="returned">
          {(i.credited_paise ?? 0) > 0 && `Credit notes so far: ${rupees(i.credited_paise!)}. `}
          {i.refunds?.map((r) => `Refund of ${rupees(r.amount_paise)}: ${r.state}.`).join(' ')}
        </p>
      )}

      <article className="crm-print-area rounded-2xl border border-line bg-surface p-8" aria-label={credit ? 'Credit note' : 'Invoice'}>
        <header className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <div className="flex items-center gap-2">
              <h1 className="font-display text-2xl font-semibold">{credit ? 'Credit note' : i.number ? 'Invoice' : 'Order'}</h1>
              <StatusDot tone={i.state === 'paid' ? 'good' : i.state === 'open' ? 'warn' : 'neutral'}>
                {invoiceStateText(i)}
              </StatusDot>
            </div>
            <p className="mt-1 text-sm font-medium" data-testid="admin-invoice-number">{i.number ?? 'Not yet numbered (open order)'}</p>
            <p className="text-sm text-muted">
              {i.paid_at ? `Paid ${formatDate(i.paid_at)}` : `Created ${formatDate(i.created_at)}`} · {i.kind.replace('_', ' ')}
            </p>
          </div>
          <div className="text-right text-sm">
            <p className="font-medium">{i.supplier?.name ?? 'EventLens'}</p>
            {i.supplier?.gstin && <p>GSTIN {i.supplier.gstin}</p>}
            {i.supplier?.address && <p className="whitespace-pre-line text-muted">{i.supplier.address}</p>}
          </div>
        </header>

        <section className="mt-6 grid gap-4 text-sm sm:grid-cols-2">
          <div>
            <h2 className="text-xs font-semibold uppercase tracking-wide text-muted">Billed to</h2>
            <p className="mt-1 font-medium">{i.customer?.name ?? i.org_name ?? '—'}</p>
            {i.customer?.gstin && <p>GSTIN {i.customer.gstin}</p>}
            {i.customer?.address && <p className="whitespace-pre-line text-muted">{i.customer.address}</p>}
            {i.customer?.email && <p className="text-muted">{i.customer.email}</p>}
          </div>
          {(i.paid_method || i.payment_channel) && (
            <div className="sm:text-right">
              <h2 className="text-xs font-semibold uppercase tracking-wide text-muted">Payment method</h2>
              <p className="mt-1 font-medium">{paymentMethodSummary(i)}</p>
              {i.payment_ref && <p className="font-mono text-xs text-muted">Ref / UTR: {i.payment_ref}</p>}
              {pd.received_on && <p className="text-xs text-muted">Received on {pd.received_on}</p>}
            </div>
          )}
        </section>

        <table className="mt-6 w-full text-sm">
          <thead>
            <tr className="border-b border-line text-left text-muted">
              <th className="py-2">Description</th>
              <th className="text-right">Qty</th>
              <th className="text-right">Unit</th>
              <th className="text-right">Amount</th>
            </tr>
          </thead>
          <tbody>
            {i.lines.map((l, n) => (
              <tr key={n} className="border-b border-line">
                <td className="py-2">{l.description}</td>
                <td className="text-right tabular-nums">{l.quantity}</td>
                <td className="text-right tabular-nums">{rupees(l.unit_paise)}</td>
                <td className="text-right tabular-nums font-medium">{rupees(l.amount_paise)}</td>
              </tr>
            ))}
          </tbody>
        </table>

        <dl className="ml-auto mt-4 w-72 space-y-1 text-sm">
          <div className="flex justify-between"><dt>Subtotal</dt><dd className="tabular-nums">{rupees(i.subtotal_paise)}</dd></div>
          {i.cgst_paise !== 0 && <div className="flex justify-between"><dt>CGST ({rate / 2}%)</dt><dd className="tabular-nums">{rupees(i.cgst_paise)}</dd></div>}
          {i.sgst_paise !== 0 && <div className="flex justify-between"><dt>SGST ({rate / 2}%)</dt><dd className="tabular-nums">{rupees(i.sgst_paise)}</dd></div>}
          {i.igst_paise !== 0 && <div className="flex justify-between"><dt>IGST ({rate}%)</dt><dd className="tabular-nums">{rupees(i.igst_paise)}</dd></div>}
          <div className="flex justify-between border-t border-line pt-1 text-base font-semibold"><dt>Total</dt><dd className="tabular-nums">{rupees(i.total_paise)}</dd></div>
        </dl>

        {i.reason && <p className="mt-4 text-sm text-muted">Reason: {i.reason}</p>}
        {i.simulated && <p className="mt-4 text-sm font-medium text-amber-800">SIMULATED payment: no money moved. For testing only.</p>}
      </article>

      {(i.paid_method === 'offline' || Object.keys(pd).length > 0 || i.collected_by_email) && (
        <Card className="mt-5 print:hidden">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="font-medium">Offline payment & collection record (Admin)</h2>
              <p className="text-xs text-muted">Stored bank, UPI, cheque, or cash details recorded by platform administrators.</p>
            </div>
            <Badge tone="accent">{paymentMethodSummary(i)}</Badge>
          </div>
          <dl className="grid gap-3 text-sm sm:grid-cols-3">
            <div>
              <dt className="text-xs text-muted">Reference / UTR</dt>
              <dd className="font-mono font-medium">{i.payment_ref ?? pd.reference ?? '—'}</dd>
            </div>
            <div>
              <dt className="text-xs text-muted">Received on</dt>
              <dd>{pd.received_on ?? (i.paid_at ? formatDate(i.paid_at) : '—')}</dd>
            </div>
            <div>
              <dt className="text-xs text-muted">Collected by</dt>
              <dd>{i.collected_by_email ? `${i.collected_by_name ?? ''} (${i.collected_by_email})`.trim() : '—'}</dd>
            </div>
            {pd.payer_name && (
              <div>
                <dt className="text-xs text-muted">Payer name</dt>
                <dd>{pd.payer_name}</dd>
              </div>
            )}
            {pd.payer_contact && (
              <div>
                <dt className="text-xs text-muted">Payer contact</dt>
                <dd>{pd.payer_contact}</dd>
              </div>
            )}
            {pd.upi_id && (
              <div>
                <dt className="text-xs text-muted">UPI ID (VPA)</dt>
                <dd className="font-mono">{pd.upi_id}{pd.upi_app ? ` · ${pd.upi_app}` : ''}</dd>
              </div>
            )}
            {pd.bank_name && (
              <div>
                <dt className="text-xs text-muted">Bank & mode</dt>
                <dd>{pd.bank_name}{pd.transfer_mode ? ` (${pd.transfer_mode})` : ''}{pd.account_last4 ? ` · ••••${pd.account_last4}` : ''}</dd>
              </div>
            )}
            {pd.cheque_number && (
              <div>
                <dt className="text-xs text-muted">Cheque</dt>
                <dd>#{pd.cheque_number}{pd.cheque_date ? ` (${pd.cheque_date})` : ''}{pd.branch ? ` · ${pd.branch}` : ''}</dd>
              </div>
            )}
            {pd.card_last4 && (
              <div>
                <dt className="text-xs text-muted">Card / POS</dt>
                <dd>{pd.card_network ?? 'Card'} ••••{pd.card_last4}</dd>
              </div>
            )}
            {pd.custom_method && (
              <div>
                <dt className="text-xs text-muted">Custom method</dt>
                <dd>{pd.custom_method}</dd>
              </div>
            )}
          </dl>
          {pd.notes && (
            <div className="mt-3 rounded-lg border border-line bg-[#fcfdff] p-3 text-xs text-muted">
              <strong className="text-ink">Internal admin notes:</strong> {pd.notes}
            </div>
          )}
        </Card>
      )}

      <CollectPaymentDialog
        open={settleOpen}
        onClose={() => setSettleOpen(false)}
        settleInvoice={{
          id: i.id,
          org_id: i.org_id,
          org_name: i.org_name ?? undefined,
          total_paise: i.total_paise,
          description: i.lines[0]?.description ?? i.kind,
          number: i.number,
        }}
      />

      <ReasonDialog
        open={dialogKind !== null}
        title={dialogKind === 'void' ? 'Void unpaid order' : dialogKind === 'refund' ? 'Refund money' : 'Issue credit note'}
        confirm={dialogKind === 'void' ? 'Void order' : dialogKind === 'refund' ? 'Refund' : 'Issue credit note'}
        busy={voidMut.isPending || creditMut.isPending || refundMut.isPending}
        error={badAmount ? 'Enter the amount in rupees, or leave it empty.' : (voidMut.error?.message ?? creditMut.error?.message ?? refundMut.error?.message)}
        onClose={() => setDialogKind(null)}
        onSubmit={(r) => {
          if (dialogKind === 'void') voidMut.mutate(r)
          else if (badAmount) return
          else if (dialogKind === 'credit') creditMut.mutate(r)
          else if (dialogKind === 'refund') refundMut.mutate(r)
        }}
      >
        {(dialogKind === 'credit' || dialogKind === 'refund') && (
          <>
            <p className="mb-3 text-sm text-muted">
              {dialogKind === 'refund'
                ? `The money goes back the way it was paid, and a credit note follows. Up to ${rupees(i.refundable_paise ?? 0)} can be returned. A refund does not change the plan.`
                : 'For money returned outside this platform. It does not send any money.'}
            </p>
            <TextField label="Amount in rupees, GST included" hint="Leave empty for all that is left." inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} />
          </>
        )}
      </ReasonDialog>
    </div>
  )
}
