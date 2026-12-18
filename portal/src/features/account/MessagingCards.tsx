/** 22.3: notifications in this browser, SMS/WhatsApp for plan notices, and what a workspace sent. */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { messagingApi } from '../../api/messaging'
import type { MessagingSettings } from '../../api/messaging'
import { Alert, Badge, Button, Card, CheckField, ErrorState, SectionHeading, Skeleton, TextField, useToast } from '../../components/ui'
import { formatDateTime } from '../../lib/format'
import { currentEndpoint, pushSupported, subscribeBrowser, unsubscribeBrowser } from '../../lib/push'

const KEY = ['account', 'messaging']

export function MessagingCard() {
  const qc = useQueryClient()
  const toast = useToast()
  const q = useQuery({ queryKey: KEY, queryFn: messagingApi.mine })
  const [endpoint, setEndpoint] = useState<string | null>(null)
  const [phone, setPhone] = useState('')
  const [code, setCode] = useState('')
  useEffect(() => {
    void currentEndpoint().then(setEndpoint)
  }, [])
  const keep = (data: MessagingSettings) => qc.setQueryData(KEY, data)

  const turnOn = useMutation({
    mutationFn: async (serverKey: string) => {
      const keys = await subscribeBrowser(serverKey)
      setEndpoint(keys.endpoint)
      return messagingApi.addBrowser(keys)
    },
    onSuccess: keep,
  })
  const turnOff = useMutation({
    mutationFn: async () => {
      const gone = (await unsubscribeBrowser()) ?? endpoint
      setEndpoint(null)
      return gone ? messagingApi.removeBrowser(gone) : messagingApi.mine()
    },
    onSuccess: keep,
  })
  const browsers = useQuery({ queryKey: [...KEY, 'browsers'], queryFn: messagingApi.browsers, enabled: !!q.data?.push_key })
  const forget = useMutation({
    mutationFn: (id: string) => messagingApi.forgetBrowser(id),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: KEY })
      toast.show('That browser no longer gets notifications.', 'success')
    },
    onError: (e) => toast.show(e.message, 'error'),
  })
  const send = useMutation({ mutationFn: () => messagingApi.sendPhoneCode(phone.trim()), onSuccess: () => setCode('') })
  const confirm = useMutation({
    mutationFn: () => messagingApi.confirmPhone(send.data!.phone, code.trim(), send.data!.challenge_token),
    onSuccess: (data) => {
      keep(data)
      send.reset()
      setPhone('')
      toast.show('Mobile number confirmed.', 'success')
    },
  })
  const remove = useMutation({ mutationFn: messagingApi.removePhone, onSuccess: keep })
  const channels = useMutation({ mutationFn: messagingApi.setChannels, onSuccess: keep, onError: (e) => toast.show(e.message, 'error') })
  const s = q.data

  return (
    <Card>
      <SectionHeading icon="bell" title="This browser and your phone">
        Get the same notifications on this device, and plan and payment reminders on your mobile.
      </SectionHeading>
      {q.isPending && <Skeleton lines={3} />}
      {q.error && <ErrorState message={q.error.message} onRetry={() => q.refetch()} />}
      {s && (
        <div className="space-y-5">
          <div className="space-y-2">
            <h3 className="font-medium">Browser notifications</h3>
            {!s.push_key ? (
              <p className="text-sm text-muted">Not set up on this server.</p>
            ) : !pushSupported() ? (
              <p className="text-sm text-muted">This browser cannot show notifications.</p>
            ) : endpoint ? (
              <Button variant="secondary" loading={turnOff.isPending} onClick={() => turnOff.mutate()}>
                Turn off on this device
              </Button>
            ) : (
              <Button loading={turnOn.isPending} onClick={() => turnOn.mutate(s.push_key!)}>
                Turn on for this device
              </Button>
            )}
            {turnOn.error && <Alert>{turnOn.error.message}</Alert>}
            {s.push_key && (browsers.data?.length ?? 0) > 0 && (
              <div className="pt-2">
                <p className="text-sm font-medium">Browsers and devices that get notifications</p>
                <ul className="mt-1 divide-y divide-line rounded-lg border border-line text-sm">
                  {browsers.data!.map((b) => (
                    <li key={b.id} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2">
                      <span>
                        {b.label || 'A browser'} <span className="text-muted">· added {formatDateTime(b.added)}</span>
                      </span>
                      <Button size="sm" variant="ghost" loading={forget.isPending && forget.variables === b.id} onClick={() => forget.mutate(b.id)}>
                        Remove
                      </Button>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>

          <div className="space-y-3 border-t border-line pt-4">
            <h3 className="font-medium">Mobile number</h3>
            {!s.sms.available && !s.whatsapp.available ? (
              <p className="text-sm text-muted">Text and WhatsApp messages are not set up on this server.</p>
            ) : s.phone_verified ? (
              <>
                <p className="text-sm">
                  {s.phone}{' '}
                  <Button size="sm" variant="ghost" loading={remove.isPending} onClick={() => remove.mutate()}>
                    Remove
                  </Button>
                </p>
                <CheckField
                  label={`Plan and payment reminders by SMS${s.sms.available ? '' : ' (not set up)'}`}
                  checked={s.channels.sms}
                  disabled={channels.isPending || (!s.sms.available && !s.channels.sms)}
                  onChange={(e) => channels.mutate({ sms: e.target.checked })}
                />
                <CheckField
                  label={`Plan and payment reminders by WhatsApp${s.whatsapp.available ? '' : ' (not set up)'}`}
                  checked={s.channels.whatsapp}
                  disabled={channels.isPending || (!s.whatsapp.available && !s.channels.whatsapp)}
                  onChange={(e) => channels.mutate({ whatsapp: e.target.checked })}
                />
              </>
            ) : (
              <form
                className="space-y-3"
                onSubmit={(e) => {
                  e.preventDefault()
                  if (send.data) confirm.mutate()
                  else send.mutate()
                }}
              >
                <TextField
                  label="Mobile number"
                  type="tel"
                  autoComplete="tel"
                  maxLength={24}
                  value={phone}
                  onChange={(e) => {
                    setPhone(e.target.value)
                    send.reset()
                  }}
                  required
                />
                {send.data && (
                  <>
                    {send.data.test_code && <Alert tone="neutral">Test mode: your code is {send.data.test_code}</Alert>}
                    <TextField label="Code from the message" inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={code} onChange={(e) => setCode(e.target.value)} required />
                  </>
                )}
                {(send.error || confirm.error) && <Alert>{(send.error ?? confirm.error)!.message}</Alert>}
                <Button type="submit" loading={send.isPending || confirm.isPending} disabled={!phone.trim()}>
                  {send.data ? 'Confirm number' : 'Send me a code'}
                </Button>
              </form>
            )}
          </div>
        </div>
      )}
    </Card>
  )
}

const CHANNEL = { email: 'E-mail', sms: 'SMS', whatsapp: 'WhatsApp' } as const

export function WorkspaceMessages({ orgId }: { orgId: string }) {
  const [problems, setProblems] = useState(true)
  const q = useQuery({ queryKey: ['workspace', orgId, 'messages', problems], queryFn: () => messagingApi.workspace(orgId, problems) })
  const m = q.data
  return (
    <Card>
      <SectionHeading icon="activity" title="Messages to your clients and guests">
        The last two weeks. Addresses are shortened and message texts are never shown.
      </SectionHeading>
      {q.isPending && <Skeleton lines={3} />}
      {q.error && <ErrorState message={q.error.message} onRetry={() => q.refetch()} />}
      {m && (
        <div className="space-y-3">
          {m.allowance === 0 ? (
            <p className="text-sm">Your plan does not include SMS or WhatsApp messages. E-mail is not counted.</p>
          ) : (
            <p className="text-sm">
              SMS and WhatsApp this month: <strong>{m.used.sms + m.used.whatsapp}</strong>
              {m.allowance === null ? ' (no limit on your plan)' : ` of ${m.allowance}`}
            </p>
          )}
          <ul className="space-y-1 text-sm text-muted">
            {(Object.keys(CHANNEL) as (keyof typeof CHANNEL)[]).map((c) => (
              <li key={c}>
                {CHANNEL[c]}: {m.channels[c].available ? 'set up' : m.channels[c].problem}
              </li>
            ))}
          </ul>
          <CheckField label="Only show messages that did not arrive" checked={problems} onChange={(e) => setProblems(e.target.checked)} />
          {m.items.length === 0 ? (
            <p className="text-sm text-muted">{problems ? 'Nothing failed.' : 'Nothing sent yet.'}</p>
          ) : (
            <ul className="divide-y divide-line">
              {m.items.map((x) => (
                <li key={x.id} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
                  <span>
                    {CHANNEL[x.channel]} to {x.to} <span className="text-muted">· {formatDateTime(x.created_at)}</span>
                  </span>
                  <Badge tone={x.state === 'failed' || x.delivery === 'bounced' || x.delivery === 'failed' ? 'bad' : x.state === 'sent' ? 'good' : 'neutral'}>
                    {x.delivery ?? x.state}
                    {x.failure_code ? ` (${x.failure_code.replace(/_/g, ' ')})` : ''}
                  </Badge>
                </li>
              ))}
            </ul>
          )}
          {m.total > m.items.length && <p className="text-sm text-muted">Showing the newest {m.items.length} of {m.total}.</p>}
        </div>
      )}
    </Card>
  )
}
