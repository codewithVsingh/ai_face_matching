import type { LineInput } from '../../api/crm'

/** Money is whole minor units. JPY has none; everything else the CRM offers has two decimals (same table as the server). */
const ZERO_DECIMAL = new Set(['JPY'])
export const decimalsOf = (currency: string) => (ZERO_DECIMAL.has(currency) ? 0 : 2)

export function formatMoney(minor: number | null | undefined, currency: string): string {
  if (minor === null || minor === undefined) return '—'
  const d = decimalsOf(currency)
  try {
    return new Intl.NumberFormat(undefined, { style: 'currency', currency, minimumFractionDigits: d, maximumFractionDigits: d }).format(minor / 10 ** d)
  } catch {
    return `${currency} ${(minor / 10 ** d).toFixed(d)}`
  }
}

/** "1,234.50" or "1234.5" -> 123450 (null when it is not a plain amount). */
export function parseMajor(text: string, currency: string): number | null {
  const t = text.trim().replace(/[\s,]/g, '')
  if (!/^-?\d+(\.\d+)?$/.test(t)) return null
  const d = decimalsOf(currency)
  const [whole, frac = ''] = t.replace('-', '').split('.')
  if (frac.length > d) return null
  const minor = Number(whole) * 10 ** d + Number((frac + '0'.repeat(d)).slice(0, d) || 0)
  if (!Number.isSafeInteger(minor)) return null
  return t.startsWith('-') ? -minor : minor
}

export const toMajorText = (minor: number, currency: string) => {
  const d = decimalsOf(currency)
  return (minor / 10 ** d).toFixed(d)
}

/** Basis points <-> percent text ("18" or "7.5"). */
export const bpToPercent = (bp: number) => String(bp / 100)
export const percentToBp = (text: string): number | null => {
  const t = text.trim().replace(/%$/, '')
  if (!/^\d+(\.\d{1,2})?$/.test(t)) return null
  const bp = Math.round(Number(t) * 100)
  return bp >= 0 && bp <= 10000 ? bp : null
}

/** Rounds half away from zero, exactly like the server (BigInt: no floating point on money). */
function divRound(n: bigint, d: bigint): bigint {
  const abs = n < 0n ? -n : n
  const q = (abs * 2n + d) / (2n * d)
  return n < 0n ? -q : q
}

export type PreviewLine = { net: number; tax: number }
/** The same arithmetic as the server: per line, quantity x price less the line discount (rounded once), then tax on that. The server's numbers are the ones saved; this is only a preview. */
export function previewTotals(lines: LineInput[], defaultTaxBp: number) {
  const out: PreviewLine[] = lines.map((l) => {
    const net = divRound(BigInt(l.qty_x100) * BigInt(l.unit_minor) * BigInt(10000 - l.discount_bp), 1_000_000n)
    const tax = divRound(net * BigInt(l.tax_bp ?? defaultTaxBp), 10000n)
    return { net: Number(net), tax: Number(tax) }
  })
  const subtotal = out.reduce((a, l) => a + l.net, 0)
  const tax = out.reduce((a, l) => a + l.tax, 0)
  return { lines: out, subtotal, tax, total: subtotal + tax }
}

export const qtyText = (qty_x100: number) => (qty_x100 % 100 === 0 ? String(qty_x100 / 100) : (qty_x100 / 100).toFixed(2))
export const parseQty = (t: string): number | null => {
  const s = t.trim()
  if (!/^\d+(\.\d{1,2})?$/.test(s)) return null
  const v = Math.round(Number(s) * 100)
  return v >= 1 ? v : null
}
