import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { crmApi } from '../../api/crm'
import type { Report, ReportSection } from '../../api/crm'
import { Alert, Card, Icon, PageHeader, PageSpinner, buttonClass } from '../../components/ui'
import { addDaysIso, todayIso, useCrm } from '../../features/crm/bits'
import { formatMoney } from '../../features/crm/money'
import { cn } from '../../lib/format'

type Group = 'sales' | 'finance' | 'operations'
const GROUPS: { id: Group; label: string; blurb: string }[] = [
  { id: 'sales', label: 'Sales', blurb: 'Enquiries, where they come from and how many become work.' },
  { id: 'finance', label: 'Money', blurb: 'Invoiced, received, owed, spent and what each job earned.' },
  { id: 'operations', label: 'Operations', blurb: 'Who worked how many jobs, and the state of the jobs.' },
]

function cell(section: ReportSection, key: string, v: string | number | null | undefined, currency: string) {
  if (v === null || v === undefined) return '—'
  const kind = section.columns.find((c) => c.key === key)?.kind
  if (kind === 'money') return formatMoney(Number(v), currency)
  if (kind === 'percent') return `${v}%`
  return String(v)
}

/** The main number of a section, for the bar beside each row (the numbers are always written out as well). */
function barKey(s: ReportSection): string | null {
  const preferred = ['received_minor', 'count', 'jobs', 'amount_minor', 'balance_minor', 'profit_minor']
  return preferred.find((k) => s.columns.some((c) => c.key === k)) ?? null
}

function Bars({ section, currency }: { section: ReportSection; currency: string }) {
  const key = barKey(section)
  const labelKey = section.columns[0].key
  if (!key || section.rows.length === 0) return null
  const values = section.rows.map((r) => Math.max(0, Number(r[key] ?? 0)))
  const max = Math.max(1, ...values)
  const title = section.columns.find((c) => c.key === key)?.label
  return (
    <ul role="list" aria-label={`${section.title}: ${title}`} className="mt-3 space-y-1.5">
      {section.rows.map((r, i) => (
        <li key={i} className="grid grid-cols-[minmax(6rem,10rem)_1fr_auto] items-center gap-3 text-sm">
          <span className="truncate">{String(r[labelKey] ?? '')}</span>
          <span className="h-3 rounded bg-ink/5" aria-hidden="true">
            <span className="block h-3 rounded bg-brand-600" style={{ width: `${(values[i] / max) * 100}%` }} />
          </span>
          <span className="tabular-nums">{cell(section, key, r[key], currency)}</span>
        </li>
      ))}
    </ul>
  )
}

function SectionCard({ section, currency, csv }: { section: ReportSection; currency: string; csv: string }) {
  const [table, setTable] = useState(false)
  return (
    <Card>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="font-display text-lg font-semibold">{section.title}</h2>
          {section.note && <p className="text-sm text-muted">{section.note}</p>}
        </div>
        <div className="flex gap-2">
          <button type="button" aria-pressed={table} className={cn(buttonClass('secondary', 'sm'))} onClick={() => setTable(!table)}>
            {table ? 'Show chart' : 'Show as table'}
          </button>
          <a className={buttonClass('secondary', 'sm')} href={csv} download>
            <Icon name="download" />
            CSV
          </a>
        </div>
      </div>
      {section.rows.length === 0 && <p className="mt-3 text-[15px] text-muted">Nothing in this period.</p>}
      {!table && <Bars section={section} currency={currency} />}
      {(table || !barKey(section)) && section.rows.length > 0 && (
        <div className="mt-3 overflow-x-auto">
          <table className="w-full min-w-[420px] text-left text-[15px]">
            <thead className="border-b border-line text-sm text-muted">
              <tr>
                {section.columns.map((c) => (
                  <th key={c.key} className={cn('py-2 pr-3 font-medium', c.kind !== 'text' && 'text-right')}>
                    {c.label}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {section.rows.map((r, i) => (
                <tr key={i}>
                  {section.columns.map((c) => (
                    <td key={c.key} className={cn('py-2 pr-3', c.kind !== 'text' && 'text-right tabular-nums')}>
                      {cell(section, c.key, r[c.key], currency)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  )
}

export default function Reports() {
  const { org, financeView } = useCrm()
  const groups = GROUPS.filter((g) => g.id !== 'finance' || financeView)
  const [group, setGroup] = useState<Group>('sales')
  const [from, setFrom] = useState('')
  const [to, setTo] = useState('')
  const active = groups.find((g) => g.id === group) ?? groups[0]
  const q = useQuery<Report>({ queryKey: ['crm', org, 'report', active.id, from, to], queryFn: () => crmApi.report(org, active.id, from || undefined, to || undefined), enabled: !!org })
  const quick = (days: number) => {
    setTo(todayIso())
    setFrom(addDaysIso(todayIso(), -days))
  }
  return (
    <div className="space-y-5">
      <PageHeader title="Reports" subtitle="Plain tables from your own records. Every chart has a table and a CSV beside it." />
      <div role="tablist" aria-label="Report" className="flex flex-wrap gap-2">
        {groups.map((g) => (
          <button key={g.id} type="button" role="tab" aria-selected={active.id === g.id} className={cn('rounded-full border px-4 py-2 text-sm font-medium', active.id === g.id ? 'border-brand-600 bg-brand-50 text-brand-700' : 'border-line-strong bg-surface hover:bg-paper')} onClick={() => setGroup(g.id)}>
            {g.label}
          </button>
        ))}
      </div>
      <p className="text-[15px] text-muted">{active.blurb}</p>
      <div className="flex flex-wrap items-end gap-3">
        <label className="text-sm">
          <span className="mb-1 block font-medium">From</span>
          <input type="date" className="h-10 rounded-lg border border-line-strong bg-surface px-3" value={from} max={to || undefined} onChange={(e) => setFrom(e.target.value)} />
        </label>
        <label className="text-sm">
          <span className="mb-1 block font-medium">To</span>
          <input type="date" className="h-10 rounded-lg border border-line-strong bg-surface px-3" value={to} min={from || undefined} onChange={(e) => setTo(e.target.value)} />
        </label>
        <button type="button" className={buttonClass('secondary', 'md')} onClick={() => quick(30)}>
          Last 30 days
        </button>
        <button type="button" className={buttonClass('secondary', 'md')} onClick={() => quick(90)}>
          Last 90 days
        </button>
        <button type="button" className={buttonClass('ghost', 'md')} onClick={() => { setFrom(''); setTo('') }}>
          Default period
        </button>
      </div>
      {q.isPending && <PageSpinner />}
      {q.error && <Alert>{q.error.message}</Alert>}
      {q.data && (
        <>
          <p className="text-sm text-muted">
            {q.data.frm} to {q.data.to} · amounts in {q.data.currency}
          </p>
          <div className="space-y-5">
            {q.data.sections.map((s) => (
              <SectionCard key={s.key} section={s} currency={q.data.currency} csv={crmApi.reportCsvUrl(org, active.id, s.key, from || undefined, to || undefined)} />
            ))}
          </div>
        </>
      )}
    </div>
  )
}
