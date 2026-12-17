import { useId } from 'react'
import type { LineInput } from '../../api/crm'
import { Button, Icon } from '../../components/ui'
import { bpToPercent, formatMoney, parseMajor, parseQty, percentToBp, previewTotals, qtyText, toMajorText } from './money'

/** One editable row, kept as text so half-typed numbers are never "corrected" under the cursor. */
export type Row = { description: string; qty: string; unit: string; discount: string; tax: string }

export const emptyRow = (): Row => ({ description: '', qty: '1', unit: '', discount: '0', tax: '' })
export const rowFromLine = (l: { description: string; qty_x100: number; unit_minor: number; discount_bp: number; tax_bp: number }, currency: string): Row => ({
  description: l.description,
  qty: qtyText(l.qty_x100),
  unit: toMajorText(l.unit_minor, currency),
  discount: bpToPercent(l.discount_bp),
  tax: bpToPercent(l.tax_bp),
})

/** Rows -> what the server wants, or null when a row is still incomplete or not a number. */
export function rowsToLines(rows: Row[], currency: string): LineInput[] | null {
  const out: LineInput[] = []
  for (const r of rows) {
    const qty = parseQty(r.qty)
    const unit = parseMajor(r.unit, currency)
    const discount = percentToBp(r.discount || '0')
    const tax = r.tax.trim() === '' ? null : percentToBp(r.tax)
    if (!r.description.trim() || qty === null || unit === null || discount === null || (r.tax.trim() !== '' && tax === null)) return null
    out.push({ description: r.description.trim(), qty_x100: qty, unit_minor: unit, discount_bp: discount, tax_bp: tax })
  }
  return out
}

export function LinesEditor({ rows, onChange, currency, defaultTaxBp, disabled }: { rows: Row[]; onChange: (r: Row[]) => void; currency: string; defaultTaxBp: number; disabled?: boolean }) {
  const id = useId()
  const set = (i: number, p: Partial<Row>) => onChange(rows.map((r, k) => (k === i ? { ...r, ...p } : r)))
  const lines = rowsToLines(rows, currency)
  const t = lines ? previewTotals(lines, defaultTaxBp) : null
  const input = 'h-10 w-full rounded-lg border border-line-strong bg-surface px-2.5 text-[15px] disabled:bg-paper'
  return (
    <div>
      <div className="hidden gap-2 px-1 pb-1 text-sm font-medium text-muted md:grid md:grid-cols-[3fr_0.8fr_1.3fr_0.9fr_0.9fr_auto]" aria-hidden="true">
        <span>Description</span>
        <span>Qty</span>
        <span>Price ({currency})</span>
        <span>Discount %</span>
        <span>Tax %</span>
        <span className="w-9" />
      </div>
      <ul role="list" className="space-y-3 md:space-y-2">
        {rows.map((r, i) => (
          <li key={i} className="grid gap-2 rounded-xl border border-line p-3 md:grid-cols-[3fr_0.8fr_1.3fr_0.9fr_0.9fr_auto] md:items-center md:border-0 md:p-0">
            <label className="block">
              <span className="mb-1 block text-xs font-medium text-muted md:sr-only">Description, line {i + 1}</span>
              <input className={input} value={r.description} maxLength={200} disabled={disabled} onChange={(e) => set(i, { description: e.target.value })} aria-label={`Description, line ${i + 1}`} />
            </label>
            <label className="block">
              <span className="mb-1 block text-xs font-medium text-muted md:sr-only">Quantity</span>
              <input className={input} inputMode="decimal" value={r.qty} disabled={disabled} onChange={(e) => set(i, { qty: e.target.value })} aria-label={`Quantity, line ${i + 1}`} aria-invalid={parseQty(r.qty) === null || undefined} />
            </label>
            <label className="block">
              <span className="mb-1 block text-xs font-medium text-muted md:sr-only">Price</span>
              <input className={input} inputMode="decimal" value={r.unit} disabled={disabled} onChange={(e) => set(i, { unit: e.target.value })} aria-label={`Price, line ${i + 1}`} aria-invalid={(r.unit !== '' && parseMajor(r.unit, currency) === null) || undefined} placeholder="0.00" />
            </label>
            <label className="block">
              <span className="mb-1 block text-xs font-medium text-muted md:sr-only">Discount %</span>
              <input className={input} inputMode="decimal" value={r.discount} disabled={disabled} onChange={(e) => set(i, { discount: e.target.value })} aria-label={`Discount percent, line ${i + 1}`} />
            </label>
            <label className="block">
              <span className="mb-1 block text-xs font-medium text-muted md:sr-only">Tax %</span>
              <input className={input} inputMode="decimal" value={r.tax} disabled={disabled} onChange={(e) => set(i, { tax: e.target.value })} aria-label={`Tax percent, line ${i + 1}`} placeholder={bpToPercent(defaultTaxBp)} />
            </label>
            {!disabled && (
              <button type="button" aria-label={`Remove line ${i + 1}`} className="grid size-9 place-items-center rounded-lg text-muted hover:bg-ink/5 hover:text-ink" onClick={() => onChange(rows.filter((_, k) => k !== i))}>
                <Icon name="trash" />
              </button>
            )}
          </li>
        ))}
      </ul>
      {!disabled && (
        <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
          <Button variant="secondary" size="sm" icon={<Icon name="plus" />} onClick={() => onChange([...rows, emptyRow()])}>
            Add a line
          </Button>
          <p className="text-sm text-muted" id={`${id}-hint`}>
            A flat discount is a line with a negative price. Tax left empty uses the workspace rate ({bpToPercent(defaultTaxBp)}%).
          </p>
        </div>
      )}
      <dl className="ml-auto mt-4 w-full max-w-xs space-y-1 text-[15px]" aria-live="polite">
        {t ? (
          <>
            <div className="flex justify-between gap-6">
              <dt>Subtotal</dt>
              <dd className="tabular-nums">{formatMoney(t.subtotal, currency)}</dd>
            </div>
            <div className="flex justify-between gap-6">
              <dt>Tax</dt>
              <dd className="tabular-nums">{formatMoney(t.tax, currency)}</dd>
            </div>
            <div className="flex justify-between gap-6 border-t border-line pt-1.5 text-lg font-semibold">
              <dt>Total</dt>
              <dd className="tabular-nums">{formatMoney(t.total, currency)}</dd>
            </div>
          </>
        ) : (
          <p className="text-sm text-muted">Fill in every line (a description, a quantity and a price) to see the total.</p>
        )}
      </dl>
    </div>
  )
}
