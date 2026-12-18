import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router'
import { crmApi } from '../../api/crm'
import type { DocKind } from '../../api/crm'
import { Alert, Button, Card, EmptyState, Icon, PageHeader, PageSpinner, Pager, useClientPagination } from '../../components/ui'
import { DocStateBadge, KIND_LABEL, KIND_PLURAL, useCrm, useDebounced } from '../../features/crm/bits'
import { formatMoney } from '../../features/crm/money'
import { NewDocDialog } from '../../features/crm/NewDocDialog'
import { formatDate } from '../../lib/format'

const BLURB: Record<DocKind, string> = {
  quote: 'Price what you offer. The client opens a private link and accepts or declines.',
  contract: 'The agreement. The client reads it on their link and agrees by typing their name.',
  invoice: 'What the client owes. Payments you record update its status on their own.',
}

/** Quotations, contracts or invoices: one list per kind, newest first. */
export default function Documents({ kind }: { kind: DocKind }) {
  const { org, canManage, financeManage, financeView } = useCrm()
  const [state, setState] = useState('')
  const [q, setQ] = useState('')
  const term = useDebounced(q.trim())
  const [adding, setAdding] = useState(false)
  const list = useQuery({ queryKey: ['crm', org, 'docs', kind, state, term], queryFn: () => crmApi.docs(org, { kind, state: state || undefined, q: term }), enabled: !!org && (kind !== 'invoice' || financeView) })
  const page = useClientPagination(list.data ?? [], 25)
  const mayCreate = kind === 'invoice' ? financeManage : canManage
  return (
    <div className="space-y-5">
      <PageHeader
        title={KIND_PLURAL[kind]}
        subtitle={BLURB[kind]}
        actions={
          mayCreate && (
            <Button icon={<Icon name="plus" />} onClick={() => setAdding(true)}>
              New {KIND_LABEL[kind].toLowerCase()}
            </Button>
          )
        }
      />
      <div className="flex flex-wrap items-end gap-3">
        <label className="text-sm">
          <span className="mb-1 block font-medium">Search</span>
          <input className="h-10 rounded-lg border border-line-strong bg-surface px-3" placeholder="Number or title" value={q} onChange={(e) => setQ(e.target.value)} />
        </label>
        <label className="text-sm">
          <span className="mb-1 block font-medium">Show</span>
          <select className="select-control h-10 rounded-lg border border-line-strong bg-surface py-1.5 pl-3 pr-9" value={state} onChange={(e) => setState(e.target.value)}>
            <option value="">All</option>
            <option value="draft">Drafts</option>
            <option value="issued">Issued</option>
            <option value="void">Void</option>
          </select>
        </label>
      </div>
      {list.isPending && kind !== 'invoice' && <PageSpinner />}
      {list.error && <Alert>{list.error.message}</Alert>}
      {list.data && list.data.length === 0 && (
        <EmptyState title={term || state ? 'Nothing matches' : `No ${KIND_PLURAL[kind].toLowerCase()} yet`} action={mayCreate && !term && !state ? <Button onClick={() => setAdding(true)}>Make the first one</Button> : undefined}>
          {term || state ? 'Try a different search.' : BLURB[kind]}
        </EmptyState>
      )}
      {list.data && list.data.length > 0 && (
        <Card className="overflow-x-auto p-0">
          <table className="w-full min-w-[640px] text-left text-[15px]">
            <thead className="border-b border-line text-sm text-muted">
              <tr>
                <th className="px-4 py-3 font-medium">Number</th>
                <th className="px-4 py-3 font-medium">Title</th>
                <th className="px-4 py-3 font-medium">Client</th>
                <th className="px-4 py-3 font-medium">{kind === 'invoice' ? 'Due' : kind === 'quote' ? 'Valid until' : 'Issued'}</th>
                {kind !== 'contract' && <th className="px-4 py-3 text-right font-medium">Total</th>}
                {kind === 'invoice' && <th className="px-4 py-3 text-right font-medium">Balance</th>}
                <th className="px-4 py-3 font-medium">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {page.items.map((d) => (
                <tr key={d.id}>
                  <td className="px-4 py-3">
                    <Link to={`/app/crm/docs/${d.id}`} className="font-medium hover:underline">
                      {d.number ?? 'Draft'}
                    </Link>
                  </td>
                  <td className="px-4 py-3">{d.title}</td>
                  <td className="px-4 py-3">{d.contact_name}</td>
                  <td className="px-4 py-3">{formatDate(kind === 'contract' ? d.issued_on : d.due_on) || '—'}</td>
                  {kind !== 'contract' && <td className="px-4 py-3 text-right tabular-nums">{formatMoney(d.total_minor, d.currency)}</td>}
                  {kind === 'invoice' && <td className="px-4 py-3 text-right tabular-nums">{d.state === 'issued' ? formatMoney(d.balance_minor, d.currency) : '—'}</td>}
                  <td className="px-4 py-3">
                    <DocStateBadge d={d} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <Pager offset={page.offset} limit={page.limit} total={page.total} onPage={page.setOffset} />
        </Card>
      )}
      {adding && <NewDocDialog open kind={kind} onClose={() => setAdding(false)} />}
    </div>
  )
}
