import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router'
import { crmApi } from '../../api/crm'
import type { Contact, ContactInput, ContactKind } from '../../api/crm'
import { Alert, Badge, Button, Card, Dialog, EmptyState, Icon, PageHeader, PageSpinner, Pager, TextAreaField, TextField, useClientPagination } from '../../components/ui'
import { useCrm, useDebounced } from '../../features/crm/bits'

export const CONTACT_KIND_LABEL: Record<ContactKind, string> = { person: 'Person', company: 'Company', vendor: 'Vendor', freelancer: 'Freelancer' }

export function ContactDialog({ open, contact, defaultKind = 'person', onClose, onSaved }: { open: boolean; contact?: Contact; defaultKind?: ContactKind; onClose: () => void; onSaved?: (c: Contact) => void }) {
  const { org } = useCrm()
  const qc = useQueryClient()
  const companies = useQuery({ queryKey: ['crm', org, 'contacts', 'company'], queryFn: () => crmApi.contacts(org, { kind: 'company' }), enabled: !!org && open })
  const [f, setF] = useState(() => ({
    kind: (contact?.kind ?? defaultKind) as ContactKind,
    name: contact?.name ?? '',
    company_id: contact?.company_id ?? '',
    email: contact?.email ?? '',
    phone: contact?.phone ?? '',
    address: contact?.address ?? '',
    tax_id: contact?.tax_id ?? '',
    notes: contact?.notes ?? '',
  }))
  const set = (p: Partial<typeof f>) => setF((x) => ({ ...x, ...p }))
  const save = useMutation({
    mutationFn: () => {
      const body: ContactInput = {
        kind: f.kind,
        name: f.name.trim(),
        company_id: f.kind === 'company' ? null : f.company_id || null,
        email: f.email.trim() || null,
        phone: f.phone.trim() || null,
        address: f.address.trim() || null,
        tax_id: f.tax_id.trim() || null,
        notes: f.notes.trim() || null,
      }
      return contact ? crmApi.updateContact(org, contact.id, body) : crmApi.createContact(org, body)
    },
    onSuccess: (c) => {
      void qc.invalidateQueries({ queryKey: ['crm', org] })
      onSaved?.(c)
      onClose()
    },
  })
  return (
    <Dialog open={open} onClose={onClose} title={contact ? 'Edit contact' : 'New contact'} size="lg">
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault()
          if (f.name.trim()) save.mutate()
        }}
      >
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <label className="text-sm">
            <span className="mb-1.5 block font-medium">What they are</span>
            <select className="select-control h-11 w-full rounded-lg border border-line-strong bg-surface py-2 pl-3 pr-9" value={f.kind} onChange={(e) => set({ kind: e.target.value as ContactKind })}>
              {(Object.keys(CONTACT_KIND_LABEL) as ContactKind[]).map((k) => (
                <option key={k} value={k}>
                  {CONTACT_KIND_LABEL[k]}
                </option>
              ))}
            </select>
          </label>
          <TextField label="Name" value={f.name} maxLength={120} required autoFocus onChange={(e) => set({ name: e.target.value })} />
          {f.kind !== 'company' && (
            <label className="text-sm">
              <span className="mb-1.5 block font-medium">Company (optional)</span>
              <select className="select-control h-11 w-full rounded-lg border border-line-strong bg-surface py-2 pl-3 pr-9" value={f.company_id} onChange={(e) => set({ company_id: e.target.value })}>
                <option value="">None</option>
                {companies.data
                  ?.filter((c) => c.id !== contact?.id)
                  .map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name}
                    </option>
                  ))}
              </select>
            </label>
          )}
          <TextField label="E-mail" type="email" value={f.email} onChange={(e) => set({ email: e.target.value })} />
          <TextField label="Phone" value={f.phone} maxLength={30} onChange={(e) => set({ phone: e.target.value })} hint="Digits, + ( ) - . and spaces" />
          <TextField label="Tax number (optional)" value={f.tax_id} maxLength={40} onChange={(e) => set({ tax_id: e.target.value })} hint="Printed on their invoices if you fill it in" />
        </div>
        <TextAreaField label="Address (optional)" rows={2} value={f.address} maxLength={500} onChange={(e) => set({ address: e.target.value })} />
        <TextAreaField label="Private notes (optional)" rows={2} value={f.notes} maxLength={2000} onChange={(e) => set({ notes: e.target.value })} hint="Never shown to the client" />
        {save.error && <Alert>{save.error.message}</Alert>}
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" loading={save.isPending} disabled={!f.name.trim()}>
            {contact ? 'Save' : 'Add contact'}
          </Button>
        </div>
      </form>
    </Dialog>
  )
}

export default function Contacts() {
  const { org, canManage } = useCrm()
  const [q, setQ] = useState('')
  const term = useDebounced(q.trim())
  const [kind, setKind] = useState('')
  const [archived, setArchived] = useState(false)
  const [adding, setAdding] = useState(false)
  const list = useQuery({ queryKey: ['crm', org, 'contacts', term, kind, archived], queryFn: () => crmApi.contacts(org, { q: term, kind, archived }), enabled: !!org })
  const page = useClientPagination(list.data ?? [], 25)
  return (
    <div className="space-y-5">
      <PageHeader
        title="Contacts"
        subtitle="Clients, companies, vendors and freelancers. Their details are only used for your own quotes, bookings and invoices."
        actions={
          canManage && (
            <Button icon={<Icon name="plus" />} onClick={() => setAdding(true)}>
              New contact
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
          <span className="mb-1 block font-medium">Show</span>
          <select className="select-control h-10 rounded-lg border border-line-strong bg-surface py-1.5 pl-3 pr-9" value={kind} onChange={(e) => setKind(e.target.value)}>
            <option value="">Everyone</option>
            {(Object.keys(CONTACT_KIND_LABEL) as ContactKind[]).map((k) => (
              <option key={k} value={k}>
                {CONTACT_KIND_LABEL[k]}s
              </option>
            ))}
          </select>
        </label>
        <label className="flex items-center gap-2 pb-2 text-sm">
          <input type="checkbox" className="size-4 accent-brand-600" checked={archived} onChange={(e) => setArchived(e.target.checked)} />
          Archived only
        </label>
      </div>
      {list.isPending && <PageSpinner />}
      {list.error && <Alert>{list.error.message}</Alert>}
      {list.data && list.data.length === 0 && (
        <EmptyState title={term || kind || archived ? 'No contacts match' : 'No contacts yet'} action={canManage && !term && !kind && !archived ? <Button onClick={() => setAdding(true)}>Add a contact</Button> : undefined}>
          {term || kind || archived ? 'Try a different search.' : 'Add a client once; quotes, jobs, events and invoices all reuse the same details.'}
        </EmptyState>
      )}
      {list.data && list.data.length > 0 && (
        <Card className="overflow-x-auto p-0">
          <table className="w-full min-w-[560px] text-left text-[15px]">
            <thead className="border-b border-line text-sm text-muted">
              <tr>
                <th className="px-4 py-3 font-medium">Name</th>
                <th className="px-4 py-3 font-medium">Type</th>
                <th className="px-4 py-3 font-medium">Company</th>
                <th className="px-4 py-3 font-medium">E-mail</th>
                <th className="px-4 py-3 font-medium">Phone</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {page.items.map((c) => (
                <tr key={c.id}>
                  <td className="px-4 py-3">
                    <Link to={`/app/crm/contacts/${c.id}`} className="font-medium hover:underline">
                      {c.name}
                    </Link>{' '}
                    {c.erased && <Badge>Erased</Badge>}
                  </td>
                  <td className="px-4 py-3">{CONTACT_KIND_LABEL[c.kind]}</td>
                  <td className="px-4 py-3">{c.company_name ?? '—'}</td>
                  <td className="px-4 py-3">{c.email ?? '—'}</td>
                  <td className="px-4 py-3">{c.phone ?? '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <Pager offset={page.offset} limit={page.limit} total={page.total} onPage={page.setOffset} />
        </Card>
      )}
      {adding && <ContactDialog open onClose={() => setAdding(false)} />}
    </div>
  )
}
