import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { crmApi } from '../../api/crm'
import type { Pkg, Template } from '../../api/crm'
import { Alert, Button, Card, ConfirmDialog, Dialog, EmptyState, Icon, PageHeader, PageSpinner, TextAreaField, TextField } from '../../components/ui'
import { useCrm, useCrmSettings } from '../../features/crm/bits'
import { emptyRow, LinesEditor, rowFromLine, rowsToLines } from '../../features/crm/LinesEditor'
import type { Row } from '../../features/crm/LinesEditor'
import { formatMoney } from '../../features/crm/money'

const KIND_LABEL: Record<Template['kind'], string> = { contract: 'Contract', quote_terms: 'Quotation terms', invoice_terms: 'Invoice terms', enquiry_reply: 'Reply to an enquiry' }

function TemplateDialog({ item, onClose }: { item?: Template; onClose: () => void }) {
  const { org } = useCrm()
  const qc = useQueryClient()
  const vars = useQuery({ queryKey: ['crm', org, 'vars'], queryFn: () => crmApi.variables(org), enabled: !!org })
  const [f, setF] = useState({ kind: item?.kind ?? ('contract' as Template['kind']), name: item?.name ?? '', body: item?.body ?? '' })
  const save = useMutation({
    mutationFn: () => crmApi.saveTemplate(org, item?.id ?? null, { kind: f.kind, name: f.name.trim(), body: f.body }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['crm', org] })
      onClose()
    },
  })
  return (
    <Dialog open onClose={onClose} title={item ? 'Edit template' : 'New template'} size="lg">
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault()
          if (f.name.trim() && f.body.trim()) save.mutate()
        }}
      >
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <label className="text-sm">
            <span className="mb-1.5 block font-medium">Used for</span>
            <select className="select-control h-11 w-full rounded-lg border border-line-strong bg-surface py-2 pl-3 pr-9" value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value as Template['kind'] })}>
              {(Object.keys(KIND_LABEL) as Template['kind'][]).map((k) => (
                <option key={k} value={k}>
                  {KIND_LABEL[k]}
                </option>
              ))}
            </select>
          </label>
          <TextField label="Name" value={f.name} maxLength={120} required autoFocus onChange={(e) => setF({ ...f, name: e.target.value })} />
        </div>
        <TextAreaField label="Text" rows={12} value={f.body} maxLength={8000} onChange={(e) => setF({ ...f, body: e.target.value })} />
        {vars.data && (
          <div>
            <p className="text-sm text-muted">Click to add a detail that is filled in when a document is issued:</p>
            <div className="mt-1.5 flex flex-wrap gap-1.5">
              {Object.entries(vars.data).map(([k, label]) => (
                <button key={k} type="button" title={label} className="rounded-full border border-line-strong bg-surface px-2.5 py-1 text-xs hover:bg-paper" onClick={() => setF((x) => ({ ...x, body: `${x.body}${x.body && !/\s$/.test(x.body) ? ' ' : ''}{{${k}}}` }))}>
                  {`{{${k}}}`}
                </button>
              ))}
            </div>
          </div>
        )}
        <p className="rounded-lg bg-paper px-3 py-2 text-sm text-muted">Template wording is yours. It is not legal advice: have your contract text checked by a lawyer.</p>
        {save.error && <Alert>{save.error.message}</Alert>}
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" loading={save.isPending} disabled={!f.name.trim() || !f.body.trim()}>
            Save template
          </Button>
        </div>
      </form>
    </Dialog>
  )
}

function PackageDialog({ item, onClose }: { item?: Pkg; onClose: () => void }) {
  const { org } = useCrm()
  const settings = useCrmSettings().data
  const currency = settings?.currency ?? 'INR'
  const qc = useQueryClient()
  const [name, setName] = useState(item?.name ?? '')
  const [description, setDescription] = useState(item?.description ?? '')
  const [rows, setRows] = useState<Row[]>(() => (item ? item.lines.map((l) => rowFromLine(l, currency)) : [emptyRow()]))
  const lines = rowsToLines(rows, currency)
  const save = useMutation({
    mutationFn: () => crmApi.savePackage(org, item?.id ?? null, { name: name.trim(), description: description.trim() || null, lines: lines ?? [] }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['crm', org] })
      onClose()
    },
  })
  return (
    <Dialog open onClose={onClose} title={item ? 'Edit package' : 'New package'} size="xl">
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault()
          if (name.trim() && lines?.length) save.mutate()
        }}
      >
        <TextField label="Package name" value={name} maxLength={120} required autoFocus onChange={(e) => setName(e.target.value)} />
        <TextAreaField label="Description (optional)" rows={2} value={description} maxLength={1000} onChange={(e) => setDescription(e.target.value)} />
        <LinesEditor rows={rows} onChange={setRows} currency={currency} defaultTaxBp={settings?.default_tax_bp ?? 0} />
        {save.error && <Alert>{save.error.message}</Alert>}
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" loading={save.isPending} disabled={!name.trim() || !lines?.length}>
            Save package
          </Button>
        </div>
      </form>
    </Dialog>
  )
}

/** Reusable wording (contracts, terms) and price packages: set them up once, start every document from them. */
export default function Templates() {
  const { org, canManage } = useCrm()
  const currency = useCrmSettings().data?.currency ?? 'INR'
  const qc = useQueryClient()
  const templates = useQuery({ queryKey: ['crm', org, 'templates', 'all'], queryFn: () => crmApi.templates(org), enabled: !!org })
  const packages = useQuery({ queryKey: ['crm', org, 'packages'], queryFn: () => crmApi.packages(org), enabled: !!org })
  const [tpl, setTpl] = useState<Template | 'new' | null>(null)
  const [pkg, setPkg] = useState<Pkg | 'new' | null>(null)
  const [removing, setRemoving] = useState<{ kind: 'tpl' | 'pkg'; id: string; name: string } | null>(null)
  const remove = useMutation({
    mutationFn: (r: NonNullable<typeof removing>) => (r.kind === 'tpl' ? crmApi.deleteTemplate(org, r.id) : crmApi.deletePackage(org, r.id)),
    onSuccess: () => {
      setRemoving(null)
      void qc.invalidateQueries({ queryKey: ['crm', org] })
    },
  })
  return (
    <div className="space-y-8">
      <section className="space-y-4">
        <PageHeader
          title="Templates"
          subtitle="Contract and terms wording you reuse."
          actions={
            canManage && (
              <Button icon={<Icon name="plus" />} onClick={() => setTpl('new')}>
                New template
              </Button>
            )
          }
        />
        {templates.isPending && <PageSpinner />}
        {templates.error && <Alert>{templates.error.message}</Alert>}
        {templates.data?.length === 0 && <EmptyState title="No templates yet">Write a contract once and start every booking from it.</EmptyState>}
        <ul role="list" className="grid grid-cols-1 gap-3 md:grid-cols-2">
          {templates.data?.map((t) => (
            <li key={t.id}>
              <Card>
                <p className="text-sm text-muted">{KIND_LABEL[t.kind]}</p>
                <h3 className="font-display text-lg font-semibold">{t.name}</h3>
                <p className="mt-1 line-clamp-3 whitespace-pre-wrap text-sm text-muted">{t.body}</p>
                {canManage && (
                  <div className="mt-3 flex gap-2">
                    <Button size="sm" variant="secondary" onClick={() => setTpl(t)}>
                      Edit
                    </Button>
                    <Button size="sm" variant="ghost" onClick={() => setRemoving({ kind: 'tpl', id: t.id, name: t.name })}>
                      Delete
                    </Button>
                  </div>
                )}
              </Card>
            </li>
          ))}
        </ul>
      </section>

      <section className="space-y-4">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <h2 className="font-display text-2xl font-semibold tracking-tight">Packages</h2>
            <p className="mt-1 text-[15px] text-muted">Priced bundles that fill in a quotation or invoice.</p>
          </div>
          {canManage && (
            <Button icon={<Icon name="plus" />} onClick={() => setPkg('new')}>
              New package
            </Button>
          )}
        </div>
        {packages.data?.length === 0 && <EmptyState title="No packages yet">For example “Wedding, two photographers, one day”.</EmptyState>}
        <ul role="list" className="grid grid-cols-1 gap-3 md:grid-cols-2">
          {packages.data?.map((p) => (
            <li key={p.id}>
              <Card>
                <h3 className="font-display text-lg font-semibold">{p.name}</h3>
                <p className="text-[15px] tabular-nums">
                  {formatMoney(p.total_minor, currency)} <span className="text-sm text-muted">including tax · {p.lines.length} line{p.lines.length === 1 ? '' : 's'}</span>
                </p>
                {p.description && <p className="mt-1 text-sm text-muted">{p.description}</p>}
                {canManage && (
                  <div className="mt-3 flex gap-2">
                    <Button size="sm" variant="secondary" onClick={() => setPkg(p)}>
                      Edit
                    </Button>
                    <Button size="sm" variant="ghost" onClick={() => setRemoving({ kind: 'pkg', id: p.id, name: p.name })}>
                      Delete
                    </Button>
                  </div>
                )}
              </Card>
            </li>
          ))}
        </ul>
      </section>
      {tpl && <TemplateDialog item={tpl === 'new' ? undefined : tpl} onClose={() => setTpl(null)} />}
      {pkg && <PackageDialog item={pkg === 'new' ? undefined : pkg} onClose={() => setPkg(null)} />}
      <ConfirmDialog open={!!removing} title={`Delete “${removing?.name ?? ''}”?`} confirmLabel="Delete" danger busy={remove.isPending} error={remove.error?.message} onConfirm={() => removing && remove.mutate(removing)} onClose={() => setRemoving(null)}>
        Documents already made from it are not changed.
      </ConfirmDialog>
    </div>
  )
}
