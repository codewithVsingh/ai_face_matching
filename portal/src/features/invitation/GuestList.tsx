/** 22.7: the host's guest list: people with a personal link, the plus-ones allowed, what was sent, and the log. */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { invitationApi } from '../../api/photographer'
import type { InvitationGuest } from '../../api/types'
import { Alert, Badge, Button, Card, ConfirmDialog, SectionHeading, Skeleton, TextAreaField, TextField, useToast } from '../../components/ui'
import { formatDateTime } from '../../lib/format'

const STATUS: Record<InvitationGuest['status'], { label: string; tone: 'good' | 'warn' | 'neutral' }> = {
  not_invited: { label: 'Not invited yet', tone: 'neutral' },
  invited: { label: 'Invited, no reply', tone: 'warn' },
  yes: { label: 'Coming', tone: 'good' },
  maybe: { label: 'Maybe', tone: 'warn' },
  no: { label: 'Cannot come', tone: 'neutral' },
}
const CHANNEL = { email: 'E-mail', sms: 'SMS', whatsapp: 'WhatsApp' } as const
const KIND: Record<string, string> = { invite: 'Invitations', reminder: 'Reminders to people who have not replied', manual: 'Reminder to people who replied', auto: 'Automatic reminder' }
const SKIP: Record<string, string> = { no_address: 'no address or number', suppressed: 'asked to stop', too_soon: 'sent a moment ago', not_configured: 'channel not set up', invalid_address: 'invalid address', over_allowance: 'monthly allowance used' }

export function GuestList({ eventId, canManage, live }: { eventId: string; canManage: boolean; live: boolean }) {
  const qc = useQueryClient()
  const toast = useToast()
  const q = useQuery({ queryKey: ['invitation-guests', eventId], queryFn: () => invitationApi.guests(eventId) })
  const log = useQuery({ queryKey: ['invitation-sent', eventId], queryFn: () => invitationApi.sentLog(eventId) })
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [phone, setPhone] = useState('')
  const [plus, setPlus] = useState(0)
  const [pasting, setPasting] = useState(false)
  const [text, setText] = useState('')
  const [removing, setRemoving] = useState<InvitationGuest | null>(null)
  const [problems, setProblems] = useState<string[]>([])
  const refresh = () => {
    void qc.invalidateQueries({ queryKey: ['invitation-guests', eventId] })
    void qc.invalidateQueries({ queryKey: ['invitation-sent', eventId] })
    void qc.invalidateQueries({ queryKey: ['invitation-replies', eventId] })
  }
  const add = useMutation({
    mutationFn: () => invitationApi.addGuest(eventId, { name: name.trim(), email: email.trim() || null, phone: phone.trim() || null, plus_ones: plus }),
    onSuccess: () => (setName(''), setEmail(''), setPhone(''), setPlus(0), refresh()),
  })
  const imp = useMutation({
    mutationFn: () => invitationApi.importGuests(eventId, text),
    onSuccess: (r) => {
      setProblems(r.problems)
      if (r.problems.length === 0) (setText(''), setPasting(false))
      refresh()
      toast.show(r.added === 1 ? '1 guest added.' : `${r.added} guests added.`, r.added ? 'success' : 'info')
    },
  })
  const remove = useMutation({
    mutationFn: (g: InvitationGuest) => invitationApi.removeGuest(eventId, g.id),
    onSuccess: () => (setRemoving(null), refresh()),
    onError: () => setRemoving(null),
  })
  const send = useMutation({
    mutationFn: (b: { channel: 'email' | 'sms' | 'whatsapp'; kind: 'invite' | 'reminder'; guest_ids?: string[] }) => invitationApi.sendGuests(eventId, b),
    onSuccess: (r) => {
      refresh()
      const why = Object.entries(r.skipped).map(([k, n]) => `${n} ${SKIP[k] ?? k}`)
      toast.show(`${r.queued} message${r.queued === 1 ? '' : 's'} on the way${why.length ? `. Not sent: ${why.join(', ')}.` : '.'}`, r.queued ? 'success' : 'info')
    },
    onError: (e) => toast.show(e.message, 'error'),
  })
  const copy = async (g: InvitationGuest) => {
    try {
      await navigator.clipboard.writeText(`${window.location.origin}${g.link?.replace(/^https?:\/\/[^/]+/, '') ?? ''}`)
      toast.show(`${g.name}’s personal link copied.`, 'success')
    } catch {
      toast.show('Copy failed. Select the link and copy it by hand.', 'error')
    }
  }
  const d = q.data
  return (
    <Card>
      <SectionHeading icon="users" title="Guest list">
        Add the people you invite. Each gets a personal link that shows their name, allows the plus-ones you choose, and records their reply against them.
      </SectionHeading>
      {q.isPending && <Skeleton lines={3} />}
      {q.error && <Alert className="mt-3">{q.error.message}</Alert>}
      {d && (
        <>
          <p className="mt-2 text-sm text-muted">
            {d.total} on the list · {d.counts.yes ?? 0} coming · {d.counts.maybe ?? 0} maybe · {d.counts.no ?? 0} cannot come · {(d.counts.invited ?? 0) + (d.counts.not_invited ?? 0)} waiting
          </p>
          {canManage && (
            <>
              <form
                className="mt-4 grid gap-3 sm:grid-cols-[2fr_2fr_1.5fr_6rem_auto] sm:items-end"
                onSubmit={(e) => {
                  e.preventDefault()
                  if (name.trim()) add.mutate()
                }}
              >
                <TextField label="Name" value={name} maxLength={100} onChange={(e) => setName(e.target.value)} />
                <TextField label="E-mail (optional)" type="email" value={email} onChange={(e) => setEmail(e.target.value)} />
                <TextField label="Mobile (optional)" type="tel" value={phone} onChange={(e) => setPhone(e.target.value)} />
                <TextField label="Plus-ones" type="number" min={0} max={5} value={String(plus)} onChange={(e) => setPlus(Math.max(0, Math.min(5, Number(e.target.value) || 0)))} />
                <Button type="submit" loading={add.isPending} disabled={!name.trim()}>
                  Add
                </Button>
              </form>
              {add.error && <Alert className="mt-3">{add.error.message}</Alert>}
              <div className="mt-3">
                <Button variant="ghost" size="sm" onClick={() => setPasting((v) => !v)}>
                  {pasting ? 'Close the list box' : 'Paste a list'}
                </Button>
              </div>
              {pasting && (
                <div className="mt-2 space-y-2">
                  <TextAreaField label="One person per line" hint="Name, e-mail, mobile, plus-ones: only the name is needed. Up to 500 people." value={text} onChange={(e) => setText(e.target.value)} rows={6} />
                  <Button loading={imp.isPending} disabled={!text.trim()} onClick={() => imp.mutate()}>
                    Add these people
                  </Button>
                  {imp.error && <Alert>{imp.error.message}</Alert>}
                  {problems.length > 0 && (
                    <Alert tone="warn">
                      <p className="font-medium">These lines were not added:</p>
                      <ul className="list-disc pl-5">
                        {problems.map((p) => (
                          <li key={p}>{p}</li>
                        ))}
                      </ul>
                    </Alert>
                  )}
                </div>
              )}
              <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-line pt-4">
                <span className="text-sm font-medium">Send to the people who need it:</span>
                {(['email', 'sms', 'whatsapp'] as const).map((c) => (
                  <span key={c} className="flex gap-1">
                    <Button size="sm" variant="secondary" disabled={!live || !d.channels[c] || send.isPending} onClick={() => send.mutate({ channel: c, kind: 'invite' })} aria-label={`Send the invitation by ${CHANNEL[c]} to people not yet invited`} title={!d.channels[c] ? `${CHANNEL[c]} is not set up on this server` : undefined}>
                      Invite by {CHANNEL[c]}
                    </Button>
                    <Button size="sm" variant="ghost" disabled={!live || !d.channels[c] || send.isPending} onClick={() => send.mutate({ channel: c, kind: 'reminder' })} aria-label={`Remind by ${CHANNEL[c]} people who have not replied`}>
                      Remind
                    </Button>
                  </span>
                ))}
              </div>
              {!live && <p className="mt-1 text-sm text-muted">Publish the invitation first: the personal links work once it is live.</p>}
            </>
          )}
          {d.items.length === 0 ? (
            <p className="mt-4 text-sm text-muted">Nobody on the list yet.</p>
          ) : (
            <ul className="mt-4 divide-y divide-line rounded-xl border border-line">
              {d.items.map((g) => (
                <li key={g.id} className="flex flex-wrap items-center justify-between gap-3 px-4 py-3">
                  <span className="min-w-0">
                    <span className="font-medium">{g.name}</span>
                    {g.plus_ones > 0 && <span className="text-muted"> · +{g.plus_ones}</span>}
                    <span className="block truncate text-sm text-muted">
                      {[g.email, g.phone].filter(Boolean).join(' · ') || (canManage ? 'No address or number' : '')}
                      {g.reply_people ? ` · ${g.reply_people} coming` : ''}
                      {g.companions.length ? ` (${g.companions.join(', ')})` : ''}
                      {g.last_sent_at ? ` · last sent ${formatDateTime(g.last_sent_at)}` : ''}
                    </span>
                  </span>
                  <span className="flex flex-wrap items-center gap-2">
                    <Badge tone={STATUS[g.status].tone}>{STATUS[g.status].label}</Badge>
                    {canManage && g.link && (
                      <Button size="sm" variant="ghost" onClick={() => void copy(g)} aria-label={`Copy ${g.name}’s personal link`}>
                        Copy link
                      </Button>
                    )}
                    {canManage && (
                      <Button size="sm" variant="ghost" onClick={() => setRemoving(g)} aria-label={`Remove ${g.name} from the list`}>
                        Remove
                      </Button>
                    )}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
      {log.data && log.data.length > 0 && (
        <div className="mt-6">
          <h3 className="text-sm font-semibold">What was sent</h3>
          <ul className="mt-2 divide-y divide-line rounded-xl border border-line text-sm">
            {log.data.slice(0, 20).map((r) => (
              <li key={r.id} className="flex flex-wrap justify-between gap-2 px-4 py-2">
                <span>
                  {KIND[r.kind] ?? r.kind} <span className="text-muted">· {CHANNEL[r.channel as keyof typeof CHANNEL] ?? r.channel}</span>
                </span>
                <span className="text-muted">
                  {r.sent} sent{r.skipped ? `, ${r.skipped} not sent` : ''} · {formatDateTime(r.at)}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}
      <ConfirmDialog
        open={!!removing}
        title={`Remove ${removing?.name ?? ''} from the list?`}
        confirmLabel="Remove"
        danger
        onClose={() => setRemoving(null)}
        onConfirm={() => removing && remove.mutate(removing)}
        busy={remove.isPending}
      >
        Their personal link stops working. A reply they already sent stays, as an ordinary one.
      </ConfirmDialog>
    </Card>
  )
}
