import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useNavigate } from 'react-router'
import { crmApi } from '../../api/crm'
import type { DocKind, Lead } from '../../api/crm'
import { Alert, Button, Dialog, TextField } from '../../components/ui'
import { KIND_LABEL, useCrm } from './bits'

const TEMPLATE_KIND = { quote: 'quote_terms', contract: 'contract', invoice: 'invoice_terms' } as const

/** Start a draft quotation, contract or invoice: pick the client, give it a title, optionally start from a package (price lines) or a template (wording). */
export function NewDocDialog({ open, kind, lead, contactId, jobId, onClose }: { open: boolean; kind: DocKind; lead?: Lead; contactId?: string; jobId?: string; onClose: () => void }) {
  const { org } = useCrm()
  const navigate = useNavigate()
  const qc = useQueryClient()
  const contacts = useQuery({ queryKey: ['crm', org, 'contacts', 'pick'], queryFn: () => crmApi.contacts(org), enabled: !!org && open })
  const packages = useQuery({ queryKey: ['crm', org, 'packages'], queryFn: () => crmApi.packages(org), enabled: !!org && open && kind !== 'contract' })
  const templates = useQuery({ queryKey: ['crm', org, 'templates', TEMPLATE_KIND[kind]], queryFn: () => crmApi.templates(org, TEMPLATE_KIND[kind]), enabled: !!org && open })
  const [contact, setContact] = useState(contactId ?? lead?.contact_id ?? '')
  const [title, setTitle] = useState(lead ? `${KIND_LABEL[kind]} for ${lead.name}` : '')
  const [pkg, setPkg] = useState('')
  const [tpl, setTpl] = useState('')
  const create = useMutation({
    mutationFn: async () => {
      let cid = contact
      if (!cid && lead) cid = (lead.contact_id ?? (await crmApi.convertLead(org, lead.id)).id) // a lead becomes a client the moment it is quoted
      return crmApi.createDoc(org, { kind, contact_id: cid, lead_id: lead?.id ?? null, job_id: jobId ?? null, title: title.trim(), package_id: pkg || null, template_id: tpl || null })
    },
    onSuccess: (d) => {
      void qc.invalidateQueries({ queryKey: ['crm', org] })
      onClose()
      navigate(`/app/crm/docs/${d.id}`)
    },
  })
  const needsContact = !contact && !lead
  return (
    <Dialog open={open} onClose={onClose} title={`New ${KIND_LABEL[kind].toLowerCase()}`}>
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault()
          if (title.trim() && !needsContact) create.mutate()
        }}
      >
        {lead && !lead.contact_id ? (
          <p className="rounded-lg bg-paper px-3 py-2 text-sm text-muted">{lead.name} becomes a client when you start this {KIND_LABEL[kind].toLowerCase()}.</p>
        ) : (
          <label className="block text-sm">
            <span className="mb-1.5 block font-medium">Client</span>
            <select className="select-control h-11 w-full rounded-lg border border-line-strong bg-surface py-2 pl-3 pr-9" value={contact} onChange={(e) => setContact(e.target.value)} required>
              <option value="">Choose a client</option>
              {contacts.data
                ?.filter((c) => c.kind !== 'vendor' && c.kind !== 'freelancer')
                .map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
            </select>
          </label>
        )}
        <TextField label="Title" value={title} maxLength={160} onChange={(e) => setTitle(e.target.value)} required hint="Shown at the top of the document. You can use {{client_name}} and other details; they are filled in when you issue it." />
        {kind !== 'contract' && (packages.data?.length ?? 0) > 0 && (
          <label className="block text-sm">
            <span className="mb-1.5 block font-medium">Start from a package (optional)</span>
            <select className="select-control h-11 w-full rounded-lg border border-line-strong bg-surface py-2 pl-3 pr-9" value={pkg} onChange={(e) => setPkg(e.target.value)}>
              <option value="">Empty: I will add the lines</option>
              {packages.data?.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </select>
          </label>
        )}
        {(templates.data?.length ?? 0) > 0 && (
          <label className="block text-sm">
            <span className="mb-1.5 block font-medium">Wording from a template (optional)</span>
            <select className="select-control h-11 w-full rounded-lg border border-line-strong bg-surface py-2 pl-3 pr-9" value={tpl} onChange={(e) => setTpl(e.target.value)}>
              <option value="">Write it myself</option>
              {templates.data?.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.name}
                </option>
              ))}
            </select>
          </label>
        )}
        {create.error && <Alert>{create.error.message}</Alert>}
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" loading={create.isPending} disabled={!title.trim() || needsContact}>
            Create draft
          </Button>
        </div>
      </form>
    </Dialog>
  )
}
