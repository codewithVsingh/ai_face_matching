import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { crmApi } from '../../api/crm'
import type { CrmSettings as Settings, EnquirySettings } from '../../api/crm'
import { Alert, Button, Card, CheckField, ConfirmDialog, PageHeader, PageSpinner, TextAreaField, TextField, useToast } from '../../components/ui'
import { absoluteLink, useCrm } from '../../features/crm/bits'
import { OnlinePayments } from '../../features/crm/OnlinePayments'
import { bpToPercent, percentToBp } from '../../features/crm/money'

const selectClass = 'select-control h-11 w-full rounded-lg border border-line-strong bg-surface py-2 pl-3 pr-9 text-[15px]'

function Numbering({ s, onChange }: { s: Settings; onChange: (p: Partial<Settings>) => void }) {
  const rows = [
    { key: 'quote', label: 'Quotations', prefix: s.quote_prefix, next: s.next_quote },
    { key: 'contract', label: 'Contracts', prefix: s.contract_prefix, next: s.next_contract },
    { key: 'invoice', label: 'Invoices', prefix: s.invoice_prefix, next: s.next_invoice },
  ] as const
  return (
    <div className="space-y-3">
      {rows.map((r) => (
        <div key={r.key} className="grid grid-cols-1 gap-3 sm:grid-cols-[8rem_1fr_1fr] sm:items-end">
          <p className="text-[15px] font-medium sm:pb-3">{r.label}</p>
          <TextField label="Starts with" value={r.prefix} maxLength={12} onChange={(e) => onChange({ [`${r.key}_prefix`]: e.target.value } as Partial<Settings>)} />
          <TextField label="Next number" type="number" min={r.next} value={r.next} hint="It can only go forward." onChange={(e) => onChange({ [`next_${r.key}`]: Number(e.target.value) } as Partial<Settings>)} />
        </div>
      ))}
    </div>
  )
}

function Business({ initial }: { initial: Settings }) {
  const { org, financeManage } = useCrm()
  const qc = useQueryClient()
  const toast = useToast()
  const [s, setS] = useState(initial)
  const [tax, setTax] = useState(bpToPercent(initial.default_tax_bp))
  const taxBp = percentToBp(tax)
  const save = useMutation({
    mutationFn: () =>
      crmApi.saveSettings(org, {
        currency: s.currency,
        default_tax_bp: taxBp ?? 0,
        payment_terms_days: s.payment_terms_days,
        quote_valid_days: s.quote_valid_days,
        quote_prefix: s.quote_prefix,
        contract_prefix: s.contract_prefix,
        invoice_prefix: s.invoice_prefix,
        next_quote: s.next_quote,
        next_contract: s.next_contract,
        next_invoice: s.next_invoice,
        payment_instructions: s.payment_instructions,
        invoice_terms: s.invoice_terms,
      }),
    onSuccess: (r) => {
      qc.setQueryData(['crm', org, 'settings'], r)
      setS(r)
      toast.show('Settings saved.', 'success')
    },
  })
  const off = !financeManage
  return (
    <form
      className="space-y-5"
      onSubmit={(e) => {
        e.preventDefault()
        if (taxBp !== null) save.mutate()
      }}
    >
      <Card>
        <h2 className="font-display text-lg font-semibold">Money</h2>
        <div className="mt-3 grid gap-4 sm:grid-cols-2">
          <label className="text-sm">
            <span className="mb-1.5 block font-medium">Currency</span>
            <select className={selectClass} value={s.currency} disabled={off || s.currency_locked} onChange={(e) => setS({ ...s, currency: e.target.value })}>
              {s.currencies.map((c) => (
                <option key={c.code} value={c.code}>
                  {c.code}
                </option>
              ))}
            </select>
            <span className="mt-1.5 block text-sm text-muted">{s.currency_locked ? 'Locked, because documents or expenses already use it. Amounts are not converted.' : 'One currency for the whole studio. It locks when you issue the first document.'}</span>
          </label>
          <TextField label="Default tax (%)" inputMode="decimal" value={tax} disabled={off} error={taxBp === null ? 'Enter a number from 0 to 100.' : null} hint="Filled in on new lines; you can change it on each line." onChange={(e) => setTax(e.target.value)} />
          <TextField label="Invoice due after (days)" type="number" min={0} max={365} value={s.payment_terms_days} disabled={off} onChange={(e) => setS({ ...s, payment_terms_days: Number(e.target.value) })} />
          <TextField label="Quotation valid for (days)" type="number" min={1} max={365} value={s.quote_valid_days} disabled={off} onChange={(e) => setS({ ...s, quote_valid_days: Number(e.target.value) })} />
        </div>
      </Card>
      <Card>
        <h2 className="font-display text-lg font-semibold">Document numbers</h2>
        <p className="mb-3 mt-1 text-sm text-muted">Numbers are given when you issue a document, one after another. Numbers already used are never reused.</p>
        <fieldset disabled={off}>
          <Numbering s={s} onChange={(p) => setS({ ...s, ...p })} />
        </fieldset>
      </Card>
      <Card>
        <h2 className="font-display text-lg font-semibold">Wording on invoices</h2>
        <div className="mt-3 space-y-4">
          <TextAreaField label="How to pay" rows={4} value={s.payment_instructions} disabled={off} maxLength={1000} hint="Bank details or UPI id, as you want them printed. Nothing is collected online." onChange={(e) => setS({ ...s, payment_instructions: e.target.value })} />
          <TextAreaField label="Invoice terms" rows={4} value={s.invoice_terms} disabled={off} maxLength={2000} onChange={(e) => setS({ ...s, invoice_terms: e.target.value })} />
        </div>
        <p className="mt-3 text-sm text-muted">These documents are records you keep and share. They do not claim to meet any tax or invoicing rule: have them checked by your accountant.</p>
      </Card>
      {save.error && <Alert>{save.error.message}</Alert>}
      {off ? <p className="text-sm text-muted">You can see these settings. Changing them needs the finance permission.</p> : <Button type="submit" loading={save.isPending} disabled={taxBp === null}>Save settings</Button>}
    </form>
  )
}

function EnquiryForm({ e }: { e: EnquirySettings }) {
  const { org, canManage } = useCrm()
  const qc = useQueryClient()
  const toast = useToast()
  const [enabled, setEnabled] = useState(e.enabled)
  const [notice, setNotice] = useState(e.notice)
  const [replacing, setReplacing] = useState(false)
  const done = (r: EnquirySettings, msg: string) => {
    qc.setQueryData(['crm', org, 'enquiry'], r)
    toast.show(msg, 'success')
  }
  const save = useMutation({ mutationFn: () => crmApi.saveEnquiry(org, { enabled, notice }), onSuccess: (r) => done(r, 'Enquiry form saved.') })
  const replace = useMutation({
    mutationFn: () => crmApi.replaceEnquiry(org),
    onSuccess: (r) => {
      setReplacing(false)
      done(r, 'New link made. The old one no longer opens.')
    },
  })
  const url = e.path ? absoluteLink(e.path) : ''
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(url)
      toast.show('Link copied.', 'success')
    } catch {
      toast.show('Could not copy. Select the link and copy it by hand.', 'error')
    }
  }
  return (
    <Card>
      <h2 className="font-display text-lg font-semibold">Enquiry form</h2>
      <p className="mt-1 text-sm text-muted">One private page where people can ask about a booking. Each enquiry becomes a lead tagged “Enquiry form”. Put the link on your bio, website or in a message.</p>
      <div className="mt-4 space-y-4">
        <CheckField label="Accept enquiries through the form" checked={enabled} disabled={!canManage} onChange={(ev) => setEnabled(ev.target.checked)} />
        <TextAreaField label="Notice shown above the Send button" rows={4} maxLength={600} value={notice} disabled={!canManage} hint={`Version ${e.notice_version}. Saving a changed notice starts a new version; each enquiry records the version it was sent under.`} onChange={(ev) => setNotice(ev.target.value)} />
        {canManage && (
          <Button loading={save.isPending} onClick={() => save.mutate()}>
            Save enquiry form
          </Button>
        )}
        {save.error && <Alert>{save.error.message}</Alert>}
        {url && (
          <label className="block text-sm">
            <span className="mb-1 block font-medium">Private link</span>
            <input readOnly className="h-10 w-full rounded-lg border border-line-strong bg-paper px-3 text-sm" value={url} onFocus={(ev) => ev.currentTarget.select()} />
          </label>
        )}
        {canManage && url && (
          <div className="flex flex-wrap gap-2">
            <Button size="sm" variant="secondary" onClick={() => void copy()}>
              Copy link
            </Button>
            <Button size="sm" variant="secondary" onClick={() => setReplacing(true)}>
              Replace link
            </Button>
          </div>
        )}
        {!enabled && <p className="text-sm text-muted">The form is switched off: the link shows a “not working” page until you switch it on.</p>}
      </div>
      <ConfirmDialog open={replacing} title="Replace the enquiry link?" confirmLabel="Replace link" busy={replace.isPending} error={replace.error?.message} onConfirm={() => replace.mutate()} onClose={() => setReplacing(false)}>
        The link you have already shared stops working. Update it everywhere you posted it.
      </ConfirmDialog>
    </Card>
  )
}

export default function CrmSettings() {
  const { org } = useCrm()
  const settings = useQuery({ queryKey: ['crm', org, 'settings'], queryFn: () => crmApi.settings(org), enabled: !!org })
  const enquiry = useQuery({ queryKey: ['crm', org, 'enquiry'], queryFn: () => crmApi.enquiry(org), enabled: !!org })
  return (
    <div className="space-y-5">
      <PageHeader title="CRM settings" subtitle="Currency, numbering, wording and the public enquiry form." />
      {(settings.isPending || enquiry.isPending) && <PageSpinner />}
      {settings.error && <Alert>{settings.error.message}</Alert>}
      {enquiry.error && <Alert>{enquiry.error.message}</Alert>}
      {enquiry.data && <EnquiryForm e={enquiry.data} />}
      {settings.data && <Business initial={settings.data} />}
      <OnlinePayments />
    </div>
  )
}
