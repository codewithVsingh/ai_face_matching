import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { adminApi } from '../../api/billing'
import type {
  AdminInvoiceRow,
  AdminPlan,
  CycleKey,
  OfflinePaymentChannel,
  RecordPaymentBody,
} from '../../api/billing'
import { Alert, Button, Dialog, SelectField, TextAreaField, TextField, useToast } from '../../components/ui'
import { CYCLE_LABEL } from '../../features/billing/billingModel'
import { rupees } from '../../lib/plan'
import { SegmentedTabs } from './AdminShared'

const CYCLES: CycleKey[] = ['monthly', 'quarterly', 'half_yearly', 'annual']

const PASS_OPTIONS = [
  { sku: 'single', label: 'Single Event Pass (3,000 photos)', pricePaise: 29900 },
  { sku: 'pack5', label: '5 Event Passes (3,000 each)', pricePaise: 124900 },
  { sku: 'pack15', label: '15 Event Passes (3,000 each)', pricePaise: 299900 },
  { sku: 'pack40', label: '40 Event Passes (3,000 each)', pricePaise: 699900 },
  { sku: 'plus', label: 'Event Pass Plus (10,000 photos)', pricePaise: 69900 },
]

const CHANNELS: { value: OfflinePaymentChannel; label: string }[] = [
  { value: 'upi', label: 'UPI' },
  { value: 'bank', label: 'Bank transfer' },
  { value: 'cash', label: 'Cash' },
  { value: 'cheque', label: 'Cheque' },
  { value: 'card', label: 'Card / POS' },
  { value: 'other', label: 'Other' },
]

const REF_LABEL: Record<OfflinePaymentChannel, string> = {
  upi: 'UPI transaction ID / UTR',
  bank: 'Bank UTR / NEFT / IMPS reference',
  cash: 'Cash receipt number',
  cheque: 'Cheque deposit / slip reference',
  card: 'Card RRN / Auth code',
  other: 'Payment reference',
}

function todayIso(): string {
  const d = new Date()
  const y = d.getFullYear()
  const m = String(d.getMonth() + 1).padStart(2, '0')
  const day = String(d.getDate()).padStart(2, '0')
  return `${y}-${m}-${day}`
}

export function CollectPaymentDialog({
  open,
  onClose,
  fixedOrgId,
  fixedOrgName,
  settleInvoice,
  onDone,
}: {
  open: boolean
  onClose: () => void
  fixedOrgId?: string
  fixedOrgName?: string
  settleInvoice?: Pick<AdminInvoiceRow, 'id' | 'org_id' | 'org_name' | 'total_paise' | 'description' | 'number'> | null
  onDone?: () => void
}) {
  const qc = useQueryClient()
  const toast = useToast()
  const isSettle = !!settleInvoice

  const plans = useQuery({ queryKey: ['admin', 'plans'], queryFn: adminApi.plans, enabled: open && !isSettle })
  const orgs = useQuery({
    queryKey: ['admin', 'workspaces', 'picker'],
    queryFn: () => adminApi.workspaces('', 0, { limit: 100 }),
    enabled: open && !isSettle && !fixedOrgId,
  })
  const settings = useQuery({ queryKey: ['admin', 'settings'], queryFn: adminApi.settings, enabled: open })

  const [orgId, setOrgId] = useState(fixedOrgId ?? '')
  const [kind, setKind] = useState<'subscription' | 'pass' | 'addon' | 'manual'>('subscription')
  const [buyPlan, setBuyPlan] = useState('lens')
  const [buyCycle, setBuyCycle] = useState<CycleKey>('annual')
  const [sku, setSku] = useState('single')
  const [addon, setAddon] = useState<'frames' | 'seats'>('frames')
  const [qty, setQty] = useState(1)
  const [manualDesc, setManualDesc] = useState('')
  const [manualQty, setManualQty] = useState(1)
  const [manualUnitRupees, setManualUnitRupees] = useState('')
  const [collectNow, setCollectNow] = useState(true)

  const [channel, setChannel] = useState<OfflinePaymentChannel>('upi')
  const [reference, setReference] = useState('')
  const [receivedOn, setReceivedOn] = useState(todayIso)
  const [payerName, setPayerName] = useState('')
  const [payerContact, setPayerContact] = useState('')

  // Bank
  const [bankName, setBankName] = useState('')
  const [transferMode, setTransferMode] = useState<'IMPS' | 'NEFT' | 'RTGS' | 'SWIFT' | 'Wire'>('NEFT')
  const [accountLast4, setAccountLast4] = useState('')

  // UPI
  const [upiId, setUpiId] = useState('')
  const [upiApp, setUpiApp] = useState('GPay')

  // Cheque
  const [chequeNumber, setChequeNumber] = useState('')
  const [chequeDate, setChequeDate] = useState('')
  const [branch, setBranch] = useState('')

  // Card
  const [cardNetwork, setCardNetwork] = useState('Visa')
  const [cardLast4, setCardLast4] = useState('')

  // Other
  const [customMethod, setCustomMethod] = useState('')

  const [notes, setNotes] = useState('')
  const [reason, setReason] = useState('')

  useEffect(() => {
    if (!open) return
    setOrgId(fixedOrgId ?? '')
    setKind('subscription')
    setBuyPlan('lens')
    setBuyCycle('annual')
    setSku('single')
    setAddon('frames')
    setQty(1)
    setManualDesc('')
    setManualQty(1)
    setManualUnitRupees('')
    setCollectNow(true)
    setChannel('upi')
    setReference('')
    setReceivedOn(todayIso())
    setPayerName('')
    setPayerContact('')
    setBankName('')
    setTransferMode('NEFT')
    setAccountLast4('')
    setUpiId('')
    setUpiApp('GPay')
    setChequeNumber('')
    setChequeDate('')
    setBranch('')
    setCardNetwork('Visa')
    setCardLast4('')
    setCustomMethod('')
    setNotes('')
    setReason('')
  }, [open, fixedOrgId, settleInvoice])

  useEffect(() => {
    if (!fixedOrgId && !orgId && orgs.data?.items.length) {
      setOrgId(orgs.data.items[0].id)
    }
  }, [fixedOrgId, orgId, orgs.data])

  const buyablePlans = (plans.data ?? []).filter((p: AdminPlan) => p.kind === 'paid' && p.active)
  const activePlan = buyablePlans.find((p) => p.key === buyPlan) ?? buyablePlans[0]
  const gstPct = (settings.data as { gst_percent?: number } | undefined)?.gst_percent ?? 18

  let previewSubtotalPaise: number | null = null
  if (!isSettle) {
    if (kind === 'subscription' && activePlan?.prices?.[buyCycle] != null) {
      previewSubtotalPaise = activePlan.prices[buyCycle]!
    } else if (kind === 'pass') {
      previewSubtotalPaise = PASS_OPTIONS.find((s) => s.sku === sku)?.pricePaise ?? null
    } else if (kind === 'manual' && Number(manualUnitRupees) > 0) {
      previewSubtotalPaise = Math.round(Number(manualUnitRupees) * 100) * Math.max(1, manualQty)
    }
  }
  const previewTotalPaise =
    previewSubtotalPaise != null ? previewSubtotalPaise + Math.round((previewSubtotalPaise * gstPct) / 100) : null

  const mutate = useMutation({
    mutationFn: async () => {
      const meta = {
        channel,
        reference: reference.trim(),
        received_on: receivedOn || undefined,
        payer_name: payerName.trim() || undefined,
        payer_contact: payerContact.trim() || undefined,
        ...(channel === 'bank'
          ? {
              bank_name: bankName.trim() || undefined,
              transfer_mode: transferMode,
              account_last4: accountLast4.trim() || undefined,
            }
          : {}),
        ...(channel === 'upi'
          ? {
              upi_id: upiId.trim() || undefined,
              upi_app: upiApp || undefined,
              bank_name: bankName.trim() || undefined,
            }
          : {}),
        ...(channel === 'cheque'
          ? {
              cheque_number: chequeNumber.trim() || undefined,
              cheque_date: chequeDate || undefined,
              bank_name: bankName.trim() || undefined,
              branch: branch.trim() || undefined,
            }
          : {}),
        ...(channel === 'card'
          ? {
              card_network: cardNetwork || undefined,
              card_last4: cardLast4.trim() || undefined,
            }
          : {}),
        ...(channel === 'other'
          ? {
              custom_method: customMethod.trim() || undefined,
            }
          : {}),
        notes: notes.trim() || undefined,
        reason: reason.trim(),
      }

      if (settleInvoice) {
        return adminApi.markPaid(settleInvoice.id, { ...meta, reference: reference.trim() })
      }

      const targetOrg = fixedOrgId || orgId
      if (!targetOrg) throw new Error('Choose a workspace')

      let body: RecordPaymentBody
      if (kind === 'subscription') {
        body = { kind: 'subscription', plan: buyPlan, cycle: buyCycle, collect_now: collectNow, ...meta }
      } else if (kind === 'addon') {
        body = { kind: 'addon', addon, qty, collect_now: collectNow, ...meta }
      } else if (kind === 'pass') {
        body = { kind: 'pass', sku, collect_now: collectNow, ...meta }
      } else {
        body = {
          kind: 'manual',
          lines: [
            {
              description: manualDesc.trim(),
              quantity: Math.max(1, manualQty),
              unit_paise: Math.round(Number(manualUnitRupees) * 100),
            },
          ],
          collect_now: collectNow,
          ...meta,
        }
      }
      return adminApi.recordPayment(targetOrg, body)
    },
    onSuccess: (inv) => {
      toast.show(
        inv.state === 'paid'
          ? `Payment recorded. Invoice ${inv.number ?? ''} issued.`
          : 'Open order created and awaiting payment.',
        'success',
      )
      void qc.invalidateQueries({ queryKey: ['admin'] })
      onDone?.()
      onClose()
    },
  })

  const needsPaymentFields = isSettle || collectNow
  const validPurchase =
    isSettle ||
    (!!(fixedOrgId || orgId) &&
      (kind !== 'manual' || (manualDesc.trim().length >= 2 && Number(manualUnitRupees) >= 1 && manualQty >= 1)))
  const validPayment =
    !needsPaymentFields ||
    (reference.trim().length >= 2 &&
      (channel !== 'bank' || !accountLast4.trim() || /^\d{4}$/.test(accountLast4.trim())) &&
      (channel !== 'card' || !cardLast4.trim() || /^\d{4}$/.test(cardLast4.trim())))
  const canSubmit = validPurchase && validPayment && reason.trim().length >= 3

  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={isSettle ? 'Collect payment for open order' : 'Collect offline payment / issue invoice'}
      size="lg"
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button loading={mutate.isPending} disabled={!canSubmit} onClick={() => mutate.mutate()}>
            {isSettle ? 'Mark paid & issue invoice' : collectNow ? 'Record payment & issue invoice' : 'Create open order'}
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        {isSettle ? (
          <div className="rounded-xl border border-line bg-[#fcfdff] p-3.5 text-sm">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <p className="font-medium text-ink">{settleInvoice.org_name ?? 'Workspace'}</p>
                <p className="text-xs text-muted">{settleInvoice.description ?? 'Open order'}</p>
              </div>
              <strong className="text-base tabular-nums">{rupees(settleInvoice.total_paise)}</strong>
            </div>
          </div>
        ) : (
          <div className="space-y-3 rounded-xl border border-line bg-[#fcfdff] p-3.5">
            {fixedOrgId ? (
              <div className="text-sm">
                <span className="text-xs font-medium uppercase tracking-wide text-muted">Workspace</span>
                <p className="font-medium text-ink">{fixedOrgName ?? fixedOrgId}</p>
              </div>
            ) : (
              <SelectField label="Workspace" value={orgId} onChange={(e) => setOrgId(e.target.value)}>
                {(orgs.data?.items ?? []).map((w) => (
                  <option key={w.id} value={w.id}>
                    {w.name} {w.owners[0] ? `(${w.owners[0].email})` : ''}
                  </option>
                ))}
              </SelectField>
            )}

            <div>
              <span className="mb-1.5 block text-xs font-medium text-muted">What is being billed</span>
              <SegmentedTabs
                label="Charge type"
                value={kind}
                options={[
                  { value: 'subscription', label: 'Plan' },
                  { value: 'pass', label: 'Event pass' },
                  { value: 'addon', label: 'Add-on' },
                  { value: 'manual', label: 'Custom charge' },
                ]}
                onChange={setKind}
              />
            </div>

            {kind === 'subscription' && (
              <div className="grid gap-3 sm:grid-cols-2">
                <SelectField label="Plan" value={buyPlan} onChange={(e) => setBuyPlan(e.target.value)}>
                  {buyablePlans.map((p) => (
                    <option key={p.key} value={p.key}>
                      {p.name}
                    </option>
                  ))}
                </SelectField>
                <SelectField label="Billing cycle" value={buyCycle} onChange={(e) => setBuyCycle(e.target.value as CycleKey)}>
                  {CYCLES.map((c) => (
                    <option key={c} value={c}>
                      {CYCLE_LABEL[c]}
                    </option>
                  ))}
                </SelectField>
              </div>
            )}

            {kind === 'pass' && (
              <SelectField label="Event pass pack" value={sku} onChange={(e) => setSku(e.target.value)}>
                {PASS_OPTIONS.map((p) => (
                  <option key={p.sku} value={p.sku}>
                    {p.label} — {rupees(p.pricePaise)} + GST
                  </option>
                ))}
              </SelectField>
            )}

            {kind === 'addon' && (
              <div className="grid gap-3 sm:grid-cols-2">
                <SelectField label="Add-on" value={addon} onChange={(e) => setAddon(e.target.value as 'frames' | 'seats')}>
                  <option value="frames">Extra Frames (10,000 / pack)</option>
                  <option value="seats">Studio Seat</option>
                </SelectField>
                <TextField
                  label="Quantity"
                  type="number"
                  min={1}
                  max={60}
                  value={qty}
                  onChange={(e) => setQty(Math.max(1, Math.min(60, Number(e.target.value) || 1)))}
                />
              </div>
            )}

            {kind === 'manual' && (
              <div className="grid gap-3 sm:grid-cols-4">
                <TextField
                  className="sm:col-span-2"
                  label="Description"
                  placeholder="e.g. Custom Darkroom annual agreement"
                  value={manualDesc}
                  onChange={(e) => setManualDesc(e.target.value)}
                  maxLength={200}
                />
                <TextField
                  label="Qty"
                  type="number"
                  min={1}
                  max={1000}
                  value={manualQty}
                  onChange={(e) => setManualQty(Math.max(1, Number(e.target.value) || 1))}
                />
                <TextField
                  label="Unit price (₹ ex-GST)"
                  type="number"
                  min={1}
                  step="1"
                  placeholder="5000"
                  value={manualUnitRupees}
                  onChange={(e) => setManualUnitRupees(e.target.value)}
                />
              </div>
            )}

            {previewSubtotalPaise != null && previewTotalPaise != null && (
              <p className="text-xs text-muted tabular-nums">
                Estimated subtotal: <strong className="text-ink">{rupees(previewSubtotalPaise)}</strong> · With {gstPct}% GST:{' '}
                <strong className="text-ink">{rupees(previewTotalPaise)}</strong>
              </p>
            )}

            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={collectNow} onChange={(e) => setCollectNow(e.target.checked)} />
              Payment already received (issue paid invoice immediately)
            </label>
          </div>
        )}

        {needsPaymentFields && (
          <div className="space-y-3 rounded-xl border border-line p-3.5">
            <div>
              <span className="mb-1.5 block text-xs font-medium text-muted">Payment method used by customer</span>
              <SegmentedTabs label="Payment method" value={channel} options={CHANNELS} onChange={setChannel} />
            </div>

            <div className="grid gap-3 sm:grid-cols-2">
              <TextField
                label={REF_LABEL[channel]}
                placeholder={channel === 'upi' ? 'e.g. 435198204112' : channel === 'bank' ? 'e.g. HDFCR52026121712345' : 'Reference / Receipt #'}
                value={reference}
                onChange={(e) => setReference(e.target.value)}
                maxLength={80}
              />
              <TextField
                label="Payment date"
                type="date"
                value={receivedOn}
                onChange={(e) => setReceivedOn(e.target.value)}
              />
              <TextField
                label="Payer / Sender name (optional)"
                placeholder="Name on bank account or UPI"
                value={payerName}
                onChange={(e) => setPayerName(e.target.value)}
                maxLength={120}
              />
              <TextField
                label="Payer phone or e-mail (optional)"
                value={payerContact}
                onChange={(e) => setPayerContact(e.target.value)}
                maxLength={80}
              />
            </div>

            {channel === 'upi' && (
              <div className="grid gap-3 sm:grid-cols-3">
                <TextField
                  label="Payer UPI ID / VPA"
                  placeholder="studio@okhdfcbank"
                  value={upiId}
                  onChange={(e) => setUpiId(e.target.value)}
                  maxLength={100}
                />
                <SelectField label="UPI app" value={upiApp} onChange={(e) => setUpiApp(e.target.value)}>
                  <option value="GPay">Google Pay</option>
                  <option value="PhonePe">PhonePe</option>
                  <option value="Paytm">Paytm</option>
                  <option value="BHIM">BHIM</option>
                  <option value="Bank App">Bank UPI</option>
                  <option value="Other">Other</option>
                </SelectField>
                <TextField
                  label="Bank name (optional)"
                  value={bankName}
                  onChange={(e) => setBankName(e.target.value)}
                  maxLength={120}
                />
              </div>
            )}

            {channel === 'bank' && (
              <div className="grid gap-3 sm:grid-cols-3">
                <SelectField
                  label="Transfer mode"
                  value={transferMode}
                  onChange={(e) => setTransferMode(e.target.value as typeof transferMode)}
                >
                  <option value="NEFT">NEFT</option>
                  <option value="IMPS">IMPS</option>
                  <option value="RTGS">RTGS</option>
                  <option value="SWIFT">SWIFT</option>
                  <option value="Wire">Wire</option>
                </SelectField>
                <TextField
                  label="Sender bank name"
                  placeholder="e.g. HDFC Bank"
                  value={bankName}
                  onChange={(e) => setBankName(e.target.value)}
                  maxLength={120}
                />
                <TextField
                  label="Account last 4 digits"
                  placeholder="1234"
                  value={accountLast4}
                  onChange={(e) => setAccountLast4(e.target.value.replace(/\D/g, '').slice(0, 4))}
                  maxLength={4}
                />
              </div>
            )}

            {channel === 'cheque' && (
              <div className="grid gap-3 sm:grid-cols-2">
                <TextField
                  label="Cheque number"
                  value={chequeNumber}
                  onChange={(e) => setChequeNumber(e.target.value)}
                  maxLength={30}
                />
                <TextField
                  label="Cheque date"
                  type="date"
                  value={chequeDate}
                  onChange={(e) => setChequeDate(e.target.value)}
                />
                <TextField
                  label="Issuing bank"
                  value={bankName}
                  onChange={(e) => setBankName(e.target.value)}
                  maxLength={120}
                />
                <TextField
                  label="Branch (optional)"
                  value={branch}
                  onChange={(e) => setBranch(e.target.value)}
                  maxLength={100}
                />
              </div>
            )}

            {channel === 'card' && (
              <div className="grid gap-3 sm:grid-cols-2">
                <SelectField label="Card network" value={cardNetwork} onChange={(e) => setCardNetwork(e.target.value)}>
                  <option value="Visa">Visa</option>
                  <option value="Mastercard">Mastercard</option>
                  <option value="RuPay">RuPay</option>
                  <option value="Amex">Amex</option>
                  <option value="Other">Other</option>
                </SelectField>
                <TextField
                  label="Card last 4 digits"
                  placeholder="4242"
                  value={cardLast4}
                  onChange={(e) => setCardLast4(e.target.value.replace(/\D/g, '').slice(0, 4))}
                  maxLength={4}
                />
              </div>
            )}

            {channel === 'other' && (
              <TextField
                label="Payment method description"
                placeholder="e.g. Demand Draft, Wallet transfer"
                value={customMethod}
                onChange={(e) => setCustomMethod(e.target.value)}
                maxLength={60}
              />
            )}

            <TextAreaField
              label="Internal collection notes (admin-only, never shown on customer invoice)"
              rows={2}
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              maxLength={400}
            />
          </div>
        )}

        <TextField
          label="Audit reason (recorded, and shown to the workspace owner)"
          placeholder="e.g. Received annual plan payment via UPI"
          value={reason}
          onChange={(e) => setReason(e.target.value)}
          maxLength={300}
        />
        {mutate.error && <Alert>{mutate.error.message}</Alert>}
      </div>
    </Dialog>
  )
}
