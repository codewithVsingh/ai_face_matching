import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useEffect, useMemo, useState } from 'react'
import { Link, useOutletContext } from 'react-router'
import { invitationApi } from '../../api/photographer'
import type { EventItem, RsvpAnswer, RsvpReply } from '../../api/types'
import { Alert, Badge, Button, Card, ConfirmDialog, EmptyState, ErrorState, PageSpinner, Pager, TextField, buttonClass, useClientPagination, useToast } from '../../components/ui'
import { GuestList } from '../../features/invitation/GuestList'
import { useReplies, useStudioInvitation } from '../../features/invitation/hooks'
import { REMIND_WORDS, answerLabel, reminderMessage } from '../../features/invitation/invitationModel'
import { whatsappLink } from '../../features/qr/share'
import { formatDateTime } from '../../lib/format'

const selectCls = 'select-control h-11 rounded-lg border border-line-strong bg-surface pl-3 pr-9 text-[15px]'
const MAIL: Record<RsvpReply['email_state'], string> = { none: '', pending: 'Not confirmed yet', active: 'Confirmed' }
const TONE: Record<RsvpAnswer, 'good' | 'warn' | 'neutral'> = { yes: 'good', maybe: 'warn', no: 'neutral' }

function Chip({ label, value }: { label: string; value: string | number }) {
  return (
    <div className="rounded-xl border border-line bg-surface px-4 py-2.5">
      <p className="text-xs text-muted">{label}</p>
      <p className="text-xl font-semibold tabular-nums">{value}</p>
    </div>
  )
}

/** Everyone who replied: totals, a list you can filter, a CSV, and a reminder. */
export default function EventReplies() {
  const { event } = useOutletContext<{ event: EventItem }>()
  const toast = useToast()
  const qc = useQueryClient()
  const inv = useStudioInvitation(event.id, event.kind !== 'gallery')
  const [attending, setAttending] = useState<RsvpAnswer | ''>('')
  const [typed, setTyped] = useState('')
  const [search, setSearch] = useState('')
  useEffect(() => {
    const t = setTimeout(() => setSearch(typed.trim()), 300)
    return () => clearTimeout(t)
  }, [typed])
  const replies = useReplies(event.id, attending, search)
  const repliesPage = useClientPagination(replies.data?.items ?? [], 25)
  const [removing, setRemoving] = useState<RsvpReply | null>(null)
  const [wipe, setWipe] = useState(false)
  const [asking, setAsking] = useState(false)

  const refresh = () => {
    void qc.invalidateQueries({ queryKey: ['invitation-replies', event.id] })
    void qc.invalidateQueries({ queryKey: ['invitation', event.id] })
  }
  const remove = useMutation({
    mutationFn: (r: RsvpReply) => invitationApi.removeReply(event.id, r.id),
    onSuccess: () => {
      setRemoving(null)
      refresh()
      toast.show('The reply was deleted, with its note and e-mail address.', 'success')
    },
    onError: () => setRemoving(null),
  })
  const removeAll = useMutation({
    mutationFn: () => invitationApi.removeAllReplies(event.id),
    onSuccess: () => {
      setWipe(false)
      refresh()
      toast.show('All replies were deleted.', 'success')
    },
    onError: () => setWipe(false),
  })
  const remind = useMutation({
    mutationFn: () => invitationApi.remind(event.id),
    onSuccess: (r) => {
      setAsking(false)
      refresh()
      toast.show(r.queued === 1 ? '1 reminder is on its way.' : `${r.queued} reminders are on their way.`, 'success')
    },
    onError: () => {
      setAsking(false)
      refresh()
    },
  })

  const state = inv.data
  const content = state?.published ?? state?.draft
  const url = state?.link_path ? `${window.location.origin}${state.link_path}` : ''
  const text = useMemo(() => (content && url ? reminderMessage(content.title?.trim() || event.name, content, url) : ''), [content, url, event.name])
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text)
      toast.show('Reminder text copied.', 'success')
    } catch {
      toast.show('Copy failed - select the text and copy it manually.', 'error')
    }
  }

  if (event.kind === 'gallery') return <Alert tone="neutral">Invitations are for events, so a standalone gallery has no replies.</Alert>
  if (inv.isPending || replies.isPending) return <PageSpinner label="Loading the replies" />
  if (inv.error || !state) return <ErrorState message={inv.error?.message} onRetry={() => inv.refetch()} />
  if (replies.error || !replies.data) return <ErrorState message={replies.error?.message} onRetry={() => replies.refetch()} />

  const t = replies.data.totals
  const canManage = state.can_manage
  const r = state.remind
  const filtered = attending !== '' || search !== ''
  const error = remove.error ?? removeAll.error ?? remind.error

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center gap-3">
        <Link to=".." relative="path" className="text-sm text-brand-700 underline">
          ← Back to the invitation
        </Link>
        <Badge tone={state.live ? 'good' : 'warn'}>{state.live ? 'Link is on' : 'Link is off'}</Badge>
      </div>
      {error && <Alert>{error.message}</Alert>}

      <GuestList eventId={event.id} canManage={canManage} live={state.live} />

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5" aria-label="Totals">
        <Chip label="Replies" value={t.replies} />
        <Chip label="Yes: people" value={t.yes_guests} />
        <Chip label="Maybe" value={t.maybe} />
        <Chip label="No" value={t.no} />
        <Chip label="Places left" value={t.capacity_left === null ? 'No limit' : t.capacity_left} />
      </div>

      <Card>
        <div className="flex flex-wrap items-end gap-3">
          <label className="block text-sm font-medium">
            Show
            <select className={`${selectCls} mt-1.5 block`} value={attending} onChange={(e) => setAttending(e.target.value as RsvpAnswer | '')}>
              <option value="">Everyone</option>
              <option value="yes">Yes</option>
              <option value="maybe">Maybe</option>
              <option value="no">No</option>
            </select>
          </label>
          <TextField className="min-w-48 flex-1" label="Search by name" value={typed} onChange={(e) => setTyped(e.target.value)} />
          {canManage && (
            <>
              <a className={buttonClass('secondary', 'md')} href={invitationApi.exportUrl(event.id)} download>
                Export CSV
              </a>
              <Button variant="ghost" onClick={() => setWipe(true)} disabled={t.replies === 0}>
                Delete all…
              </Button>
            </>
          )}
        </div>
        <p className="mt-2 text-xs text-muted">The CSV is made when you click and is not kept on our side. Names and notes come from guests, so open it with care.</p>
      </Card>

      {replies.data.items.length === 0 ? (
        <EmptyState title={filtered ? 'No replies match' : 'No replies yet'}>
          {filtered ? 'Try a different filter or name.' : state.live ? 'Replies appear here as guests send them.' : 'Publish the invitation and share its link to start collecting replies.'}
        </EmptyState>
      ) : (
        <div className="overflow-x-auto rounded-xl border border-line bg-surface">
          <table className="w-full min-w-[40rem] text-left text-sm">
            <caption className="sr-only">Replies to the invitation</caption>
            <thead className="bg-paper text-xs uppercase tracking-wide text-muted">
              <tr>
                <th scope="col" className="px-3 py-2">
                  Name
                </th>
                <th scope="col" className="px-3 py-2">
                  Answer
                </th>
                <th scope="col" className="px-3 py-2">
                  People
                </th>
                <th scope="col" className="px-3 py-2">
                  Note
                </th>
                <th scope="col" className="px-3 py-2">
                  E-mail
                </th>
                <th scope="col" className="px-3 py-2">
                  Replied
                </th>
                {canManage && (
                  <th scope="col" className="px-3 py-2">
                    <span className="sr-only">Actions</span>
                  </th>
                )}
              </tr>
            </thead>
            <tbody>
              {repliesPage.items.map((x) => (
                <tr key={x.id} className="border-t border-line align-top">
                  <th scope="row" className="px-3 py-2 font-medium">
                    {x.name}
                  </th>
                  <td className="px-3 py-2">
                    <Badge tone={TONE[x.attending]}>{answerLabel(x.attending)}</Badge>
                  </td>
                  <td className="px-3 py-2 tabular-nums" title={x.companions?.length ? x.companions.join(', ') : undefined}>
                    {x.attending === 'no' ? '–' : x.guests}
                    {x.companions && x.companions.length > 0 && <span className="block text-xs text-muted">{x.companions.join(', ')}</span>}
                  </td>
                  <td className="max-w-64 px-3 py-2 text-muted">{x.note ?? ''}</td>
                  <td className="px-3 py-2 text-muted">
                    {x.email_state === 'none' ? '–' : (
                      <>
                        <span className="block">{MAIL[x.email_state]}</span>
                        {x.email && <span className="block break-all text-xs">{x.email}</span>}
                      </>
                    )}
                  </td>
                  <td className="whitespace-nowrap px-3 py-2 text-muted">{formatDateTime(x.updated_at)}</td>
                  {canManage && (
                    <td className="px-3 py-2">
                      <Button size="sm" variant="ghost" aria-label={`Delete the reply from ${x.name}`} onClick={() => setRemoving(x)}>
                        Delete
                      </Button>
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
          <Pager
            offset={repliesPage.offset}
            limit={repliesPage.limit}
            total={repliesPage.total}
            onPage={repliesPage.setOffset}
          />
        </div>
      )}
      {replies.data.total > replies.data.items.length && <p className="text-sm text-muted">Showing the first {replies.data.items.length} of {replies.data.total}. Narrow the list with the filter or search, or export the CSV for everyone.</p>}

      <Card>
        <h2 className="font-display text-lg font-semibold">Remind your guests</h2>
        <p className="mt-1 text-sm text-muted">
          {state.rules.remind_days_before === null
            ? 'No automatic reminder is set. You can send one by hand below.'
            : `One automatic reminder goes out ${state.rules.remind_days_before === 0 ? 'on the day' : `${state.rules.remind_days_before} ${state.rules.remind_days_before === 1 ? 'day' : 'days'} before`}, to guests who said Yes or Maybe and confirmed their address.`}
        </p>
        {canManage ? (
          <div className="mt-3 flex flex-wrap items-center gap-3">
            <Button onClick={() => setAsking(true)} disabled={!r.ok}>
              Send a reminder now{r.recipients > 0 ? ` (${r.recipients})` : ''}
            </Button>
            {!r.ok && r.reason && (
              <p className="text-sm text-muted" data-testid="remind-reason">
                {REMIND_WORDS[r.reason]}
                {r.reason === 'too_soon' && r.next_at ? ` Next one possible after ${formatDateTime(r.next_at)}.` : ''}
              </p>
            )}
          </div>
        ) : (
          <p className="mt-2 text-sm text-muted">Only the studio team and the organizer can send reminders.</p>
        )}
        {text && canManage && (
          <div className="mt-4 space-y-2 border-t border-line pt-4">
            <p className="text-sm font-medium">Prefer WhatsApp? Copy this text and send it yourself.</p>
            <p className="rounded-lg bg-paper px-3 py-2 text-sm" data-testid="reminder-text">
              {text}
            </p>
            <div className="flex flex-wrap gap-2">
              <Button size="sm" variant="secondary" onClick={() => void copy()}>
                Copy text
              </Button>
              <a className="inline-flex min-h-9 items-center rounded-lg border border-line-strong px-3 text-sm font-medium hover:bg-paper" href={whatsappLink(text)} target="_blank" rel="noopener noreferrer">
                Open WhatsApp
              </a>
            </div>
          </div>
        )}
      </Card>

      <p className="text-xs text-muted">
        Replies stay here until you delete them. E-mail addresses guests left for reminders are deleted automatically 14 days after the event, and a guest can remove theirs at any time.
      </p>

      <ConfirmDialog open={removing !== null} title="Delete this reply?" confirmLabel="Delete" danger busy={remove.isPending} onConfirm={() => removing && remove.mutate(removing)} onClose={() => setRemoving(null)}>
        {removing ? `The reply from ${removing.name}, with its note and e-mail address, is deleted. If they open the invitation on their device they can reply again.` : ''}
      </ConfirmDialog>
      <ConfirmDialog open={asking} title="Send a reminder now?" confirmLabel="Send reminder" busy={remind.isPending} onConfirm={() => remind.mutate()} onClose={() => setAsking(false)}>
        {r.recipients === 1 ? '1 guest who said Yes or Maybe and confirmed their address gets an e-mail now.' : `${r.recipients} guests who said Yes or Maybe and confirmed their address get an e-mail now.`} You can send another only after 12 hours.
      </ConfirmDialog>
      <ConfirmDialog open={wipe} title="Delete every reply?" confirmLabel="Delete all replies" danger busy={removeAll.isPending} onConfirm={() => removeAll.mutate()} onClose={() => setWipe(false)}>
        All {t.replies} replies, with their notes and e-mail addresses, are deleted. This cannot be undone. Export the CSV first if you want a copy.
      </ConfirmDialog>
    </div>
  )
}
