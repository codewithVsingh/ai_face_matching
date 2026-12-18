import { useQuery } from '@tanstack/react-query'
import { Link, useParams } from 'react-router'
import { billingApi } from '../../api/billing'
import { Alert, Button, ErrorState, PageSpinner, PermissionDenied } from '../../components/ui'
import { invoiceStateText, paymentMethodSummary } from '../../features/billing/billingModel'
import { formatDate } from '../../lib/format'
import { rupees } from '../../lib/plan'
import { useActiveWorkspace } from '../../lib/workspace'

/** One invoice (or credit note), printable. The browser prints it ("Save as PDF"); a server-made PDF is not built. */
export default function InvoicePage() {
  const { invoiceId = '' } = useParams()
  const { active, can } = useActiveWorkspace()
  const org = active?.org_id
  const q = useQuery({ queryKey: ['billing', org, 'invoice', invoiceId], queryFn: () => billingApi.invoice(org!, invoiceId), enabled: !!org && can('billing.view') })
  if (!can('billing.view')) return <PermissionDenied>Invoices are visible to the workspace owner, or to someone they allow.</PermissionDenied>
  if (q.isPending) return <PageSpinner label="Loading the invoice" />
  if (q.error || !q.data) return <ErrorState title="This invoice could not be loaded" message={q.error?.message} onRetry={() => q.refetch()} />
  const i = q.data
  const credit = i.series === 'CN'
  const rate = i.gst_percent ?? 18
  return (
    <div className="mx-auto max-w-3xl">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2 print:hidden">
        <Link to="/app/subscription" className="text-sm text-brand-700 underline">← Subscription</Link>
        <Button variant="secondary" onClick={() => window.print()}>Print or save as PDF</Button>
      </div>
      {i.review_note && <Alert tone="warn" className="mb-4">{i.review_note}</Alert>}
      <article className="crm-print-area rounded-2xl border border-line bg-surface p-8" aria-label={credit ? 'Credit note' : 'Tax invoice'}>
        <header className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <h1 className="font-display text-2xl font-semibold">{credit ? 'Credit note' : 'Invoice'}</h1>
            <p className="mt-1 text-sm" data-testid="invoice-number">{i.number}</p>
            <p className="text-sm text-muted">{formatDate(i.paid_at ?? i.created_at)} · {invoiceStateText(i)}</p>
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
            <p className="mt-1 font-medium">{i.customer?.name ?? '—'}</p>
            {i.customer?.gstin && <p>GSTIN {i.customer.gstin}</p>}
            {i.customer?.address && <p className="whitespace-pre-line text-muted">{i.customer.address}</p>}
          </div>
          {(i.paid_method || i.payment_channel) && (
            <div className="sm:text-right">
              <h2 className="text-xs font-semibold uppercase tracking-wide text-muted">Payment method</h2>
              <p className="mt-1 font-medium">{paymentMethodSummary(i)}</p>
              {i.payment_ref && <p className="font-mono text-xs text-muted">Ref / UTR: {i.payment_ref}</p>}
              {i.payment_details?.upi_id && <p className="font-mono text-xs text-muted">UPI: {i.payment_details.upi_id}</p>}
              {i.payment_details?.bank_name && <p className="text-xs text-muted">Bank: {i.payment_details.bank_name}</p>}
              {i.payment_details?.received_on && <p className="text-xs text-muted">Received on {i.payment_details.received_on}</p>}
            </div>
          )}
        </section>
        <table className="mt-6 w-full text-sm">
          <thead>
            <tr className="border-b border-line text-left text-muted"><th className="py-2">Description</th><th className="text-right">Amount</th></tr>
          </thead>
          <tbody>
            {i.lines.map((l, n) => (
              <tr key={n} className="border-b border-line">
                <td className="py-2">{l.description}</td>
                <td className="text-right">{rupees(l.amount_paise)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <dl className="ml-auto mt-4 w-64 space-y-1 text-sm">
          <div className="flex justify-between"><dt>Subtotal</dt><dd>{rupees(i.subtotal_paise)}</dd></div>
          {i.cgst_paise !== 0 && <div className="flex justify-between"><dt>CGST ({rate / 2}%)</dt><dd>{rupees(i.cgst_paise)}</dd></div>}
          {i.sgst_paise !== 0 && <div className="flex justify-between"><dt>SGST ({rate / 2}%)</dt><dd>{rupees(i.sgst_paise)}</dd></div>}
          {i.igst_paise !== 0 && <div className="flex justify-between"><dt>IGST ({rate}%)</dt><dd>{rupees(i.igst_paise)}</dd></div>}
          <div className="flex justify-between border-t border-line pt-1 text-base font-semibold"><dt>Total</dt><dd>{rupees(i.total_paise)}</dd></div>
        </dl>
        {i.reason && <p className="mt-4 text-sm text-muted">Reason: {i.reason}</p>}
        {i.simulated && <p className="mt-4 text-sm font-medium text-amber-800">SIMULATED payment: no money moved. For testing only.</p>}
      </article>
    </div>
  )
}
