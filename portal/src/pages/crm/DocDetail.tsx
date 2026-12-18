import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { messagingApi } from '../../api/messaging'
import type { SendChannel } from '../../api/messaging'
import { useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { crmApi } from '../../api/crm'
import type { CrmDoc, Payment } from '../../api/crm'
import { Alert, Badge, Button, Card, CheckField, ConfirmDialog, Dialog, PageHeader, PageSpinner, PromptDialog, TextAreaField, TextField, useToast } from '../../components/ui'
import { absoluteLink, DocStateBadge, KIND_LABEL, useCrm, useCrmSettings } from '../../features/crm/bits'
import { DocumentView } from '../../features/crm/DocumentView'
import type { DocViewModel } from '../../features/crm/DocumentView'
import { emptyRow, LinesEditor, rowFromLine, rowsToLines } from '../../features/crm/LinesEditor'
import type { Row } from '../../features/crm/LinesEditor'
import { formatMoney, parseMajor } from '../../features/crm/money'
import { formatDate, formatDateTime } from '../../lib/format'
import { useActiveWorkspace } from '../../lib/workspace'

const toView = (d: CrmDoc, studio: string): DocViewModel => ({
  kind: d.kind,
  number: d.number ?? 'DRAFT',
  title: d.title,
  studio_name: studio,
  logoUrl: null,
  brand_color: null,
  client_name: d.client?.name ?? d.contact_name,
  client_address: d.client?.address ?? null,
  client_tax_id: d.client?.tax_id ?? null,
  currency: d.currency,
  lines: d.lines,
  subtotal_minor: d.subtotal_minor,
  tax_minor: d.tax_minor,
  total_minor: d.total_minor,
  body: d.body,
  issued_on: d.issued_on,
  due_on: d.due_on,
  status: d.status,
  paid_minor: d.paid_minor,
  balance_minor: d.balance_minor,
  payment_instructions: d.payment_instructions,
  voided: d.state === 'void',
})

/** One document: edit it while it is a draft, then it is frozen (void and reissue to change it). */
export default function DocDetail() {
  const { id = '' } = useParams()
  const { org, financeView } = useCrm()
  const q = useQuery({ queryKey: ['crm', org, 'doc', id], queryFn: () => crmApi.doc(org, id), enabled: !!org })
  if (q.isPending) return <PageSpinner />
  if (q.error) return <Alert>{q.error.message}</Alert>
  const d = q.data
  if (d.kind === 'invoice' && !financeView) return <Alert>Invoices need finance access.</Alert>
  return d.state === 'draft' ? <Editor key={d.id + d.created_at} doc={d} /> : <Issued doc={d} />
}

function Back({ doc }: { doc: CrmDoc }) {
  const to = doc.kind === 'quote' ? 'quotes' : doc.kind === 'contract' ? 'contracts' : 'invoices'
  return (
    <p className="text-sm">
      <Link to={`/app/crm/${to}`} className="text-brand-700 hover:underline">
        {KIND_LABEL[doc.kind]}s
      </Link>
    </p>
  )
}

function Editor({ doc }: { doc: CrmDoc }) {
  const { org } = useCrm()
  const settings = useCrmSettings().data
  const currency = doc.currency
  const qc = useQueryClient()
  const navigate = useNavigate()
  const toast = useToast()
  const vars = useQuery({ queryKey: ['crm', org, 'vars'], queryFn: () => crmApi.variables(org), enabled: !!org })
  const [title, setTitle] = useState(doc.title)
  const [due, setDue] = useState(doc.due_on ?? '')
  const [body, setBody] = useState(doc.body)
  const [rows, setRows] = useState<Row[]>(() => (doc.lines.length ? doc.lines.map((l) => rowFromLine(l, currency)) : doc.kind === 'contract' ? [] : [emptyRow()]))
  const [deleting, setDeleting] = useState(false)
  const lines = rowsToLines(rows, currency)
  const initialRows = JSON.stringify(doc.lines.length ? doc.lines.map((l) => rowFromLine(l, currency)) : doc.kind === 'contract' ? [] : [emptyRow()])
  const dirty = title !== doc.title || due !== (doc.due_on ?? '') || body !== doc.body || JSON.stringify(rows) !== initialRows
  useEffect(() => {
    if (!dirty) return
    const warn = (e: BeforeUnloadEvent) => e.preventDefault()
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [dirty])
  const refresh = () => void qc.invalidateQueries({ queryKey: ['crm', org] })
  const save = useMutation({
    mutationFn: () => crmApi.updateDoc(org, doc.id, { title: title.trim(), due_on: due || null, body, lines: lines ?? undefined }),
    onSuccess: () => {
      toast.show('Saved.', 'success')
      refresh()
    },
  })
  const issue = useMutation({
    mutationFn: async () => {
      await crmApi.updateDoc(org, doc.id, { title: title.trim(), due_on: due || null, body, lines: lines ?? undefined })
      return crmApi.issueDoc(org, doc.id)
    },
    onSuccess: () => {
      toast.show('Issued. Copy the client link from this page.', 'success')
      refresh()
    },
  })
  const remove = useMutation({
    mutationFn: () => crmApi.deleteDoc(org, doc.id),
    onSuccess: () => {
      refresh()
      navigate(`/app/crm/${doc.kind === 'quote' ? 'quotes' : doc.kind === 'contract' ? 'contracts' : 'invoices'}`, { replace: true })
    },
  })
  const needsLines = doc.kind !== 'contract'
  const ready = !!title.trim() && (needsLines ? !!lines && lines.length > 0 : rows.length === 0 || !!lines)
  const insert = (key: string) => setBody((b) => `${b}${b && !b.endsWith(' ') && !b.endsWith('\n') ? ' ' : ''}{{${key}}}`)
  const err = save.error ?? issue.error ?? remove.error
  return (
    <div className="space-y-5">
      <Back doc={doc} />
      <PageHeader
        title={`New ${KIND_LABEL[doc.kind].toLowerCase()} for ${doc.contact_name}`}
        subtitle={
          <span className="inline-flex items-center gap-2">
            <Badge>Draft</Badge>
            <span>It gets its number when you issue it. After that it cannot be changed.</span>
          </span>
        }
        actions={
          <>
            <Button variant="secondary" loading={save.isPending} disabled={!ready || !dirty} onClick={() => save.mutate()}>
              Save draft
            </Button>
            <Button loading={issue.isPending} disabled={!ready} onClick={() => issue.mutate()}>
              Issue
            </Button>
          </>
        }
      />
      {err && <Alert>{err.message}</Alert>}
      <Card className="space-y-5">
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <TextField label="Title" value={title} maxLength={160} onChange={(e) => setTitle(e.target.value)} required />
          {doc.kind !== 'contract' && <TextField label={doc.kind === 'invoice' ? 'Due date' : 'Valid until'} type="date" value={due} onChange={(e) => setDue(e.target.value)} hint={`Left empty: ${doc.kind === 'invoice' ? `${settings?.payment_terms_days ?? 14} days` : `${settings?.quote_valid_days ?? 30} days`} from the day you issue it.`} />}
        </div>
        {(needsLines || rows.length > 0) && <LinesEditor rows={rows} onChange={setRows} currency={currency} defaultTaxBp={settings?.default_tax_bp ?? 0} />}
        {!needsLines && rows.length === 0 && (
          <Button variant="secondary" size="sm" onClick={() => setRows([emptyRow()])}>
            Add prices to this contract
          </Button>
        )}
        <div>
          <TextAreaField label={doc.kind === 'contract' ? 'Agreement text' : 'Terms and notes'} rows={doc.kind === 'contract' ? 14 : 6} value={body} maxLength={8000} onChange={(e) => setBody(e.target.value)} />
          {vars.data && (
            <div className="mt-2">
              <p className="text-sm text-muted">Fill in details automatically when you issue it:</p>
              <div className="mt-1.5 flex flex-wrap gap-1.5">
                {Object.entries(vars.data).map(([k, label]) => (
                  <button key={k} type="button" title={label} className="rounded-full border border-line-strong bg-surface px-2.5 py-1 text-xs hover:bg-paper" onClick={() => insert(k)}>
                    {`{{${k}}}`}
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>
      </Card>
      <div>
        <Button variant="ghost" onClick={() => setDeleting(true)}>
          Delete this draft
        </Button>
      </div>
      <ConfirmDialog open={deleting} title="Delete this draft?" confirmLabel="Delete draft" danger busy={remove.isPending} onConfirm={() => remove.mutate()} onClose={() => setDeleting(false)}>
        Nothing was issued, so no number is used up.
      </ConfirmDialog>
    </div>
  )
}

/** 22.7: an optional password and end date for the client's link */
function LinkProtection({ doc }: { doc: CrmDoc }) {
  const { org } = useCrm()
  const qc = useQueryClient()
  const toast = useToast()
  const key = ['crm', org, 'doc-link-settings', doc.id]
  const q = useQuery({ queryKey: key, queryFn: () => crmApi.linkSettings(org, doc.id), enabled: !!org, gcTime: 0 })
  const [password, setPassword] = useState('')
  const [until, setUntil] = useState<string | null>(null)
  const date = until ?? (q.data?.expires_at ? q.data.expires_at.slice(0, 10) : '')
  const save = useMutation({
    mutationFn: (j: { password?: string; remove_password?: boolean }) => crmApi.setLinkSettings(org, doc.id, { ...j, expires_on: date || null }),
    onSuccess: (r) => {
      qc.setQueryData(key, r)
      setPassword('')
      setUntil(null)
      toast.show('Link protection saved.', 'success')
    },
  })
  if (!q.data) return q.error ? <Alert className="mt-3">{q.error.message}</Alert> : null
  return (
    <div className="mt-4 space-y-3 border-t border-line pt-4">
      <h3 className="font-medium">Protect the link</h3>
      <p className="text-sm text-muted">
        {q.data.has_password ? 'The client needs the password you set to open this page.' : 'Optional. With a password, the link alone is not enough to open the document.'} Tell the client the password yourself (not in the same message as the link).
      </p>
      <TextField label={q.data.has_password ? 'New password (leave empty to keep the current one)' : 'Password'} type="password" autoComplete="new-password" minLength={6} maxLength={128} value={password} onChange={(e) => setPassword(e.target.value)} />
      <TextField label="Link stops working after (optional)" type="date" value={date} onChange={(e) => setUntil(e.target.value)} />
      {save.error && <Alert>{save.error.message}</Alert>}
      <div className="flex flex-wrap gap-2">
        <Button size="sm" loading={save.isPending} disabled={password.length > 0 && password.length < 6} onClick={() => save.mutate(password ? { password } : {})}>
          Save
        </Button>
        {q.data.has_password && (
          <Button size="sm" variant="secondary" disabled={save.isPending} onClick={() => save.mutate({ remove_password: true })}>
            Remove password
          </Button>
        )}
      </div>
    </div>
  )
}

function ClientLink({ doc, mayWrite }: { doc: CrmDoc; mayWrite: boolean }) {
  const { org } = useCrm()
  const qc = useQueryClient()
  const toast = useToast()
  const link = useQuery({ queryKey: ['crm', org, 'doc-link', doc.id], queryFn: () => crmApi.docLink(org, doc.id), enabled: !!org && doc.state === 'issued', gcTime: 0 })
  const [replacing, setReplacing] = useState(false)
  const replace = useMutation({
    mutationFn: () => crmApi.replaceDocLink(org, doc.id),
    onSuccess: (r) => {
      qc.setQueryData(['crm', org, 'doc-link', doc.id], r)
      setReplacing(false)
      toast.show('New link made. The old one no longer opens.', 'success')
    },
  })
  const sent = useMutation({ mutationFn: () => crmApi.markSent(org, doc.id), onSuccess: () => void qc.invalidateQueries({ queryKey: ['crm', org] }) })
  const deliver = useMutation({
    mutationFn: (channel: SendChannel) => messagingApi.sendDoc(org, doc.id, channel),
    onSuccess: (r) => {
      toast.show(r.message, r.result === 'queued' ? 'success' : 'error')
      void qc.invalidateQueries({ queryKey: ['crm', org] })
    },
    onError: (e) => toast.show(e.message, 'error'),
  })
  const url = link.data ? absoluteLink(link.data.path) : ''
  const copy = async (text: string, done: string) => {
    try {
      await navigator.clipboard.writeText(text)
      toast.show(done, 'success')
    } catch {
      toast.show('Could not copy. Select the link and copy it by hand.', 'error')
    }
  }
  const message = `Hello ${doc.contact_name.split(' ')[0]}, here is your ${KIND_LABEL[doc.kind].toLowerCase()} ${doc.number}: ${url}`
  return (
    <Card>
      <h2 className="font-display text-lg font-semibold">Send to the client</h2>
      <p className="mt-1 text-sm text-muted">Send the private link to the client from here, or copy it and send it yourself. Anyone with the link can open this document, so share it only with the client.</p>
      {link.error && <Alert className="mt-3">{link.error.message}</Alert>}
      {link.data && (
        <>
          <label className="mt-3 block text-sm">
            <span className="mb-1 block font-medium">Client link</span>
            <input readOnly className="h-10 w-full rounded-lg border border-line-strong bg-paper px-3 text-sm" value={url} onFocus={(e) => e.currentTarget.select()} />
          </label>
          <div className="mt-3 flex flex-wrap gap-2">
            <Button size="sm" onClick={() => void copy(url, 'Link copied.')}>
              Copy link
            </Button>
            <Button size="sm" variant="secondary" onClick={() => void copy(message, 'Message copied. Paste it into WhatsApp or e-mail.')}>
              Copy message
            </Button>
            <Button size="sm" variant="secondary" onClick={() => setReplacing(true)}>
              Replace link
            </Button>
          </div>
          <div className="mt-2 flex flex-wrap gap-2">
            {(['email', 'sms', 'whatsapp'] as const).map((channel) => (
              <Button key={channel} size="sm" variant="ghost" disabled={deliver.isPending} onClick={() => deliver.mutate(channel)}>
                Send by {channel === 'email' ? 'e-mail' : channel === 'sms' ? 'SMS' : 'WhatsApp'}
              </Button>
            ))}
          </div>
        </>
      )}
      <dl className="mt-4 space-y-1 text-sm">
        <div className="flex justify-between gap-3">
          <dt className="text-muted">Passed on</dt>
          <dd>{doc.sent_at ? formatDateTime(doc.sent_at) : <button type="button" className="text-brand-700 hover:underline" onClick={() => sent.mutate()}>Mark as sent</button>}</dd>
        </div>
        <div className="flex justify-between gap-3">
          <dt className="text-muted">Opened by the client</dt>
          <dd>{doc.viewed_at ? formatDateTime(doc.viewed_at) : 'Not yet'}</dd>
        </div>
      </dl>
      {mayWrite && <LinkProtection doc={doc} />}
      <ConfirmDialog open={replacing} title="Replace the client link?" confirmLabel="Replace link" busy={replace.isPending} error={replace.error?.message} onConfirm={() => replace.mutate()} onClose={() => setReplacing(false)}>
        The link you sent stops working straight away. You will need to send the client the new one.
      </ConfirmDialog>
    </Card>
  )
}

function Decision({ doc }: { doc: CrmDoc }) {
  if (doc.kind === 'invoice') return null
  const label = doc.decision === 'accepted' ? 'Accepted' : doc.decision === 'declined' ? 'Declined' : doc.decision === 'agreed' ? 'Agreed' : null
  return (
    <Card>
      <h2 className="font-display text-lg font-semibold">Client’s answer</h2>
      {label ? (
        <div className="mt-2 space-y-1 text-[15px]">
          <p>
            <span className="font-medium">{label}</span> on {formatDateTime(doc.decided_at)}
            {doc.decided_name ? ` by typing the name “${doc.decided_name}”` : ''}
          </p>
          {doc.decision_note && <p className="whitespace-pre-wrap text-muted">“{doc.decision_note}”</p>}
          {doc.kind === 'contract' && <p className="text-sm text-muted">A typed name and a time stamp, tied to the exact text above. It is not a certified electronic signature.</p>}
        </div>
      ) : (
        <p className="mt-2 text-[15px] text-muted">{doc.expired ? 'This quotation has expired without an answer.' : doc.kind === 'quote' ? 'Waiting for the client to accept or decline.' : 'Waiting for the client to agree.'}</p>
      )}
    </Card>
  )
}

/** 22.4: send back money a client paid online, through the studio's own payment account. */
function RefundDialog({ payment, currency, onClose, onDone }: { payment: Payment | null; currency: string; onClose: () => void; onDone: () => void }) {
  const { org } = useCrm()
  const toast = useToast()
  const [amount, setAmount] = useState('')
  const [reason, setReason] = useState('')
  const minor = amount.trim() ? parseMajor(amount, currency) : undefined
  const refund = useMutation({
    mutationFn: () => crmApi.refundPayment(org, payment!.id, { reason: reason.trim(), ...(minor ? { amount_minor: minor } : {}) }),
    onSuccess: (r) => {
      const text = r.state === 'processed' ? 'Money returned.' : r.state === 'failed' ? 'The payment service refused the refund.' : 'Refund asked for. It shows here once confirmed.'
      toast.show(text, r.state === 'failed' ? 'error' : 'success')
      setAmount('')
      setReason('')
      onDone()
      onClose()
    },
  })
  return (
    <Dialog
      open={!!payment}
      onClose={onClose}
      title="Refund the client"
      size="sm"
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button loading={refund.isPending} disabled={reason.trim().length < 3 || minor === null || minor === 0} onClick={() => refund.mutate()}>Send the refund</Button>
        </>
      }
    >
      <div className="space-y-3">
        <p className="text-sm text-muted">The money goes back the way the client paid. This cannot be undone.</p>
        <TextField label={`Amount (${currency})`} hint="Leave empty for all that is left." inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} error={minor === null ? 'Enter an amount such as 5000 or 5000.50' : null} />
        <TextField label="Reason" value={reason} maxLength={200} onChange={(e) => setReason(e.target.value)} />
        {refund.error && <Alert>{refund.error.message}</Alert>}
      </div>
    </Dialog>
  )
}

function Payments({ doc }: { doc: CrmDoc }) {
  const { org, financeManage } = useCrm()
  const currency = doc.currency
  const qc = useQueryClient()
  const list = useQuery({ queryKey: ['crm', org, 'payments', doc.id], queryFn: () => crmApi.invoicePayments(org, doc.id), enabled: !!org })
  const [amount, setAmount] = useState('')
  const [method, setMethod] = useState('bank')
  const [on, setOn] = useState('')
  const [ref, setRef] = useState('')
  const [refund, setRefund] = useState(false)
  const [over, setOver] = useState(false)
  const minor = parseMajor(amount, currency)
  const refresh = () => void qc.invalidateQueries({ queryKey: ['crm', org] })
  const add = useMutation({
    mutationFn: () => crmApi.recordPayment(org, doc.id, { amount_minor: refund ? -Math.abs(minor ?? 0) : Math.abs(minor ?? 0), method, received_on: on || null, reference: ref.trim() || null, allow_overpay: over }),
    onSuccess: () => {
      setAmount('')
      setRef('')
      setOver(false)
      refresh()
    },
  })
  const del = useMutation({ mutationFn: (pid: string) => crmApi.deletePayment(org, pid), onSuccess: refresh })
  const [returning, setReturning] = useState<Payment | null>(null)
  const active = doc.state === 'issued'
  return (
    <Card>
      <h2 className="font-display text-lg font-semibold">Payments</h2>
      <p className="mt-1 text-sm text-muted">Payments made online appear by themselves. Others you record by hand, which moves no money.</p>
      {list.data?.length === 0 && <p className="mt-3 text-[15px] text-muted">No payments yet.</p>}
      <ul role="list" className="mt-3 divide-y divide-line">
        {list.data?.map((p) => (
          <li key={p.id} className="flex items-center justify-between gap-3 py-2.5">
            <div>
              <p className="font-medium tabular-nums">
                {p.amount_minor < 0 ? 'Refund ' : ''}
                {formatMoney(Math.abs(p.amount_minor), currency)}
              </p>
              <p className="text-sm text-muted">
                {formatDate(p.received_on)} · {p.method}
                {p.reference ? ` · ${p.reference}` : ''}
              </p>
            </div>
            {financeManage && active && p.method !== 'online' && (
              <Button size="sm" variant="ghost" onClick={() => del.mutate(p.id)}>
                Remove entry
              </Button>
            )}
            {financeManage && p.method === 'online' && p.amount_minor > 0 && (
              <Button size="sm" variant="ghost" onClick={() => setReturning(p)}>
                Refund
              </Button>
            )}
          </li>
        ))}
      </ul>
      {financeManage && active && (
        <form
          className="mt-4 grid gap-3 sm:grid-cols-2"
          onSubmit={(e) => {
            e.preventDefault()
            if (minor) add.mutate()
          }}
        >
          <TextField label={`Amount (${currency})`} inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} error={amount && minor === null ? 'Enter an amount such as 5000 or 5000.50' : null} />
          <label className="text-sm">
            <span className="mb-1.5 block font-medium">Method</span>
            <select className="select-control h-11 w-full rounded-lg border border-line-strong bg-surface py-2 pl-3 pr-9" value={method} onChange={(e) => setMethod(e.target.value)}>
              {['bank', 'upi', 'cash', 'card', 'cheque', 'other'].map((m) => (
                <option key={m} value={m}>
                  {m === 'upi' ? 'UPI' : m[0].toUpperCase() + m.slice(1)}
                </option>
              ))}
            </select>
          </label>
          <TextField label="Date received" type="date" value={on} onChange={(e) => setOn(e.target.value)} hint="Left empty: today" />
          <TextField label="Reference (optional)" value={ref} maxLength={100} onChange={(e) => setRef(e.target.value)} />
          <CheckField label="This is a refund" hint="Money paid back to the client" checked={refund} onChange={(e) => setRefund(e.target.checked)} />
          {add.error?.message.includes('more than') && <CheckField label="Record it anyway" hint="It is more than the balance (an advance or a tip)" checked={over} onChange={(e) => setOver(e.target.checked)} />}
          <div className="sm:col-span-2">
            {(add.error || del.error) && <Alert className="mb-3">{add.error?.message ?? del.error?.message}</Alert>}
            <Button type="submit" loading={add.isPending} disabled={!minor}>
              {refund ? 'Record refund' : 'Record payment'}
            </Button>
          </div>
        </form>
      )}
      <RefundDialog payment={returning} currency={currency} onClose={() => setReturning(null)} onDone={refresh} />
    </Card>
  )
}

function Issued({ doc }: { doc: CrmDoc }) {
  const { org, canManage, financeManage } = useCrm()
  const qc = useQueryClient()
  const navigate = useNavigate()
  const studio = useActiveWorkspace().active?.org_name ?? ''
  const [voiding, setVoiding] = useState(false)
  const refresh = () => void qc.invalidateQueries({ queryKey: ['crm', org] })
  const toInvoice = useMutation({
    mutationFn: () => crmApi.toInvoice(org, doc.id),
    onSuccess: (d) => {
      refresh()
      navigate(`/app/crm/docs/${d.id}`)
    },
  })
  const toJob = useMutation({
    mutationFn: () => crmApi.quoteToJob(org, doc.id),
    onSuccess: (r) => {
      refresh()
      navigate(`/app/crm/jobs/${r.job_id}`)
    },
  })
  const voidIt = useMutation({
    mutationFn: (reason: string) => crmApi.voidDoc(org, doc.id, reason),
    onSuccess: () => {
      setVoiding(false)
      refresh()
    },
  })
  const mayWrite = doc.kind === 'invoice' ? financeManage : canManage
  return (
    <div className="space-y-5">
      <Back doc={doc} />
      <PageHeader
        title={`${KIND_LABEL[doc.kind]} ${doc.number}`}
        subtitle={
          <span className="inline-flex flex-wrap items-center gap-2">
            <DocStateBadge d={doc} />
            <Link className="text-brand-700 hover:underline" to={`/app/crm/contacts/${doc.contact_id}`}>
              {doc.contact_name}
            </Link>
            {doc.job_id && (
              <Link className="text-brand-700 hover:underline" to={`/app/crm/jobs/${doc.job_id}`}>
                · Job
              </Link>
            )}
            <span>· {formatMoney(doc.total_minor, doc.currency)}</span>
          </span>
        }
        actions={
          <>
            <a className="inline-flex h-10 items-center rounded-lg border border-line-strong px-4 text-[15px] font-medium hover:bg-paper" href={crmApi.docPdfUrl(org, doc.id)} download>
              Download PDF
            </a>
            <Button variant="secondary" onClick={() => window.print()}>
              Print
            </Button>
            {mayWrite && doc.state === 'issued' && (
              <Button variant="secondary" onClick={() => setVoiding(true)}>
                Void
              </Button>
            )}
          </>
        }
      />
      {(toInvoice.error || toJob.error) && <Alert>{toInvoice.error?.message ?? toJob.error?.message}</Alert>}
      {doc.state === 'void' && (
        <Alert tone="warn">
          Voided {formatDateTime(doc.voided_at)}: {doc.void_reason}. Its number is not reused and the client’s link no longer opens.
        </Alert>
      )}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-[2fr_1fr]">
        <div className="crm-print-area">
          <DocumentView doc={toView(doc, studio)} />
        </div>
        <div className="no-print space-y-5">
          {doc.state === 'issued' && <ClientLink doc={doc} mayWrite={mayWrite} />}
          <Decision doc={doc} />
          {doc.kind === 'quote' && doc.decision === 'accepted' && doc.state === 'issued' && (
            <Card>
              <h2 className="font-display text-lg font-semibold">Next steps</h2>
              <div className="mt-3 flex flex-col gap-2">
                {!doc.job_id && canManage && (
                  <Button loading={toJob.isPending} onClick={() => toJob.mutate()}>
                    Book it as a job
                  </Button>
                )}
                {financeManage && (
                  <Button variant="secondary" loading={toInvoice.isPending} onClick={() => toInvoice.mutate()}>
                    Make an invoice from it
                  </Button>
                )}
              </div>
            </Card>
          )}
          {doc.kind === 'invoice' && <Payments doc={doc} />}
        </div>
      </div>
      <PromptDialog open={voiding} title={`Void ${KIND_LABEL[doc.kind].toLowerCase()} ${doc.number}`} label="Why is it being voided?" confirmLabel="Void it" busy={voidIt.isPending} error={voidIt.error?.message} onSubmit={(r) => voidIt.mutate(r)} onClose={() => setVoiding(false)} />
    </div>
  )
}
