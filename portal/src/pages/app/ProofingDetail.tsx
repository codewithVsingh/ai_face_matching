import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useNavigate, useOutletContext, useParams } from 'react-router'
import { messagingApi } from '../../api/messaging'
import type { SendChannel } from '../../api/messaging'
import { grants, guestPreview, proofings } from '../../api/photographer'
import type { EventItem, ProofClient, ProofClientCreated } from '../../api/types'
import { Alert, Badge, Button, Card, ConfirmDialog, Dialog, EmptyState, ErrorState, PageSpinner, SelectField, TextAreaField, TextField, useToast } from '../../components/ui'
import { ClientLinkDialog } from '../../features/proofing/ClientLinkDialog'
import { ProofBar, ProofStateChip } from '../../features/proofing/ProofBits'
import { ProofingDialog } from '../../features/proofing/ProofingDialog'
import { plural, selectionLine } from '../../features/proofing/proofModel'
import { can } from '../../lib/events'
import { formatDateTime } from '../../lib/format'
import { useProofing } from './queries'

type Shown = { name: string; path: string; password: boolean }

/** One proofing: its rules, its clients and where each of them is. */
export default function ProofingDetail() {
  const { event } = useOutletContext<{ event: EventItem }>()
  const { proofingId = '' } = useParams()
  const navigate = useNavigate()
  const qc = useQueryClient()
  const toast = useToast()
  const q = useProofing(proofingId)
  const manage = can(event, 'proofing.manage')
  const links = can(event, 'sharing.manage')
  const [editing, setEditing] = useState(false)
  const [adding, setAdding] = useState(false)
  const [shown, setShown] = useState<Shown | null>(null)
  const [reopening, setReopening] = useState<ProofClient | null>(null)
  const [contactFor, setContactFor] = useState<ProofClient | null>(null)
  const [removing, setRemoving] = useState<ProofClient | null>(null)
  const [replacing, setReplacing] = useState<ProofClient | null>(null)
  const [roundsFor, setRoundsFor] = useState<ProofClient | null>(null)
  const [deleting, setDeleting] = useState(false)
  const refresh = () => {
    qc.invalidateQueries({ queryKey: ['proofing', proofingId] })
    qc.invalidateQueries({ queryKey: ['proofings', event.id] })
    qc.invalidateQueries({ queryKey: ['grants', event.id] })
  }
  const previewAs = useMutation({
    mutationFn: async (c: ProofClient) => {
      const w = window.open('', '_blank') // inside the click, so the browser does not block it
      try {
        const r = await guestPreview.start(event.id, { proof_client_id: c.id })
        if (w) w.location.href = r.path
        else window.location.assign(r.path)
      } catch (e) {
        w?.close()
        throw e
      }
    },
    onError: (e) => toast.show(e.message, 'error'),
  })
  const approve = useMutation({
    mutationFn: (c: ProofClient) => proofings.approve(proofingId, c.id),
    onSuccess: (c) => (refresh(), toast.show(`${c.name}’s selection is approved.`, 'success')),
    onError: (e) => toast.show(e.message, 'error'),
  })
  const remove = useMutation({
    mutationFn: (c: ProofClient) => proofings.removeClient(proofingId, c.id),
    onSuccess: () => (refresh(), setRemoving(null), toast.show('Client removed. Their link no longer works.', 'success')),
  })
  const replace = useMutation({
    mutationFn: (c: ProofClient) => grants.replace(c.grant_id as string, { confirm_text: 'REPLACE' }),
    onSuccess: (g, c) => {
      refresh()
      setReplacing(null)
      setShown({ name: c.name, path: g.path, password: g.kind === 'password' })
    },
  })
  const destroy = useMutation({
    mutationFn: () => proofings.remove(proofingId),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['proofings', event.id] })
      qc.invalidateQueries({ queryKey: ['grants', event.id] })
      toast.show('Proofing deleted. Every client link has ended.', 'success')
      navigate('..', { relative: 'path' })
    },
  })

  if (q.isPending) return <PageSpinner label="Loading proofing" />
  if (q.error || !q.data) return <ErrorState message={q.error?.message} onRetry={() => q.refetch()} />
  const p = q.data
  const scope = p.album_title ? `Album: ${p.album_title}` : p.collection_title ? `Collection: ${p.collection_title}` : 'Whole event'
  const open = event.state === 'active'

  return (
    <div className="space-y-5">
      <nav aria-label="Breadcrumb" className="text-sm text-muted">
        <Link to=".." relative="path" className="hover:underline">
          Proofing
        </Link>{' '}
        / <span aria-current="page">{p.title}</span>
      </nav>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="font-display text-2xl font-semibold">{p.title}</h2>
          <p className="mt-1 text-sm text-muted">
            {scope} · {plural(p.total_photos, 'photo')} to choose from
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Link to="review?client=all" className="ui-button inline-flex h-11 items-center rounded-lg border border-line-strong px-4 text-[15px] font-medium hover:bg-paper">
            Review &amp; export
          </Link>
          <Button variant="secondary" onClick={() => setEditing(true)} disabled={!manage}>
            Settings
          </Button>
          <Button variant="ghost" onClick={() => setDeleting(true)} disabled={!manage}>
            Delete
          </Button>
        </div>
      </div>

      <Card>
        <dl className="grid gap-x-6 gap-y-3 text-sm sm:grid-cols-2 lg:grid-cols-4">
          <div>
            <dt className="text-muted">Choose</dt>
            <dd className="font-medium">{p.min_select && p.max_select ? `${p.min_select} to ${p.max_select}` : p.min_select ? `at least ${p.min_select}` : p.max_select ? `up to ${p.max_select}` : 'any number'}</dd>
          </div>
          <div>
            <dt className="text-muted">Deadline</dt>
            <dd className="font-medium">{p.deadline_at ? formatDateTime(p.deadline_at) : 'None'} {p.deadline_passed && <Badge tone="warn">passed</Badge>}</dd>
          </div>
          <div>
            <dt className="text-muted">Downloads</dt>
            <dd className="font-medium">{p.can_download ? (p.download_quality === 'original' ? 'Original files' : 'Web size') : 'Off'}</dd>
          </div>
          <div>
            <dt className="text-muted">Links expire</dt>
            <dd className="font-medium">{p.link_expires_at ? formatDateTime(p.link_expires_at) : 'Never'}</dd>
          </div>
        </dl>
        {p.instructions && <p className="mt-3 whitespace-pre-line border-t border-line pt-3 text-sm">{p.instructions}</p>}
      </Card>

      <div className="flex flex-wrap items-center justify-between gap-3">
        <h3 className="font-display text-lg font-semibold">Clients</h3>
        <Button onClick={() => setAdding(true)} disabled={!manage || !open}>
          Add client
        </Button>
      </div>

      {p.clients.length === 0 ? (
        <EmptyState title="No clients yet">Add each person who should choose photos. They get their own private link and their own selection.</EmptyState>
      ) : (
        <ul className="space-y-3">
          {p.clients.map((c) => {
            const line = selectionLine(c.counts.selected, p.min_select, p.max_select)
            return (
              <li key={c.id}>
                <Card className="space-y-3">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <h4 className="font-semibold">{c.name}</h4>
                        <ProofStateChip state={c.display_state} />
                        {c.round > 1 && <Badge tone="neutral">Round {c.round}</Badge>}
                        {c.joint_with && <Badge tone="neutral">Shares {c.joint_with_name}’s selection</Badge>}
                        {c.link !== 'active' && <Badge tone="bad">{c.link === 'ended' ? 'Link ended' : c.link === 'expired' ? 'Link expired' : 'No link'}</Badge>}
                        {c.lock_reason === 'deadline_passed' && <Badge tone="warn">Deadline passed</Badge>}
                      </div>
                      {(c.email || c.phone) && <p className="mt-0.5 text-sm text-muted">{[c.email, c.phone].filter(Boolean).join(' · ')}</p>}
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                      <Link
                        to={`review?client=${c.id}`}
                        className="ui-button inline-flex h-9 items-center rounded-lg border border-line-strong px-3 text-sm font-medium hover:bg-paper"
                        aria-label={`Review ${c.name}’s selection`}
                      >
                        Review
                      </Link>
                      {links && c.link === 'active' && (
                        <Button size="sm" variant="ghost" loading={previewAs.isPending && previewAs.variables?.id === c.id} onClick={() => previewAs.mutate(c)} aria-label={`Preview as ${c.name}`}>
                          Preview as client
                        </Button>
                      )}
                      {!c.joint_with && (c.round > 1 || c.submitted_at) && (
                        <Button size="sm" variant="ghost" onClick={() => setRoundsFor(c)} aria-label={`Earlier rounds of ${c.name}`}>
                          Earlier rounds
                        </Button>
                      )}
                      {manage && c.state === 'submitted' && (
                        <Button size="sm" onClick={() => approve.mutate(c)} loading={approve.isPending && approve.variables?.id === c.id} aria-label={`Approve ${c.name}’s selection`}>
                          Approve
                        </Button>
                      )}
                      {manage && c.state !== 'open' && (
                        <Button size="sm" variant="secondary" onClick={() => setReopening(c)} aria-label={`Reopen ${c.name}’s selection`}>
                          Reopen
                        </Button>
                      )}
                      {manage && c.state === 'open' && c.link === 'active' && (c.email || c.phone) && (
                        <SendToClient proofingId={proofingId} client={c} />
                      )}
                      {manage && (
                        <Button size="sm" variant="ghost" onClick={() => setContactFor(c)} aria-label={`Edit ${c.name}’s contact details`}>
                          Contact
                        </Button>
                      )}
                      {manage && links && c.grant_id && (
                        <Button size="sm" variant="ghost" onClick={() => setReplacing(c)} aria-label={`Replace ${c.name}’s link`}>
                          Replace link
                        </Button>
                      )}
                      {manage && (
                        <Button size="sm" variant="ghost" onClick={() => setRemoving(c)} aria-label={`Remove ${c.name}`}>
                          Remove
                        </Button>
                      )}
                    </div>
                  </div>
                  <div>
                    <p className="text-sm">
                      <strong>{line.main}</strong> <span className="text-muted">· {line.sub}</span>
                    </p>
                    <ProofBar percent={c.percent} label={`${c.name}: ${c.percent ?? 0}% of the minimum`} className="mt-2" />
                    <p className="mt-2 text-sm text-muted">
                      {c.counts.maybe} maybe · {c.counts.rejected} rejected · {c.counts.favorites} favourite{c.counts.favorites === 1 ? '' : 's'} · {plural(c.counts.noted, 'note')}
                      {c.last_activity_at ? ` · last activity ${formatDateTime(c.last_activity_at)}` : c.opened_at ? ` · opened ${formatDateTime(c.opened_at)}` : ''}
                      {c.submitted_at && c.state !== 'open' ? ` · submitted ${formatDateTime(c.submitted_at)}` : ''}
                    </p>
                    {c.client_note && c.state !== 'open' && <p className="mt-2 rounded-lg bg-paper px-3 py-2 text-sm">“{c.client_note}”</p>}
                    {c.display_state === 'reopened' && c.reopen_note && <p className="mt-2 text-sm text-muted">Your note to them: “{c.reopen_note}”</p>}
                  </div>
                </Card>
              </li>
            )
          })}
        </ul>
      )}
      {approve.error && <Alert>{approve.error.message}</Alert>}

      <ProofingDialog event={event} open={editing} editing={p} onClose={() => setEditing(false)} onSaved={() => setEditing(false)} />
      <Dialog open={!!contactFor} onClose={() => setContactFor(null)} title={`${contactFor?.name ?? ''}: contact details`} size="md">
        {contactFor && <ContactForm proofingId={proofingId} client={contactFor} onClose={() => setContactFor(null)} />}
      </Dialog>
      <Dialog open={!!roundsFor} onClose={() => setRoundsFor(null)} title={`${roundsFor?.name ?? ''}: earlier rounds`} size="lg">
        {roundsFor && <RoundsList proofingId={proofingId} client={roundsFor} />}
      </Dialog>
      <AddClientDialog
        open={adding}
        proofingId={p.id}
        others={p.clients.filter((x) => !x.joint_with)}
        onClose={() => setAdding(false)}
        onCreated={(c, password) => {
          refresh()
          setAdding(false)
          setShown({ name: c.name, path: c.path, password })
        }}
      />
      <ClientLinkDialog created={shown} eventName={event.name} proofingTitle={p.title} protectedByPassword={!!shown?.password} onClose={() => setShown(null)} />
      <ReopenDialog client={reopening} proofingId={p.id} onClose={() => setReopening(null)} onDone={() => (refresh(), setReopening(null))} />
      <ConfirmDialog
        open={removing !== null}
        title={`Remove ${removing?.name ?? 'this client'}?`}
        confirmLabel="Remove client"
        danger
        busy={remove.isPending}
        error={remove.error?.message}
        onConfirm={() => removing && remove.mutate(removing)}
        onClose={() => setRemoving(null)}
      >
        Their link stops working at once and their selection is deleted. Other clients are not affected.
      </ConfirmDialog>
      <ConfirmDialog
        open={replacing !== null}
        title={replacing ? `Replace ${replacing.name}’s link?` : 'Replace this link?'}
        confirmLabel="Make a new link"
        busy={replace.isPending}
        error={replace.error?.message}
        onConfirm={() => replacing && replace.mutate(replacing)}
        onClose={() => setReplacing(null)}
      >
        The old link stops working and a new one is shown once. Their selection is kept.
      </ConfirmDialog>
      <ConfirmDialog
        open={deleting}
        title="Delete this proofing?"
        confirmLabel="Delete proofing"
        danger
        busy={destroy.isPending}
        error={destroy.error?.message}
        onConfirm={() => destroy.mutate()}
        onClose={() => setDeleting(false)}
      >
        Every client link ends and all selections are deleted. The photos themselves are not touched. Export what you need first.
      </ConfirmDialog>
    </div>
  )
}

/** 22.3: send the client their own link, or a reminder once they have it. */
function SendToClient({ proofingId, client }: { proofingId: string; client: ProofClient }) {
  const toast = useToast()
  const qc = useQueryClient()
  const send = useMutation({
    mutationFn: (channel: SendChannel) => messagingApi.sendProofing(proofingId, client.id, channel, client.display_state === 'not_opened' ? 'invite' : 'reminder'),
    onSuccess: (r) => {
      toast.show(r.message, r.result === 'queued' ? 'success' : 'error')
      void qc.invalidateQueries({ queryKey: ['proofing'] })
    },
    onError: (e) => toast.show(e.message, 'error'),
  })
  const word = client.display_state === 'not_opened' ? 'invite' : 'reminder'
  const channels: [SendChannel, string][] = [
    ...(client.email ? ([['email', 'E-mail']] as [SendChannel, string][]) : []),
    ...(client.phone ? ([['sms', 'SMS'], ['whatsapp', 'WhatsApp']] as [SendChannel, string][]) : []),
  ]
  return (
    <>
      {channels.map(([channel, label]) => (
        <Button key={channel} size="sm" variant="ghost" disabled={send.isPending} onClick={() => send.mutate(channel)} aria-label={`Send ${client.name} the ${word} by ${label}`}>
          {label} {word}
        </Button>
      ))}
    </>
  )
}

function ContactForm({ proofingId, client, onClose }: { proofingId: string; client: ProofClient; onClose: () => void }) {
  const qc = useQueryClient()
  const toast = useToast()
  const [email, setEmail] = useState(client.email ?? '')
  const [phone, setPhone] = useState(client.phone ?? '')
  const save = useMutation({
    mutationFn: () => proofings.setClientContact(proofingId, client.id, { email: email.trim() || null, phone: phone.trim() || null }),
    onSuccess: () => {
      toast.show('Contact details saved.', 'success')
      void qc.invalidateQueries({ queryKey: ['proofing'] })
      onClose()
    },
  })
  return (
    <form
      className="space-y-4"
      onSubmit={(e) => {
        e.preventDefault()
        save.mutate()
      }}
    >
      <TextField label="E-mail" type="email" value={email} onChange={(e) => setEmail(e.target.value)} />
      <TextField label="Mobile number" type="tel" maxLength={24} value={phone} onChange={(e) => setPhone(e.target.value)} />
      {save.error && <Alert>{save.error.message}</Alert>}
      <div className="flex justify-end gap-2">
        <Button variant="ghost" onClick={onClose}>
          Cancel
        </Button>
        <Button type="submit" loading={save.isPending}>
          Save
        </Button>
      </div>
    </form>
  )
}

function AddClientDialog({ open, proofingId, others, onClose, onCreated }: { open: boolean; proofingId: string; others: ProofClient[]; onClose: () => void; onCreated: (c: ProofClientCreated, password: boolean) => void }) {
  return (
    <Dialog open={open} onClose={onClose} title="Add a client" size="md">
      <AddClientForm proofingId={proofingId} others={others} onClose={onClose} onCreated={onCreated} />
    </Dialog>
  )
}

function AddClientForm({ proofingId, others, onClose, onCreated }: { proofingId: string; others: ProofClient[]; onClose: () => void; onCreated: (c: ProofClientCreated, password: boolean) => void }) {
  const [jointWith, setJointWith] = useState('')
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [phone, setPhone] = useState('')
  const [kind, setKind] = useState<'invite' | 'password'>('invite')
  const [password, setPassword] = useState('')
  const create = useMutation({
    mutationFn: () => proofings.addClient(proofingId, { name: name.trim(), email: email.trim() || null, phone: phone.trim() || null, kind, password: kind === 'password' ? password : undefined, joint_with: jointWith || undefined }),
    onSuccess: (c) => onCreated(c, kind === 'password'),
  })
  const pwBad = kind === 'password' && password.length < 8
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault()
        create.mutate()
      }}
      className="space-y-4"
    >
      <TextField label="Name" value={name} onChange={(e) => setName(e.target.value)} maxLength={80} placeholder="Asha Mehta" required autoFocus />
      {others.length > 0 && (
        <SelectField label="Shares a selection with (optional)" value={jointWith} onChange={(e) => setJointWith(e.target.value)} hint="For a couple or a family: they get their own link, and everything either of them marks is one selection.">
          <option value="">Nobody: their own selection</option>
          {others.map((o) => (
            <option key={o.id} value={o.id}>
              {o.name}
            </option>
          ))}
        </SelectField>
      )}
      <TextField label="E-mail (optional)" type="email" value={email} onChange={(e) => setEmail(e.target.value)} hint="Used only if you send the link from here, or turn on reminders." />
      <TextField label="Mobile number (optional)" type="tel" maxLength={24} value={phone} onChange={(e) => setPhone(e.target.value)} />
      <fieldset className="space-y-2">
        <legend className="mb-1.5 text-sm font-medium">Who can open their link</legend>
        <label className="flex items-start gap-3 rounded-lg border border-line p-3 has-[:checked]:border-brand-600 has-[:checked]:bg-brand-50">
          <input type="radio" name="kind" className="mt-1 accent-brand-600" checked={kind === 'invite'} onChange={() => setKind('invite')} />
          <span>
            <span className="block font-medium">Anyone with the link</span>
            <span className="text-sm text-muted">The link is private to this client. Share it only with them.</span>
          </span>
        </label>
        <label className="flex items-start gap-3 rounded-lg border border-line p-3 has-[:checked]:border-brand-600 has-[:checked]:bg-brand-50">
          <input type="radio" name="kind" className="mt-1 accent-brand-600" checked={kind === 'password'} onChange={() => setKind('password')} />
          <span>
            <span className="block font-medium">Link + password</span>
            <span className="text-sm text-muted">They also need a password you give them separately.</span>
          </span>
        </label>
      </fieldset>
      {kind === 'password' && (
        <TextField label="Password" type="password" autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} hint="At least 8 characters." error={password && pwBad ? 'Use at least 8 characters.' : null} maxLength={128} />
      )}
      {create.error && <Alert>{create.error.message}</Alert>}
      <div className="flex justify-end gap-2 pt-1">
        <Button variant="ghost" onClick={onClose}>
          Cancel
        </Button>
        <Button type="submit" loading={create.isPending} disabled={!name.trim() || pwBad}>
          Create private link
        </Button>
      </div>
    </form>
  )
}

/** 22.7: every selection this client submitted, as it was then. */
function RoundsList({ proofingId, client }: { proofingId: string; client: ProofClient }) {
  const q = useQuery({ queryKey: ['proofing', proofingId, 'rounds', client.id], queryFn: () => proofings.rounds(proofingId, client.id) })
  if (q.isPending) return <PageSpinner />
  if (q.error) return <Alert>{q.error.message}</Alert>
  if (q.data.length === 0) return <p className="text-sm text-muted">Nothing was submitted yet.</p>
  return (
    <ol className="space-y-5">
      {q.data.map((r) => (
        <li key={r.round}>
          <h4 className="font-semibold">
            Round {r.round} <span className="font-normal text-muted">· {r.selected_count} photo{r.selected_count === 1 ? '' : 's'} · submitted {formatDateTime(r.submitted_at)}</span>
          </h4>
          <p className="text-sm text-muted">
            {r.resolution === 'approved' ? `Approved ${formatDateTime(r.resolved_at)}` : r.resolution === 'reopened' ? `Reopened ${formatDateTime(r.resolved_at)}` : 'Waiting for you'}
          </p>
          {r.client_note && <p className="mt-1 rounded-lg bg-paper px-3 py-2 text-sm">“{r.client_note}”</p>}
          <ul className="mt-2 grid grid-cols-[repeat(auto-fill,minmax(7rem,1fr))] gap-2">
            {r.photos.map((ph) => (
              <li key={ph.asset_id} className="text-xs">
                {ph.thumb_url ? <img src={ph.thumb_url} alt={ph.filename} loading="lazy" className="aspect-square w-full rounded-lg object-cover" /> : <div className="grid aspect-square place-items-center rounded-lg bg-paper text-muted">No longer available</div>}
                <span className="mt-1 block truncate" title={ph.filename}>
                  {ph.filename}
                </span>
                {ph.renamed_since_submission && <span className="text-muted">now {ph.current_filename}</span>}
              </li>
            ))}
          </ul>
        </li>
      ))}
    </ol>
  )
}

function ReopenDialog({ client, proofingId, onClose, onDone }: { client: ProofClient | null; proofingId: string; onClose: () => void; onDone: () => void }) {
  return (
    <Dialog open={client !== null} onClose={onClose} title={`Reopen ${client?.name ?? ''}’s selection`} size="sm">
      {client && <ReopenForm client={client} proofingId={proofingId} onClose={onClose} onDone={onDone} />}
    </Dialog>
  )
}

function ReopenForm({ client, proofingId, onClose, onDone }: { client: ProofClient; proofingId: string; onClose: () => void; onDone: () => void }) {
  const [note, setNote] = useState('')
  const reopen = useMutation({ mutationFn: () => proofings.reopen(proofingId, client.id, note), onSuccess: onDone })
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault()
        reopen.mutate()
      }}
      className="space-y-3"
    >
      <p className="text-sm text-muted">They can change their choices and submit again. What they chose is kept, and the version they submitted is saved.</p>
      <TextAreaField label="A note for them (optional)" value={note} onChange={(e) => setNote(e.target.value)} maxLength={300} rows={3} hint="They see it at the top of their page." />
      {reopen.error && <Alert>{reopen.error.message}</Alert>}
      <div className="flex justify-end gap-2 pt-1">
        <Button variant="ghost" onClick={onClose}>
          Cancel
        </Button>
        <Button type="submit" loading={reopen.isPending}>
          Reopen
        </Button>
      </div>
    </form>
  )
}
