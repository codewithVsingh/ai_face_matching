import { useEffect, useMemo, useState } from 'react'
import { Alert, Button, ErrorState, PageSpinner } from '../../components/ui'
import type { GuestProofMark, GuestProofMarkInput } from '../../api/types'
import { useGalleryLook } from '../../features/gallery/layouts'
import { useMarkPhoto, useProofMarks, useProofState } from '../../features/proofing/guestHooks'
import { ProofBar } from '../../features/proofing/ProofBits'
import type { ProofApi } from '../../features/proofing/ProofControls'
import { ProofGrid } from '../../features/proofing/ProofGrid'
import { lockText, plural, selectionLine, timeLeft } from '../../features/proofing/proofModel'
import { SubmitDialog } from '../../features/proofing/SubmitDialog'
import { cn, formatDateTime } from '../../lib/format'
import { useGuestSession } from '../../lib/session'
import { useGuestAssets } from './hooks'

type Filter = 'all' | 'selected' | 'maybe' | 'rejected' | 'favorite' | 'noted' | 'unmarked'
const FILTERS: { id: Filter; label: string }[] = [
  { id: 'all', label: 'All' },
  { id: 'selected', label: 'Selected' },
  { id: 'maybe', label: 'Maybe' },
  { id: 'rejected', label: 'Rejected' },
  { id: 'favorite', label: 'Favourites' },
  { id: 'noted', label: 'With notes' },
  { id: 'unmarked', label: 'Not chosen yet' },
]

function matches(f: Filter, m: GuestProofMark | undefined): boolean {
  if (f === 'all') return true
  if (f === 'unmarked') return !m?.choice
  if (f === 'favorite') return !!m?.favorite
  if (f === 'noted') return !!m?.note
  return m?.choice === f
}

/** The landing page of a client's proofing link: choose photos, watch progress, submit. */
export default function GuestProofing() {
  const session = useGuestSession().data
  const look = useGalleryLook()
  const state = useProofState()
  const marks = useProofMarks()
  const assets = useGuestAssets()
  const mark = useMarkPhoto()
  const [filter, setFilter] = useState<Filter>('all')
  const [submitting, setSubmitting] = useState(false)

  const byId = useMemo(() => new Map((marks.data ?? []).map((m) => [m.asset_id, m])), [marks.data])
  const all = useMemo(() => assets.data?.pages.flatMap((p) => p.items) ?? [], [assets.data])
  // a filter needs every photo loaded: fetch the rest in the background while one is chosen
  useEffect(() => {
    if (filter !== 'all' && assets.hasNextPage && !assets.isFetchingNextPage) void assets.fetchNextPage()
  }, [filter, assets])
  const shown = useMemo(() => (filter === 'all' ? all : all.filter((a) => matches(filter, byId.get(a.id)))), [all, byId, filter])

  if (state.isPending || assets.isPending) return <PageSpinner label="Loading your photos" />
  if (state.error || !state.data) return <ErrorState message={state.error?.message ?? 'This link is not set up for choosing photos.'} onRetry={() => state.refetch()} />
  const s = state.data
  const locked = s.lock_reason !== null
  const line = selectionLine(s.counts.selected, s.min_select, s.max_select)
  const left = timeLeft(s.deadline_at)
  const proof: ProofApi = {
    markOf: (id) => byId.get(id),
    locked,
    onMark: (assetId: string, patch: GuestProofMarkInput) => mark.mutate({ assetId, patch }),
  }
  const notice = lockText(s.lock_reason)
  const loadingAll = filter !== 'all' && (assets.hasNextPage || assets.isFetchingNextPage)

  return (
    <div className="guest-page proof-page">
      <h1 className="guest-serif text-3xl">{s.title}</h1>
      <p className="mt-1 text-sm text-muted">
        For {s.client_name}
        {s.deadline_at ? ` · choose by ${formatDateTime(s.deadline_at)}` : ''}
      </p>
      {s.instructions && <p className="mt-3 max-w-2xl whitespace-pre-line text-[15px]">{s.instructions}</p>}
      {s.round > 1 && s.state === 'open' && !locked && (
        <Alert tone="warn" className="mt-4">
          <strong>The studio reopened your selection.</strong>
          {s.reopen_note ? ` “${s.reopen_note}”` : ' You can change your choices and submit again.'}
        </Alert>
      )}
      {notice && (
        <Alert tone={s.lock_reason === 'deadline_passed' ? 'warn' : 'good'} className="mt-4">
          {notice}
        </Alert>
      )}

      <div className="proof-sticky" role="region" aria-label="Your selection progress">
        <div className="min-w-0 flex-1">
          <p className="proof-count" aria-live="polite">
            <strong>{line.main}</strong>
          </p>
          <p className={cn('text-sm', line.done ? 'text-muted' : 'proof-need')} aria-live="polite">
            {line.sub}
            {left && s.state === 'open' ? ` · ${left === 'closed' ? 'deadline passed' : left}` : ''}
          </p>
          <ProofBar percent={s.percent ?? (s.max_select ? Math.min(100, Math.round((s.counts.selected * 100) / s.max_select)) : null)} label="Selection progress" className="mt-1.5" />
        </div>
        {s.state === 'open' && !locked ? (
          <Button size="lg" onClick={() => setSubmitting(true)} disabled={!s.can_submit} aria-describedby="proof-submit-hint">
            Submit final selection
          </Button>
        ) : (
          <span className="proof-submitted" role="status">
            {s.state === 'approved' ? 'Approved' : s.state === 'submitted' ? 'Submitted' : 'Closed'}
          </span>
        )}
      </div>
      <p id="proof-submit-hint" className="sr-only">
        {s.can_submit ? 'You can submit now.' : line.sub}
      </p>

      <div role="group" aria-label="Show photos" className="proof-filters">
        {FILTERS.map((f) => {
          const n =
            f.id === 'selected' ? s.counts.selected : f.id === 'maybe' ? s.counts.maybe : f.id === 'rejected' ? s.counts.rejected : f.id === 'favorite' ? s.counts.favorites : f.id === 'noted' ? s.counts.noted : null
          return (
            <button key={f.id} type="button" className={cn('proof-chip', filter === f.id && 'is-on')} aria-pressed={filter === f.id} onClick={() => setFilter(f.id)}>
              {f.label}
              {n !== null && <span className="ml-1.5 opacity-70">{n}</span>}
            </button>
          )
        })}
      </div>

      {loadingAll && <p className="mb-3 text-sm text-muted">Loading all {plural(s.total_photos, 'photo')} so the filter is complete…</p>}
      {shown.length === 0 && !loadingAll ? (
        <p className="rounded-xl border border-dashed border-line-strong px-4 py-10 text-center text-muted">{filter === 'all' ? 'There are no photos to choose from yet.' : 'No photos match this filter.'}</p>
      ) : (
        <ProofGrid
          items={shown}
          label="Photos to choose from"
          proof={proof}
          onNearEnd={() => filter === 'all' && assets.hasNextPage && !assets.isFetchingNextPage && void assets.fetchNextPage()}
          title={session?.event.name ?? s.title}
          slideshowSeconds={look.slideshow ? look.slideshow_seconds : null}
          allowSharing={look.allow_sharing}
        />
      )}
      <SubmitDialog open={submitting} state={s} onClose={() => setSubmitting(false)} />
    </div>
  )
}
