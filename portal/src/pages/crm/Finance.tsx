import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useRef, useState } from 'react'
import { Link } from 'react-router'
import { crmApi } from '../../api/crm'
import type { Expense } from '../../api/crm'
import { Alert, Button, Card, CheckField, Dialog, EmptyState, Icon, PageHeader, PageSpinner, Pager, TextField, useClientPagination } from '../../components/ui'
import { todayIso, useCrm, useCurrency } from '../../features/crm/bits'
import { formatMoney, parseMajor } from '../../features/crm/money'
import { formatDate } from '../../lib/format'

const linkCls = 'inline-flex h-9 items-center rounded-lg border border-line-strong px-3 text-sm font-medium hover:bg-paper'

/** 22.7: the three CSV files an accountant can open (or import into Tally, Zoho Books or QuickBooks) */
function AccountingExport({ org }: { org: string }) {
  const [from, setFrom] = useState('')
  const [to, setTo] = useState('')
  return (
    <Card>
      <h2 className="font-display text-lg font-semibold">Export for your accountant</h2>
      <p className="mt-1 text-sm text-muted">Plain CSV files: money as decimals, one row per invoice, payment or expense. Leave the dates empty for everything.</p>
      <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-2">
        <TextField label="From" type="date" value={from} onChange={(e) => setFrom(e.target.value)} />
        <TextField label="To" type="date" value={to} onChange={(e) => setTo(e.target.value)} />
      </div>
      <div className="mt-3 flex flex-wrap gap-2">
        {(['invoices', 'payments', 'expenses'] as const).map((w) => (
          <a key={w} className={linkCls} href={crmApi.accountingUrl(org, w, from || undefined, to || undefined)} download>
            Download {w}
          </a>
        ))}
      </div>
    </Card>
  )
}

/** the receipt of one expense: view it, replace it, take it off, or attach the first one */
function Receipt({ org, e, canEdit, onChange }: { org: string; e: Expense; canEdit: boolean; onChange: () => void }) {
  const input = useRef<HTMLInputElement>(null)
  const attach = useMutation({ mutationFn: (f: File) => crmApi.setReceipt(org, e.id, f), onSuccess: onChange })
  const remove = useMutation({ mutationFn: () => crmApi.removeReceipt(org, e.id), onSuccess: onChange })
  const err = attach.error ?? remove.error
  return (
    <div className="flex flex-wrap items-center gap-2">
      {e.receipt_name && (
        <a className="text-sm text-brand-700 hover:underline" href={crmApi.receiptUrl(org, e.id)} download>
          {e.receipt_name}
        </a>
      )}
      {canEdit && (
        <>
          <input
            ref={input}
            type="file"
            className="sr-only"
            tabIndex={-1}
            aria-label={`Receipt file for ${e.description}`}
            accept="image/jpeg,image/png,image/webp,application/pdf"
            onChange={(ev) => {
              const f = ev.target.files?.[0]
              if (f) attach.mutate(f)
              ev.target.value = ''
            }}
          />
          <Button size="sm" variant="ghost" loading={attach.isPending} onClick={() => input.current?.click()}>
            {e.receipt_name ? 'Replace' : 'Attach receipt'}
          </Button>
          {e.receipt_name && (
            <Button size="sm" variant="ghost" loading={remove.isPending} onClick={() => remove.mutate()}>
              Remove
            </Button>
          )}
        </>
      )}
      {!canEdit && !e.receipt_name && <span className="text-sm text-muted">—</span>}
      {err && <span role="alert" className="w-full text-sm text-red-700">{err.message}</span>}
    </div>
  )
}

/** Every payment and refund recorded against invoices, newest first. Recording happens on the invoice itself. */
export function Payments() {
  const { org } = useCrm()
  const currency = useCurrency()
  const list = useQuery({ queryKey: ['crm', org, 'payments'], queryFn: () => crmApi.payments(org), enabled: !!org })
  const page = useClientPagination(list.data ?? [], 25)
  const net = list.data?.reduce((a, p) => a + p.amount_minor, 0) ?? 0
  return (
    <div className="space-y-5">
      <PageHeader title="Payments" subtitle="Money received and refunded, as recorded by hand against invoices." />
      {list.isPending && <PageSpinner />}
      {list.error && <Alert>{list.error.message}</Alert>}
      {list.data?.length === 0 && <EmptyState title="No payments yet">Open an invoice and record a payment when the money reaches you.</EmptyState>}
      {list.data && list.data.length > 0 && (
        <Card className="overflow-x-auto p-0">
          <table className="w-full min-w-[600px] text-left text-[15px]">
            <caption className="px-4 py-3 text-left text-sm text-muted">
              Net received in this list: <span className="font-medium text-ink tabular-nums">{formatMoney(net, currency)}</span>
            </caption>
            <thead className="border-y border-line text-sm text-muted">
              <tr>
                <th className="px-4 py-3 font-medium">Date</th>
                <th className="px-4 py-3 font-medium">Invoice</th>
                <th className="px-4 py-3 font-medium">Client</th>
                <th className="px-4 py-3 font-medium">Method</th>
                <th className="px-4 py-3 text-right font-medium">Amount</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {page.items.map((p) => (
                <tr key={p.id}>
                  <td className="px-4 py-3">{formatDate(p.received_on)}</td>
                  <td className="px-4 py-3">
                    <Link to={`/app/crm/docs/${p.invoice_id}`} className="font-medium hover:underline">
                      {p.invoice_number}
                    </Link>
                  </td>
                  <td className="px-4 py-3">{p.contact_name ?? '—'}</td>
                  <td className="px-4 py-3">{p.method}</td>
                  <td className="px-4 py-3 text-right tabular-nums">{p.amount_minor < 0 ? `Refund ${formatMoney(-p.amount_minor, currency)}` : formatMoney(p.amount_minor, currency)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <Pager offset={page.offset} limit={page.limit} total={page.total} onPage={page.setOffset} />
        </Card>
      )}
    </div>
  )
}

const CATEGORIES = ['travel', 'equipment', 'accommodation', 'food', 'software', 'marketing', 'printing', 'fees', 'other']

export function Expenses() {
  const { org, financeManage } = useCrm()
  const currency = useCurrency()
  const qc = useQueryClient()
  const list = useQuery({ queryKey: ['crm', org, 'expenses'], queryFn: () => crmApi.expenses(org), enabled: !!org })
  const jobs = useQuery({ queryKey: ['crm', org, 'jobs', '', ''], queryFn: () => crmApi.jobs(org), enabled: !!org })
  const vendors = useQuery({ queryKey: ['crm', org, 'contacts', 'vendors'], queryFn: async () => [...(await crmApi.contacts(org, { kind: 'vendor' })), ...(await crmApi.contacts(org, { kind: 'freelancer' }))], enabled: !!org })
  const [open, setOpen] = useState(false)
  const [f, setF] = useState({ description: '', category: 'other', amount: '', incurred_on: todayIso(), job_id: '', vendor_id: '', billable: false })
  const minor = parseMajor(f.amount, currency)
  const refresh = () => void qc.invalidateQueries({ queryKey: ['crm', org] })
  const add = useMutation({
    mutationFn: () => crmApi.addExpense(org, { description: f.description.trim(), category: f.category, amount_minor: minor ?? 0, incurred_on: f.incurred_on || null, job_id: f.job_id || null, vendor_id: f.vendor_id || null, billable: f.billable }),
    onSuccess: () => {
      setOpen(false)
      setF({ description: '', category: 'other', amount: '', incurred_on: todayIso(), job_id: '', vendor_id: '', billable: false })
      refresh()
    },
  })
  const del = useMutation({ mutationFn: (id: string) => crmApi.deleteExpense(org, id), onSuccess: refresh })
  const expPage = useClientPagination(list.data ?? [], 25)
  const total = list.data?.reduce((a, e) => a + e.amount_minor, 0) ?? 0
  return (
    <div className="space-y-5">
      <PageHeader
        title="Expenses"
        subtitle="What the business spent, by job and category. It feeds the profit report."
        actions={
          financeManage && (
            <Button icon={<Icon name="plus" />} onClick={() => setOpen(true)}>
              Record an expense
            </Button>
          )
        }
      />
      {list.isPending && <PageSpinner />}
      {(list.error || del.error) && <Alert>{list.error?.message ?? del.error?.message}</Alert>}
      {list.data?.length === 0 && <EmptyState title="No expenses yet">Record travel, equipment, printing and other costs here.</EmptyState>}
      {list.data && list.data.length > 0 && (
        <Card className="overflow-x-auto p-0">
          <table className="w-full min-w-[640px] text-left text-[15px]">
            <caption className="px-4 py-3 text-left text-sm text-muted">
              Total in this list: <span className="font-medium text-ink tabular-nums">{formatMoney(total, currency)}</span>
            </caption>
            <thead className="border-y border-line text-sm text-muted">
              <tr>
                <th className="px-4 py-3 font-medium">Date</th>
                <th className="px-4 py-3 font-medium">What for</th>
                <th className="px-4 py-3 font-medium">Category</th>
                <th className="px-4 py-3 font-medium">Job</th>
                <th className="px-4 py-3 text-right font-medium">Amount</th>
                <th className="px-4 py-3 font-medium">Receipt</th>
                {financeManage && <th className="px-4 py-3" />}
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {expPage.items.map((e) => (
                <tr key={e.id}>
                  <td className="px-4 py-3">{formatDate(e.incurred_on)}</td>
                  <td className="px-4 py-3">
                    {e.description}
                    {e.vendor_name && <span className="block text-sm text-muted">{e.vendor_name}</span>}
                  </td>
                  <td className="px-4 py-3">{e.category}{e.billable ? ' · billable' : ''}</td>
                  <td className="px-4 py-3">{e.job_id ? <Link className="hover:underline" to={`/app/crm/jobs/${e.job_id}`}>{e.job_name}</Link> : '—'}</td>
                  <td className="px-4 py-3 text-right tabular-nums">{formatMoney(e.amount_minor, currency)}</td>
                  <td className="px-4 py-3">
                    <Receipt org={org} e={e} canEdit={financeManage} onChange={refresh} />
                  </td>
                  {financeManage && (
                    <td className="px-4 py-3 text-right">
                      <Button size="sm" variant="ghost" onClick={() => del.mutate(e.id)}>
                        Delete
                      </Button>
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
          <Pager offset={expPage.offset} limit={expPage.limit} total={expPage.total} onPage={expPage.setOffset} />
        </Card>
      )}
      <AccountingExport org={org} />
      <Dialog open={open} onClose={() => setOpen(false)} title="Record an expense">
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault()
            if (f.description.trim() && minor !== null && minor >= 0) add.mutate()
          }}
        >
          <TextField label="What was it for" value={f.description} maxLength={200} onChange={(e) => setF({ ...f, description: e.target.value })} required autoFocus />
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <TextField label={`Amount (${currency})`} inputMode="decimal" value={f.amount} onChange={(e) => setF({ ...f, amount: e.target.value })} error={f.amount && (minor === null || minor < 0) ? 'Enter an amount such as 450 or 450.50' : null} required />
            <TextField label="Date" type="date" value={f.incurred_on} onChange={(e) => setF({ ...f, incurred_on: e.target.value })} />
            <label className="text-sm">
              <span className="mb-1.5 block font-medium">Category</span>
              <select className="select-control h-11 w-full rounded-lg border border-line-strong bg-surface py-2 pl-3 pr-9" value={f.category} onChange={(e) => setF({ ...f, category: e.target.value })}>
                {CATEGORIES.map((c) => (
                  <option key={c} value={c}>
                    {c[0].toUpperCase() + c.slice(1)}
                  </option>
                ))}
              </select>
            </label>
            <label className="text-sm">
              <span className="mb-1.5 block font-medium">Job (optional)</span>
              <select className="select-control h-11 w-full rounded-lg border border-line-strong bg-surface py-2 pl-3 pr-9" value={f.job_id} onChange={(e) => setF({ ...f, job_id: e.target.value })}>
                <option value="">Not for one job</option>
                {jobs.data?.map((j) => (
                  <option key={j.id} value={j.id}>
                    {j.name}
                  </option>
                ))}
              </select>
            </label>
          </div>
          {!!vendors.data?.length && (
            <label className="block text-sm">
              <span className="mb-1.5 block font-medium">Paid to (optional)</span>
              <select className="select-control h-11 w-full rounded-lg border border-line-strong bg-surface py-2 pl-3 pr-9" value={f.vendor_id} onChange={(e) => setF({ ...f, vendor_id: e.target.value })}>
                <option value="">Nobody in particular</option>
                {vendors.data.map((v) => (
                  <option key={v.id} value={v.id}>
                    {v.name}
                  </option>
                ))}
              </select>
            </label>
          )}
          <CheckField label="Billable to the client" checked={f.billable} onChange={(e) => setF({ ...f, billable: e.target.checked })} />
          {add.error && <Alert>{add.error.message}</Alert>}
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={() => setOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" loading={add.isPending} disabled={!f.description.trim() || minor === null || minor < 0}>
              Save expense
            </Button>
          </div>
        </form>
      </Dialog>
    </div>
  )
}
