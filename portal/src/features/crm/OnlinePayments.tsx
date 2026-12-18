import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { crmApi } from '../../api/crm'
import type { StudioGatewayInfo } from '../../api/crm'
import { Alert, Button, Card, CheckField, PageSpinner, TextField, useToast } from '../../components/ui'
import { useCrm } from './bits'

function Account({ info }: { info: StudioGatewayInfo }) {
  const { org } = useCrm()
  const qc = useQueryClient()
  const toast = useToast()
  const [simulated, setSimulated] = useState(info.provider === 'fake')
  const [keyId, setKeyId] = useState(info.key_id ?? '')
  const [secret, setSecret] = useState('')
  const [hookSecret, setHookSecret] = useState('')
  const [enabled, setEnabled] = useState(info.configured ? info.enabled : true)
  const [password, setPassword] = useState('')
  const done = (r: StudioGatewayInfo, message: string) => {
    setSecret('')
    setHookSecret('')
    setPassword('')
    qc.setQueryData(['crm', org, 'gateway'], r)
    toast.show(message, 'success')
  }
  const save = useMutation({
    mutationFn: () =>
      crmApi.saveGateway(org, {
        provider: simulated ? 'fake' : 'razorpay',
        key_id: keyId.trim(),
        key_secret: secret.trim() || undefined,
        webhook_secret: hookSecret.trim() || undefined,
        enabled,
        current_password: password,
      }),
    onSuccess: (r) => done(r, 'Payment account saved.'),
  })
  const remove = useMutation({
    mutationFn: () => crmApi.removeGateway(org, password),
    onSuccess: (r) => {
      setKeyId('')
      done(r, 'Payment account removed.')
    },
  })
  return (
    <form
      className="mt-3 space-y-3"
      onSubmit={(e) => {
        e.preventDefault()
        save.mutate()
      }}
    >
      {info.configured && !info.usable && info.enabled && <Alert tone="warn">The saved keys cannot be used on this server. Enter them again.</Alert>}
      {info.simulation_allowed && (
        <CheckField label="Use the practice payment service (development only, no money moves)" checked={simulated} onChange={(e) => setSimulated(e.target.checked)} />
      )}
      <div className="grid gap-3 sm:grid-cols-2">
        <TextField label="Key ID" value={keyId} autoComplete="off" maxLength={80} required onChange={(e) => setKeyId(e.target.value)} />
        <TextField label="Key secret" type="password" autoComplete="off" maxLength={200} value={secret} hint={info.configured ? 'Saved and hidden. Type a new one only to replace it.' : undefined} onChange={(e) => setSecret(e.target.value)} />
        <TextField label="Webhook secret" type="password" autoComplete="off" maxLength={200} value={hookSecret} hint={info.configured ? 'Saved and hidden.' : 'You choose it, then enter the same one in Razorpay.'} onChange={(e) => setHookSecret(e.target.value)} />
        <TextField label="Your password" type="password" autoComplete="current-password" maxLength={128} value={password} required onChange={(e) => setPassword(e.target.value)} />
      </div>
      <CheckField label="Let clients pay invoices online" checked={enabled} onChange={(e) => setEnabled(e.target.checked)} />
      {info.webhook_url && (
        <div className="rounded-lg bg-paper p-3 text-sm">
          <p className="font-medium">In your Razorpay dashboard, add a webhook with this address</p>
          <p className="break-all" data-testid="webhook-url">{info.webhook_url}</p>
          <p className="mt-1 text-muted">Events: {info.events.join(', ')}. Without it, a payment is only recorded when the client stays on the page.</p>
        </div>
      )}
      {(save.error || remove.error) && <Alert>{(save.error ?? remove.error)!.message}</Alert>}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" loading={save.isPending} disabled={!keyId.trim() || !password}>
          Save payment account
        </Button>
        {info.configured && (
          <Button type="button" variant="secondary" loading={remove.isPending} disabled={!password} onClick={() => remove.mutate()}>
            Remove it
          </Button>
        )}
      </div>
    </form>
  )
}

/** 22.4: the studio's own Razorpay account, so clients can pay invoices from their private link. */
export function OnlinePayments() {
  const { org, financeView } = useCrm()
  const q = useQuery({ queryKey: ['crm', org, 'gateway'], queryFn: () => crmApi.gateway(org), enabled: !!org && financeView })
  if (!financeView) return null
  return (
    <Card>
      <h2 className="font-display text-lg font-semibold">Online payments from clients</h2>
      <p className="mt-1 text-sm text-muted">
        Connect your own Razorpay account and an issued invoice in rupees gets a “Pay now” button on the client’s private link. The money goes straight to you; this platform never holds it. The secrets are stored encrypted and are never shown again.
      </p>
      {q.isPending && <PageSpinner />}
      {q.error && <Alert>{q.error.message}</Alert>}
      {q.data &&
        (q.data.can_edit ? (
          <Account info={q.data} />
        ) : (
          <p className="mt-3 text-[15px]">{q.data.configured && q.data.enabled ? 'Online payment is on.' : 'Online payment is off.'} Only an owner of the workspace can change it.</p>
        ))}
    </Card>
  )
}
