import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { useOutletContext } from 'react-router'
import { crmApi } from '../../api/crm'
import { favListsApi, leadsApi } from '../../api/photographer'
import type { EventItem, LeadConfig, LeadConfigInput, LeadRow, LeadState } from '../../api/types'
import { Alert, Badge, Button, Card, CheckField, ConfirmDialog, EmptyState, Icon, PageSpinner, Pager, TextAreaField, TextField, buttonClass, useClientPagination, useToast } from '../../components/ui'
import { formatDateTime } from '../../lib/format'
import { useActiveWorkspace } from '../../lib/workspace'

const STATE_LABEL: Record<LeadState, string> = { confirmed: 'Confirmed', pending: 'Waiting for confirmation', unverified: 'Not verified' }
const STATE_TONE: Record<LeadState, 'good' | 'warn' | 'neutral'> = { confirmed: 'good', pending: 'warn', unverified: 'neutral' }

/** Consent-based lead capture: a card guests may tick to hear from the host (and one named sponsor). Never required, never linked to photos or searches. */
export default function EventLeads() {
  const { event } = useOutletContext<{ event: EventItem }>()
  const cfg = useQuery({ queryKey: ['lead-config', event.id], queryFn: () => leadsApi.config(event.id) })
  return (
    <div className="space-y-5">
      <p className="max-w-2xl text-[15px] text-muted">
        Offer guests a tick-box to hear from you, or ask for their details before the gallery opens. Unless you switch the gate on, the card is never needed to see or download photos. Details are not connected to which photos someone found, and everything is deleted 90 days after the event.
      </p>
      {cfg.isPending && <PageSpinner />}
      {cfg.error && <Alert>{cfg.error.message}</Alert>}
      {cfg.data && (
        <>
          <ConfigForm key={cfg.data.notice_version + cfg.data.notice + String(cfg.data.enabled)} eventId={event.id} cfg={cfg.data} />
          <LeadList eventId={event.id} totals={cfg.data.totals} mailConfigured={cfg.data.mail_configured} retention={cfg.data.retention_days} />
          <FavouriteLists eventId={event.id} retention={cfg.data.retention_days} />
        </>
      )}
    </div>
  )
}

function ConfigForm({ eventId, cfg }: { eventId: string; cfg: LeadConfig }) {
  const qc = useQueryClient()
  const toast = useToast()
  const [f, setF] = useState<LeadConfigInput>({
    enabled: cfg.enabled,
    headline: cfg.headline,
    purpose: cfg.purpose,
    recipient_label: cfg.recipient_label,
    share_with_sponsor_id: cfg.share_with_sponsor_id,
    ask_name: cfg.ask_name,
    ask_company: cfg.ask_company,
    gate: cfg.gate,
  })
  const dirty = JSON.stringify(f) !== JSON.stringify({ enabled: cfg.enabled, headline: cfg.headline, purpose: cfg.purpose, recipient_label: cfg.recipient_label, share_with_sponsor_id: cfg.share_with_sponsor_id, ask_name: cfg.ask_name, ask_company: cfg.ask_company, gate: cfg.gate })
  const set = (p: Partial<LeadConfigInput>) => setF((x) => ({ ...x, ...p }))
  const save = useMutation({
    mutationFn: () => leadsApi.saveConfig(eventId, f),
    onSuccess: (c) => {
      qc.setQueryData(['lead-config', eventId], c)
      toast.show(c.enabled ? 'Saved. Guests see the card.' : 'Saved. The card is hidden from guests.', 'success')
    },
  })
  useEffect(() => {
    if (!dirty) return
    const warn = (e: BeforeUnloadEvent) => e.preventDefault()
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [dirty])
  const sponsor = cfg.sponsors.find((s) => s.id === f.share_with_sponsor_id)?.name
  const recipient = f.recipient_label.trim() || cfg.recipient
  const named = sponsor ? `${recipient} and ${sponsor}` : recipient
  return (
    <Card>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="font-display text-lg font-semibold">The card guests see</h2>
        <CheckField label="Show the card to guests" checked={f.enabled} onChange={(e) => set({ enabled: e.target.checked })} />
      </div>
      <div className="mt-4 grid gap-6 lg:grid-cols-2">
        <div className="space-y-4">
          <TextField label="Headline" value={f.headline} maxLength={80} onChange={(e) => set({ headline: e.target.value })} />
          <TextField label="Who will contact them" value={f.recipient_label} maxLength={80} placeholder={cfg.recipient} onChange={(e) => set({ recipient_label: e.target.value })} hint="Your organisation as guests should know it. Left empty, your workspace name is used." />
          <TextAreaField label="Why (what they would hear about)" value={f.purpose} maxLength={200} rows={3} onChange={(e) => set({ purpose: e.target.value })} hint="Be specific. This sentence is part of what the guest agrees to." />
          <label className="block text-sm">
            <span className="mb-1 block font-medium">Also share with a sponsor (optional)</span>
            <select className="select-control w-full rounded-lg border border-line-strong bg-surface py-2 pl-3 pr-9" value={f.share_with_sponsor_id ?? ''} onChange={(e) => set({ share_with_sponsor_id: e.target.value || null })}>
              <option value="">Nobody else</option>
              {cfg.sponsors.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name}
                </option>
              ))}
            </select>
            <span className="mt-1 block text-muted">Nothing is sent to anyone automatically. The sponsor is named so guests know who may contact them when you pass details on.</span>
          </label>
          <div className="space-y-2">
            <CheckField label="Ask for their name" checked={f.ask_name} onChange={(e) => set({ ask_name: e.target.checked })} />
            <CheckField label="Ask for their company" checked={f.ask_company} onChange={(e) => set({ ask_company: e.target.checked })} />
          </div>
          <div className="rounded-lg border border-line p-3">
            <CheckField label="Ask before the gallery opens" checked={f.gate && f.enabled} disabled={!f.enabled} onChange={(e) => set({ gate: e.target.checked })} />
            <p className="mt-1 text-sm text-muted">
              Guests give their e-mail address (and name, if asked) to open the gallery. Being contacted stays a separate, unticked box, so nobody is made to agree to marketing to see their photos. Your own previews and clients’ proofing links are never asked.
            </p>
          </div>
        </div>
        <div>
          <p className="mb-2 text-sm font-medium">Preview (what a guest sees)</p>
          <div className="rounded-xl border border-line bg-paper p-4">
            <p className="font-display text-lg font-semibold">{f.headline || 'Stay in touch'}</p>
            <div className="mt-3 space-y-2 text-sm text-muted">
              <p className="rounded border border-dashed border-line px-3 py-2">E-mail address</p>
              {f.ask_name && <p className="rounded border border-dashed border-line px-3 py-2">Name</p>}
              {f.ask_company && <p className="rounded border border-dashed border-line px-3 py-2">Company</p>}
            </div>
            {f.gate && f.enabled && (
              <label className="mt-3 flex items-start gap-2 text-sm">
                <input type="checkbox" disabled className="mt-1" />
                <span>{cfg.gate_notice} <em className="text-muted">(to open the gallery)</em></span>
              </label>
            )}
            <label className="mt-3 flex items-start gap-2 text-sm">
              <input type="checkbox" disabled className="mt-1" />
              <span>{dirty ? `I agree that ${named} may contact me at the e-mail address I give here${f.purpose.trim() ? ` about ${f.purpose.trim().replace(/[.]+$/, '')}` : ''}. (The full wording, with how long details are kept, shows once you save.)` : cfg.notice}</span>
            </label>
          </div>
          <p className="mt-2 text-xs text-muted">
            The words guests actually agree to are saved with each answer. Changing who contacts them, why, or what is asked starts a new version; guests then see the new words.
          </p>
          {!cfg.mail_configured && <Alert tone="warn" className="mt-3">E-mail sending is not set up on this server, so addresses cannot be confirmed by e-mail. They are kept and marked “Not verified”.</Alert>}
        </div>
      </div>
      {save.error && <Alert className="mt-4">{save.error.message}</Alert>}
      <div className="mt-4 flex items-center gap-2">
        <Button loading={save.isPending} disabled={!dirty} onClick={() => save.mutate()}>
          Save
        </Button>
        {dirty && <Badge tone="warn">Not saved</Badge>}
      </div>
    </Card>
  )
}

function LeadList({ eventId, totals, mailConfigured, retention }: { eventId: string; totals: Record<string, number>; mailConfigured: boolean; retention: number }) {
  const qc = useQueryClient()
  const toast = useToast()
  const [state, setState] = useState<LeadState | ''>('')
  const [q, setQ] = useState('')
  const [term, setTerm] = useState('')
  const [removing, setRemoving] = useState<LeadRow | null>(null)
  const { can } = useActiveWorkspace()
  const canCrm = can('crm.manage')
  const toCrm = useMutation({
    mutationFn: (id: string) => crmApi.guestLeadToCrm(eventId, id),
    onSuccess: () => toast.show('Added to your Studio CRM as a lead. Open it under Studio CRM, Leads.', 'success'),
    onError: (e: Error) => toast.show(e.message, 'error'),
  })
  useEffect(() => {
    const t = window.setTimeout(() => setTerm(q.trim()), 300)
    return () => window.clearTimeout(t)
  }, [q])
  const list = useQuery({ queryKey: ['leads', eventId, state, term], queryFn: () => leadsApi.list(eventId, { state: state || undefined, q: term || undefined }) })
  const leadPage = useClientPagination(list.data?.items ?? [], 25)
  const remove = useMutation({
    mutationFn: (id: string) => leadsApi.remove(eventId, id),
    onSuccess: () => {
      setRemoving(null)
      void qc.invalidateQueries({ queryKey: ['leads', eventId] })
      void qc.invalidateQueries({ queryKey: ['lead-config', eventId] })
      toast.show('Deleted.', 'success')
    },
  })
  return (
    <Card>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="font-display text-lg font-semibold">Details guests have given</h2>
          <p className="text-sm text-muted">
            {totals.total ?? 0} in all: {totals.confirmed ?? 0} confirmed, {totals.pending ?? 0} waiting, {totals.unverified ?? 0} not verified. Deleted automatically {retention} days after the event.
          </p>
        </div>
        <a className={buttonClass('secondary', 'md')} href={leadsApi.csvUrl(eventId)} download>
          <Icon name="download" />
          Export CSV
        </a>
      </div>
      <div className="mt-4 flex flex-wrap gap-3">
        <label className="text-sm">
          <span className="sr-only">Show</span>
          <select className="select-control rounded-lg border border-line-strong bg-surface py-1.5 pl-3 pr-9" value={state} onChange={(e) => setState(e.target.value as LeadState | '')}>
            <option value="">All</option>
            <option value="confirmed">Confirmed</option>
            <option value="pending">Waiting for confirmation</option>
            <option value="unverified">Not verified</option>
          </select>
        </label>
        <label className="text-sm">
          <span className="sr-only">Search</span>
          <input className="rounded-lg border border-line bg-surface px-3 py-1.5" placeholder="Search name, company or address" value={q} onChange={(e) => setQ(e.target.value)} />
        </label>
      </div>
      {!mailConfigured && <p className="mt-3 text-sm text-muted">Without e-mail set up, every address stays “Not verified”: it may be mistyped or belong to someone else.</p>}
      {list.isPending && <PageSpinner />}
      {list.error && <Alert className="mt-3">{list.error.message}</Alert>}
      {list.data && list.data.items.length === 0 && (
        <div className="mt-4">
          <EmptyState title="Nothing here yet">Guests appear here only after they tick the box and send their details.</EmptyState>
        </div>
      )}
      {list.data && list.data.items.length > 0 && (
        <div className="mt-4 overflow-x-auto">
          <table className="w-full text-sm">
            <caption className="sr-only">Leads</caption>
            <thead className="text-left">
              <tr>
                <th scope="col" className="py-2 pr-3 font-medium">Name</th>
                <th scope="col" className="px-3 py-2 font-medium">E-mail</th>
                <th scope="col" className="px-3 py-2 font-medium">Company</th>
                <th scope="col" className="px-3 py-2 font-medium">Status</th>
                <th scope="col" className="px-3 py-2 font-medium">May contact</th>
                <th scope="col" className="px-3 py-2 font-medium">Given</th>
                <th scope="col" className="py-2 pl-3"><span className="sr-only">Delete</span></th>
              </tr>
            </thead>
            <tbody>
              {leadPage.items.map((l) => (
                <tr key={l.id} className="border-t border-line">
                  <td className="py-2 pr-3">{l.name ?? '-'}</td>
                  <td className="px-3 py-2">{l.email}</td>
                  <td className="px-3 py-2">{l.company ?? '-'}</td>
                  <td className="px-3 py-2"><Badge tone={STATE_TONE[l.state]}>{STATE_LABEL[l.state]}</Badge></td>
                  <td className="px-3 py-2">{l.marketing_ok === false ? <span className="text-muted">No (gave details to open the gallery)</span> : 'Yes'}</td>
                  <td className="px-3 py-2 text-muted">{formatDateTime(l.created_at)}</td>
                  <td className="whitespace-nowrap py-2 pl-3 text-right">
                    {canCrm && l.state === 'confirmed' && (
                      <Button variant="secondary" size="sm" aria-label={`Add ${l.email} to Studio CRM`} loading={toCrm.isPending && toCrm.variables === l.id} onClick={() => toCrm.mutate(l.id)}>
                        Add to CRM
                      </Button>
                    )}
                    <Button variant="ghost" size="sm" aria-label={`Delete ${l.email}`} onClick={() => setRemoving(l)}>
                      Delete
                    </Button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <Pager
            className="mt-3 border-t border-line pt-3 px-0"
            offset={leadPage.offset}
            limit={leadPage.limit}
            total={leadPage.total}
            onPage={leadPage.setOffset}
          />
          {list.data.total > list.data.items.length && <p className="mt-2 text-sm text-muted">Showing the first {list.data.items.length} of {list.data.total}. Export the CSV for all of them.</p>}
        </div>
      )}
      <ConfirmDialog open={!!removing} title="Delete these details?" confirmLabel="Delete" danger busy={remove.isPending} error={remove.error?.message} onConfirm={() => removing && remove.mutate(removing.id)} onClose={() => setRemoving(null)}>
        <p>{removing?.email} is removed for good, and any confirmation e-mail still waiting is cancelled.</p>
      </ConfirmDialog>
    </Card>
  )
}

/** Phase 27.2: picks a guest e-mailed to themselves AND chose to share, after saying yes on the page in that e-mail. Not tied to what they looked at, searched for or hearted anonymously. */
function FavouriteLists({ eventId, retention }: { eventId: string; retention: number }) {
  const qc = useQueryClient()
  const toast = useToast()
  const [removing, setRemoving] = useState<{ id: string; email: string } | null>(null)
  const q = useQuery({ queryKey: ['fav-lists', eventId], queryFn: () => favListsApi.list(eventId) })
  const remove = useMutation({
    mutationFn: (id: string) => favListsApi.remove(eventId, id),
    onSuccess: () => {
      setRemoving(null)
      void qc.invalidateQueries({ queryKey: ['fav-lists', eventId] })
      toast.show('Deleted.', 'success')
    },
  })
  return (
    <Card>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="font-display text-lg font-semibold">Favourite lists guests shared</h2>
          <p className="text-sm text-muted">
            Guests can e-mail themselves their hearted photos and, with a separate tick and a “yes” on the page in that e-mail, share the list and their address with you. Deleted {retention} days after the event.
            {q.data && q.data.waiting_for_guest > 0 ? ` ${q.data.waiting_for_guest} waiting for the guest to say yes (not shown to you).` : ''}
          </p>
        </div>
        <a className={buttonClass('secondary', 'md')} href={favListsApi.csvUrl(eventId)} download>
          Export CSV
        </a>
      </div>
      {q.isPending && <PageSpinner />}
      {q.error && <Alert className="mt-3">{q.error.message}</Alert>}
      {q.data && q.data.items.length === 0 && <p className="mt-4 text-sm text-muted">No shared lists yet.</p>}
      {q.data && q.data.items.length > 0 && (
        <ul role="list" className="mt-4 divide-y divide-line">
          {q.data.items.map((l) => (
            <li key={l.id} className="flex flex-wrap items-center gap-3 py-3">
              <div className="min-w-0 flex-1">
                <p className="truncate font-medium">{l.email}</p>
                <p className="text-sm text-muted">
                  {l.photos} {l.photos === 1 ? 'photo' : 'photos'} · shared {formatDateTime(l.shared_at)}
                </p>
              </div>
              <div className="flex gap-1" aria-hidden="true">
                {l.thumb_urls.map((u) => (
                  <img key={u} src={u} alt="" className="size-10 rounded object-cover" />
                ))}
              </div>
              <Button variant="ghost" size="sm" aria-label={`Delete the list of ${l.email}`} onClick={() => setRemoving({ id: l.id, email: l.email })}>
                Delete
              </Button>
            </li>
          ))}
        </ul>
      )}
      <ConfirmDialog open={!!removing} title="Delete this list?" confirmLabel="Delete" danger busy={remove.isPending} error={remove.error?.message} onConfirm={() => removing && remove.mutate(removing.id)} onClose={() => setRemoving(null)}>
        <p>The list and the address {removing?.email} are removed for good.</p>
      </ConfirmDialog>
    </Card>
  )
}
