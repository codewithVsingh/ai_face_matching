import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router'
import { crmApi } from '../../api/crm'
import type { Lead, LeadInput, Stage } from '../../api/crm'
import { Alert, Badge, Button, Card, Dialog, EmptyState, Icon, PageHeader, PageSpinner, Pager, PromptDialog, TextAreaField, TextField, useClientPagination } from '../../components/ui'
import { day, SOURCE_LABEL, STAGE_LABEL, STAGES, StageBadge, useCrm, useCrmSettings, useDebounced } from '../../features/crm/bits'
import { formatMoney, parseMajor, toMajorText } from '../../features/crm/money'
import { cn } from '../../lib/format'

const EVENT_TYPES = ['Wedding', 'Birthday', 'Corporate event', 'Conference', 'Portrait session', 'Product shoot', 'Other']

/** Add or change a lead by hand. Enquiries from the public form and event guest cards arrive on their own. */
export function LeadDialog({ open, lead, onClose, onSaved }: { open: boolean; lead?: Lead; onClose: () => void; onSaved?: (l: Lead) => void }) {
  const { org } = useCrm()
  const currency = useCrmSettings().data?.currency ?? 'INR'
  const qc = useQueryClient()
  const [f, setF] = useState(() => ({
    name: lead?.name ?? '',
    email: lead?.email ?? '',
    phone: lead?.phone ?? '',
    source: (lead && ['manual', 'referral', 'other'].includes(lead.source) ? lead.source : 'manual') as 'manual' | 'referral' | 'other',
    source_detail: lead?.source_detail ?? '',
    event_type: lead?.event_type ?? '',
    wanted_date: lead?.wanted_date ?? '',
    location: lead?.location ?? '',
    budget: lead?.budget_minor != null ? toMajorText(lead.budget_minor, currency) : '',
    message: lead?.message ?? '',
  }))
  const set = (p: Partial<typeof f>) => setF((x) => ({ ...x, ...p }))
  const budget = f.budget.trim() ? parseMajor(f.budget, currency) : null
  const badBudget = f.budget.trim() !== '' && budget === null
  const save = useMutation({
    mutationFn: () => {
      const body: LeadInput = {
        name: f.name.trim(),
        email: f.email.trim() || null,
        phone: f.phone.trim() || null,
        source_detail: f.source_detail.trim() || null,
        event_type: f.event_type || null,
        wanted_date: f.wanted_date || null,
        location: f.location.trim() || null,
        budget_minor: budget,
        message: f.message.trim() || null,
      }
      if (!lead || ['manual', 'referral', 'other'].includes(lead.source)) body.source = f.source
      return lead ? crmApi.updateLead(org, lead.id, body) : crmApi.createLead(org, body)
    },
    onSuccess: (l) => {
      void qc.invalidateQueries({ queryKey: ['crm', org] })
      onSaved?.(l)
      onClose()
    },
  })
  const fixedSource = lead && !['manual', 'referral', 'other'].includes(lead.source)
  return (
    <Dialog open={open} onClose={onClose} title={lead ? 'Edit lead' : 'New lead'} size="lg">
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault()
          if (f.name.trim() && !badBudget) save.mutate()
        }}
      >
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <TextField label="Name" value={f.name} maxLength={120} required onChange={(e) => set({ name: e.target.value })} autoFocus />
          <TextField label="E-mail" type="email" value={f.email} onChange={(e) => set({ email: e.target.value })} />
          <TextField label="Phone" value={f.phone} maxLength={30} onChange={(e) => set({ phone: e.target.value })} hint="Digits, + ( ) - . and spaces" />
          {fixedSource ? (
            <p className="text-sm text-muted sm:pt-8">Came in as: {SOURCE_LABEL[lead.source] ?? lead.source}</p>
          ) : (
            <label className="text-sm">
              <span className="mb-1.5 block font-medium">How they found you</span>
              <select className="select-control h-11 w-full rounded-lg border border-line-strong bg-surface py-2 pl-3 pr-9" value={f.source} onChange={(e) => set({ source: e.target.value as typeof f.source })}>
                <option value="manual">Added by hand</option>
                <option value="referral">Referral</option>
                <option value="other">Other</option>
              </select>
            </label>
          )}
          <label className="text-sm">
            <span className="mb-1.5 block font-medium">Type of event</span>
            <select className="select-control h-11 w-full rounded-lg border border-line-strong bg-surface py-2 pl-3 pr-9" value={f.event_type} onChange={(e) => set({ event_type: e.target.value })}>
              <option value="">Not said</option>
              {EVENT_TYPES.map((t) => (
                <option key={t}>{t}</option>
              ))}
            </select>
          </label>
          <TextField label="Date they want" type="date" value={f.wanted_date} onChange={(e) => set({ wanted_date: e.target.value })} />
          <TextField label="Where" value={f.location} maxLength={160} onChange={(e) => set({ location: e.target.value })} />
          <TextField label={`Budget (${currency})`} inputMode="decimal" value={f.budget} onChange={(e) => set({ budget: e.target.value })} error={badBudget ? 'Enter an amount such as 25000 or 25000.50' : null} />
        </div>
        <TextField label="Where from (optional)" value={f.source_detail} maxLength={120} onChange={(e) => set({ source_detail: e.target.value })} hint="For example the name of the person who referred them" />
        <TextAreaField label="What they asked for" rows={3} value={f.message} maxLength={2000} onChange={(e) => set({ message: e.target.value })} />
        {save.error && <Alert>{save.error.message}</Alert>}
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" loading={save.isPending} disabled={!f.name.trim() || badBudget}>
            {lead ? 'Save' : 'Add lead'}
          </Button>
        </div>
      </form>
    </Dialog>
  )
}

/** Change a lead's stage; moving to Lost asks why first. */
export function useStageChange() {
  const { org } = useCrm()
  const qc = useQueryClient()
  const [losing, setLosing] = useState<Lead | null>(null)
  const move = useMutation({
    mutationFn: (v: { id: string; stage: Stage; reason?: string }) => crmApi.setStage(org, v.id, v.stage, v.reason),
    onSuccess: () => {
      setLosing(null)
      void qc.invalidateQueries({ queryKey: ['crm', org] })
    },
  })
  const change = (l: Lead, stage: Stage) => (stage === 'lost' ? setLosing(l) : move.mutate({ id: l.id, stage }))
  const dialog = (
    <PromptDialog
      open={!!losing}
      title="Mark as lost"
      label="Why was it lost?"
      confirmLabel="Mark as lost"
      busy={move.isPending}
      error={move.error?.message}
      onSubmit={(reason) => losing && move.mutate({ id: losing.id, stage: 'lost', reason })}
      onClose={() => setLosing(null)}
    />
  )
  return { change, dialog, error: move.error?.message, pending: move.isPending }
}

function LeadCard({ lead, onStage, canManage }: { lead: Lead; onStage: (l: Lead, s: Stage) => void; canManage: boolean }) {
  const currency = useCrmSettings().data?.currency ?? 'INR'
  return (
    <li
      className={cn('rounded-xl border border-line bg-surface p-3', canManage && 'cursor-grab active:cursor-grabbing')}
      draggable={canManage}
      onDragStart={(e) => {
        e.dataTransfer.setData('text/plain', lead.id)
        e.dataTransfer.effectAllowed = 'move'
      }}
    >
      <Link to={`/app/crm/leads/${lead.id}`} className="block font-medium hover:underline">
        {lead.name}
      </Link>
      <p className="mt-0.5 text-sm text-muted">{[lead.event_type, lead.wanted_date ? day(lead.wanted_date) : null, lead.budget_minor != null ? formatMoney(lead.budget_minor, currency) : null].filter(Boolean).join(' · ') || 'No details yet'}</p>
      <div className="mt-2 flex flex-wrap items-center gap-2">
        <Badge>{SOURCE_LABEL[lead.source] ?? lead.source}</Badge>
        {lead.follow_up_overdue && <Badge tone="bad">Follow-up overdue</Badge>}
        {!lead.follow_up_overdue && lead.next_follow_up && <Badge tone="warn">Follow-up {day(lead.next_follow_up)}</Badge>}
      </div>
      {canManage && (
        <label className="mt-2 block text-xs">
          <span className="sr-only">Move {lead.name} to a stage</span>
          <select className="select-control w-full rounded-lg border border-line-strong bg-surface py-1.5 pl-2 pr-8 text-sm" value={lead.stage} onChange={(e) => onStage(lead, e.target.value as Stage)}>
            {STAGES.map((s) => (
              <option key={s} value={s}>
                {STAGE_LABEL[s]}
              </option>
            ))}
          </select>
        </label>
      )}
    </li>
  )
}

/** Enquiries as a board (one column per stage) or a list. Cards can be dragged to another column; the stage is written on every card and each has a menu, so nothing depends on colour or on dragging. */
export default function Leads() {
  const { org, canManage } = useCrm()
  const [view, setView] = useState<'board' | 'list'>('board')
  const [q, setQ] = useState('')
  const term = useDebounced(q.trim())
  const [source, setSource] = useState('')
  const [adding, setAdding] = useState(false)
  const stage = useStageChange()
  const [over, setOver] = useState<Stage | null>(null)
  const list = useQuery({ queryKey: ['crm', org, 'leads', term, source], queryFn: () => crmApi.leads(org, { q: term, source }), enabled: !!org })
  const listPage = useClientPagination(list.data ?? [], 25)
  return (
    <div className="space-y-5">
      <PageHeader
        title="Leads"
        subtitle="Every enquiry, where it came from and what happens next."
        actions={
          canManage && (
            <Button icon={<Icon name="plus" />} onClick={() => setAdding(true)}>
              New lead
            </Button>
          )
        }
      />
      <div className="flex flex-wrap items-end gap-3">
        <label className="text-sm">
          <span className="mb-1 block font-medium">Search</span>
          <input className="h-10 rounded-lg border border-line-strong bg-surface px-3" placeholder="Name or e-mail" value={q} onChange={(e) => setQ(e.target.value)} />
        </label>
        <label className="text-sm">
          <span className="mb-1 block font-medium">Source</span>
          <select className="select-control h-10 rounded-lg border border-line-strong bg-surface py-1.5 pl-3 pr-9" value={source} onChange={(e) => setSource(e.target.value)}>
            <option value="">All sources</option>
            {Object.entries(SOURCE_LABEL).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
        </label>
        <div role="group" aria-label="View" className="ml-auto flex overflow-hidden rounded-lg border border-line-strong">
          {(['board', 'list'] as const).map((v) => (
            <button key={v} type="button" aria-pressed={view === v} className={cn('px-3 py-2 text-sm font-medium', view === v ? 'bg-brand-600 text-white' : 'bg-surface hover:bg-paper')} onClick={() => setView(v)}>
              {v === 'board' ? 'Board' : 'List'}
            </button>
          ))}
        </div>
      </div>
      {stage.error && <Alert>{stage.error}</Alert>}
      {list.isPending && <PageSpinner />}
      {list.error && <Alert>{list.error.message}</Alert>}
      {list.data && list.data.length === 0 && (
        <EmptyState title={term || source ? 'No leads match' : 'No leads yet'} action={canManage && !term && !source ? <Button onClick={() => setAdding(true)}>Add the first lead</Button> : undefined}>
          {term || source ? 'Try a different search.' : 'Enquiries from your enquiry form, event guest cards and anything you add by hand appear here.'}
        </EmptyState>
      )}
      {list.data && list.data.length > 0 && view === 'board' && (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-5" aria-label="Lead board">
          {STAGES.map((s) => {
            const items = list.data.filter((l) => l.stage === s)
            return (
              <section
                key={s}
                aria-label={`${STAGE_LABEL[s]}, ${items.length}`}
                className={cn('rounded-2xl bg-paper p-3', over === s && 'ring-2 ring-brand-600')}
                onDragOver={(e) => {
                  if (!canManage) return
                  e.preventDefault() // allow a drop here
                  setOver(s)
                }}
                onDragLeave={() => setOver((o) => (o === s ? null : o))}
                onDrop={(e) => {
                  e.preventDefault()
                  setOver(null)
                  const lead = list.data?.find((l) => l.id === e.dataTransfer.getData('text/plain'))
                  if (canManage && lead && lead.stage !== s) stage.change(lead, s) // dropping on Lost asks why first, like the menu does
                }}
              >
                <h2 className="mb-2 flex items-center justify-between text-sm font-semibold">
                  {STAGE_LABEL[s]}
                  <span className="rounded-full bg-ink/5 px-2 py-0.5 text-xs">{items.length}</span>
                </h2>
                <ul role="list" className="space-y-2">
                  {items.map((l) => (
                    <LeadCard key={l.id} lead={l} onStage={stage.change} canManage={canManage} />
                  ))}
                </ul>
              </section>
            )
          })}
        </div>
      )}
      {list.data && list.data.length > 0 && view === 'list' && (
        <Card className="overflow-x-auto p-0">
          <table className="w-full min-w-[640px] text-left text-[15px]">
            <thead className="border-b border-line text-sm text-muted">
              <tr>
                <th className="px-4 py-3 font-medium">Name</th>
                <th className="px-4 py-3 font-medium">Stage</th>
                <th className="px-4 py-3 font-medium">Source</th>
                <th className="px-4 py-3 font-medium">Wanted</th>
                <th className="px-4 py-3 font-medium">Next follow-up</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {listPage.items.map((l) => (
                <tr key={l.id}>
                  <td className="px-4 py-3">
                    <Link to={`/app/crm/leads/${l.id}`} className="font-medium hover:underline">
                      {l.name}
                    </Link>
                  </td>
                  <td className="px-4 py-3">
                    <StageBadge stage={l.stage} />
                  </td>
                  <td className="px-4 py-3">{SOURCE_LABEL[l.source] ?? l.source}</td>
                  <td className="px-4 py-3">{[l.event_type, l.wanted_date ? day(l.wanted_date) : null].filter(Boolean).join(' · ') || '—'}</td>
                  <td className="px-4 py-3">{l.next_follow_up ? `${l.follow_up_overdue ? 'Overdue: ' : ''}${day(l.next_follow_up)}` : '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <Pager offset={listPage.offset} limit={listPage.limit} total={listPage.total} onPage={listPage.setOffset} />
        </Card>
      )}
      {adding && <LeadDialog open onClose={() => setAdding(false)} />}
      {stage.dialog}
    </div>
  )
}
