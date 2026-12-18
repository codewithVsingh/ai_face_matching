import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useOutletContext } from 'react-router'
import { removalRequests } from '../../api/photographer'
import type { EventItem, RemovalAction, RemovalRequestGroup } from '../../api/types'
import { Alert, Badge, Button, EmptyState, PageSpinner, useToast } from '../../components/ui'
import { formatDateTime } from '../../lib/format'
import { PrivacyInbox } from '../../features/account/PrivacyInbox'
import { driveKeys } from './queries'

const STATE_WORDS: Record<RemovalRequestGroup['state'], string> = {
  open: 'Waiting for you',
  hidden: 'Hidden from guests',
  trashed: 'Moved to the trash',
  dismissed: 'Kept as it was',
}

/**
 * Guests who asked for a photo to be removed. Nothing happens automatically (a stranger must not be
 * able to empty a gallery): the photographer hides it, moves it to the trash, or keeps it. Guests stay
 * anonymous here - only the photo, how many asked and the short reasons they typed are shown.
 */
export default function EventRequests() {
  const { event } = useOutletContext<{ event: EventItem }>()
  const qc = useQueryClient()
  const toast = useToast()
  const [view, setView] = useState<'open' | 'resolved'>('open')
  const q = useQuery({ queryKey: ['removal-requests', event.id, view], queryFn: () => removalRequests.list(event.id, view) })
  const act = useMutation({
    mutationFn: (v: { assetId: string; action: RemovalAction }) => removalRequests.resolve(event.id, v.assetId, v.action),
    onSuccess: (_page, v) => {
      qc.invalidateQueries({ queryKey: ['removal-requests', event.id] })
      for (const key of driveKeys(event.id)) qc.invalidateQueries({ queryKey: key })
      toast.show(
        v.action === 'hide' ? 'The photo is hidden from guests.' : v.action === 'trash' ? 'The photo is in the trash. You can restore it there.' : 'Request dismissed. The photo stays visible.',
        'success',
      )
    },
    onError: (e) => toast.show(e.message, 'error'),
  })
  return (
    <div className="space-y-5">
      <p className="max-w-2xl text-[15px] text-muted">
        When a guest asks for a photo to be removed, it appears here. Nothing is hidden automatically - you decide. Guests are
        anonymous: you see the photo, how many guests asked and any short reason they typed.
      </p>
      <div role="tablist" aria-label="Requests" className="flex gap-2">
        {(['open', 'resolved'] as const).map((v) => (
          <button
            key={v}
            role="tab"
            aria-selected={view === v}
            className={view === v ? 'rounded-full bg-ink px-4 py-1.5 text-sm text-white' : 'rounded-full border border-line px-4 py-1.5 text-sm'}
            onClick={() => setView(v)}
          >
            {v === 'open' ? `Waiting${q.data && view === 'open' ? ` (${q.data.open})` : ''}` : 'Decided'}
          </button>
        ))}
      </div>
      {q.isPending && <PageSpinner />}
      {q.error && <Alert>{q.error.message}</Alert>}
      {q.data && q.data.items.length === 0 && (
        <EmptyState title={view === 'open' ? 'No requests waiting' : 'Nothing decided yet'}>
          {view === 'open'
            ? 'Guests can ask for a photo to be removed from the photo viewer. Requests will appear here and in your notifications.'
            : 'Decisions are listed here for 30 days, then forgotten.'}
        </EmptyState>
      )}
      <ul className="grid gap-4 sm:grid-cols-2">
        {q.data?.items.map((g) => (
          <li key={`${g.asset_id}-${g.state}`} className="flex gap-4 rounded-2xl border border-line bg-surface p-4">
            <a href={g.preview_url} target="_blank" rel="noreferrer" aria-label={`Open ${g.filename}`} className="shrink-0">
              <img src={g.thumb_url} alt={g.filename} className="size-24 rounded-xl bg-line object-cover" />
            </a>
            <div className="min-w-0 flex-1 space-y-2">
              <p className="truncate font-medium">{g.filename}</p>
              <p className="flex flex-wrap items-center gap-2 text-sm text-muted">
                <Badge tone={g.state === 'open' ? 'warn' : 'neutral'}>{STATE_WORDS[g.state]}</Badge>
                <span>
                  {g.requests} {g.requests === 1 ? 'guest asked' : 'guests asked'}
                </span>
              </p>
              <p className="text-sm text-muted">{g.requests === 1 ? 'Asked' : 'Last asked'} {formatDateTime(g.last_at)}</p>
              {g.photo !== 'visible' && g.state === 'open' && (
                <p className="text-sm text-muted">This photo is already {g.photo === 'hidden' ? 'hidden from guests' : 'in the trash'}.</p>
              )}
              {g.reasons.length > 0 && (
                <ul className="space-y-1 text-sm">
                  {g.reasons.map((r) => (
                    <li key={r} className="rounded-lg bg-paper px-2 py-1">
                      “{r}”
                    </li>
                  ))}
                </ul>
              )}
              {g.state === 'open' && (
                <div className="flex flex-wrap gap-2 pt-1">
                  <Button size="sm" variant="secondary" loading={act.isPending && act.variables?.assetId === g.asset_id} onClick={() => act.mutate({ assetId: g.asset_id, action: 'hide' })}>
                    Hide from guests
                  </Button>
                  <Button size="sm" variant="secondary" disabled={act.isPending} onClick={() => act.mutate({ assetId: g.asset_id, action: 'trash' })}>
                    Move to trash
                  </Button>
                  <Button size="sm" variant="ghost" disabled={act.isPending} onClick={() => act.mutate({ assetId: g.asset_id, action: 'dismiss' })}>
                    Keep it
                  </Button>
                </div>
              )}
            </div>
          </li>
        ))}
      </ul>
      <PrivacyInbox eventId={event.id} view={view} />
    </div>
  )
}
