import type { ReactNode } from 'react'
import type { DocKind, DocLine, InvoiceStatus } from '../../api/crm'
import { formatDate } from '../../lib/format'
import { qtyText, formatMoney } from './money'

export type DocViewModel = {
  kind: DocKind
  number: string
  title: string
  studio_name: string
  logoUrl: string | null
  brand_color: string | null
  client_name: string
  client_address: string | null
  client_tax_id: string | null
  currency: string
  lines: DocLine[]
  subtotal_minor: number
  tax_minor: number
  total_minor: number
  body: string
  issued_on: string | null
  due_on: string | null
  status: InvoiceStatus | null
  paid_minor: number | null
  balance_minor: number | null
  payment_instructions: string | null
  voided?: boolean
}

const KIND = { quote: 'Quotation', contract: 'Contract', invoice: 'Invoice' } as const
const STATUS: Record<InvoiceStatus, string> = { draft: 'Draft', unpaid: 'Unpaid', part_paid: 'Part paid', paid: 'Paid', overdue: 'Overdue', void: 'Void' }

/** The printable document a client sees (also the staff preview). Plain black on white when printed; amounts are written out, never colour-coded. */
export function DocumentView({ doc, children }: { doc: DocViewModel; children?: ReactNode }) {
  const m = (v: number) => formatMoney(v, doc.currency)
  const hasTax = doc.tax_minor !== 0 || doc.lines.some((l) => l.tax_bp > 0)
  const priced = doc.kind !== 'contract' || doc.lines.length > 0
  return (
    <article className="crm-document rounded-2xl border border-line bg-surface p-6 sm:p-10" aria-label={`${KIND[doc.kind]} ${doc.number}`}>
      {doc.voided && <p className="mb-4 rounded-lg border border-rose-700/30 bg-rose-50 px-3 py-2 text-sm font-medium text-rose-700">This document has been withdrawn and is no longer valid.</p>}
      <header className="flex flex-wrap items-start justify-between gap-4 border-b border-line pb-5" style={doc.brand_color ? { borderColor: doc.brand_color } : undefined}>
        <div className="flex items-center gap-3">
          {doc.logoUrl && <img src={doc.logoUrl} alt="" className="h-12 w-auto max-w-[8rem] object-contain" />}
          <p className="font-display text-xl font-semibold">{doc.studio_name}</p>
        </div>
        <div className="text-right">
          <p className="font-display text-2xl font-semibold uppercase tracking-wide">{KIND[doc.kind]}</p>
          <p className="text-[15px]">No. {doc.number}</p>
          {doc.issued_on && <p className="text-sm text-muted">Issued {formatDate(doc.issued_on)}</p>}
          {doc.due_on && (
            <p className="text-sm text-muted">
              {doc.kind === 'invoice' ? 'Due' : 'Valid until'} {formatDate(doc.due_on)}
            </p>
          )}
        </div>
      </header>

      <section className="mt-5 grid gap-4 sm:grid-cols-2">
        <div>
          <p className="text-sm text-muted">{doc.kind === 'contract' ? 'Between' : 'Prepared for'}</p>
          <p className="text-[15px] font-medium">{doc.client_name}</p>
          {doc.client_address && <p className="whitespace-pre-wrap text-sm">{doc.client_address}</p>}
          {doc.client_tax_id && <p className="text-sm">Tax no. {doc.client_tax_id}</p>}
        </div>
        {doc.kind === 'invoice' && doc.status && (
          <div className="sm:text-right">
            <p className="text-sm text-muted">Status</p>
            <p className="text-[15px] font-medium">{STATUS[doc.status]}</p>
          </div>
        )}
      </section>

      <h1 className="mt-6 font-display text-2xl font-semibold">{doc.title}</h1>

      {priced && doc.lines.length > 0 && (
        <div className="mt-4 overflow-x-auto">
          <table className="w-full text-left text-[15px] sm:min-w-[480px]">
            <thead className="border-b border-line text-sm text-muted">
              <tr>
                <th className="py-2 pr-3 font-medium">Description</th>
                <th className="hidden sm:table-cell print:table-cell py-2 pr-3 text-right font-medium">Qty</th>
                <th className="hidden sm:table-cell print:table-cell py-2 pr-3 text-right font-medium">Price</th>
                {hasTax && <th className="hidden sm:table-cell print:table-cell py-2 pr-3 text-right font-medium">Tax</th>}
                <th className="py-2 text-right font-medium">Amount</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {doc.lines.map((l, i) => (
                <tr key={i}>
                  <td className="py-2.5 pr-3">
                    {l.description}
                    {/* a phone has no room for the other columns */}
                    <span className="block text-sm text-muted sm:hidden print:hidden">
                      {qtyText(l.qty_x100)} × {m(l.unit_minor)}
                      {hasTax ? `, tax ${l.tax_bp / 100}%` : ''}
                    </span>
                    {l.discount_bp > 0 && <span className="block text-sm text-muted">{l.discount_bp / 100}% discount</span>}
                  </td>
                  <td className="hidden sm:table-cell print:table-cell py-2.5 pr-3 text-right tabular-nums">{qtyText(l.qty_x100)}</td>
                  <td className="hidden sm:table-cell print:table-cell py-2.5 pr-3 text-right tabular-nums">{m(l.unit_minor)}</td>
                  {hasTax && <td className="hidden sm:table-cell print:table-cell py-2.5 pr-3 text-right tabular-nums">{l.tax_bp / 100}%</td>}
                  <td className="py-2.5 text-right tabular-nums">{m(l.net_minor)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <dl className="ml-auto mt-3 w-full max-w-xs space-y-1 text-[15px]">
            <div className="flex justify-between gap-6">
              <dt>Subtotal</dt>
              <dd className="tabular-nums">{m(doc.subtotal_minor)}</dd>
            </div>
            {hasTax && (
              <div className="flex justify-between gap-6">
                <dt>Tax</dt>
                <dd className="tabular-nums">{m(doc.tax_minor)}</dd>
              </div>
            )}
            <div className="flex justify-between gap-6 border-t border-line pt-1.5 text-lg font-semibold">
              <dt>Total</dt>
              <dd className="tabular-nums">{m(doc.total_minor)}</dd>
            </div>
            {doc.kind === 'invoice' && doc.paid_minor !== null && doc.balance_minor !== null && (
              <>
                <div className="flex justify-between gap-6">
                  <dt>Paid</dt>
                  <dd className="tabular-nums">{m(doc.paid_minor)}</dd>
                </div>
                <div className="flex justify-between gap-6 font-semibold">
                  <dt>Balance due</dt>
                  <dd className="tabular-nums">{m(doc.balance_minor)}</dd>
                </div>
              </>
            )}
          </dl>
        </div>
      )}

      {doc.body && <div className="mt-6 whitespace-pre-wrap text-[15px] leading-relaxed">{doc.body}</div>}
      {doc.kind === 'invoice' && doc.payment_instructions && (
        <section className="mt-6 rounded-lg bg-paper p-4">
          <h2 className="text-sm font-semibold">How to pay</h2>
          <p className="mt-1 whitespace-pre-wrap text-[15px]">{doc.payment_instructions}</p>
        </section>
      )}
      {children}
    </article>
  )
}
