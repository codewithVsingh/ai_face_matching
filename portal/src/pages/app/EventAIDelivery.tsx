import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useMemo, useState } from 'react'
import { Link, useOutletContext, useSearchParams } from 'react-router'
import { aiDelivery, assets as assetsApi } from '../../api/photographer'
import type { AttentionItem, AttentionState, DeliveryState, DeliverySummary, EventItem } from '../../api/types'
import { Alert, Badge, Button, Card, ConfirmDialog, EmptyState, PageSpinner, SelectField, useToast } from '../../components/ui'
import { cn } from '../../lib/format'
import EventPeople from './EventPeople'

type Tab = 'overview' | 'attention' | 'people'
const TABS: { key: Tab; label: string }[] = [
  { key: 'overview', label: 'Overview' },
  { key: 'attention', label: 'Needs attention' },
  { key: 'people', label: 'People' },
]

const STATE_LABEL: Record<DeliveryState, string> = {
  scanned: 'Scanned',
  waiting: 'Waiting to scan',
  failed: 'Scan failed',
  unscanned: 'Not scanned yet',
  no_face: 'No face found',
  no_usable: 'No clear face',
  partial: 'Some faces unclear',
  excluded: 'Excluded',
}
const ATTENTION: AttentionState[] = ['failed', 'unscanned', 'no_usable', 'partial', 'no_face', 'excluded']
const plural = (n: number, w: string) => `${n.toLocaleString()} ${w}${n === 1 ? '' : 's'}`

const keys = (id: string) => ({ summary: ['ai-delivery', id, 'summary'], attention: ['ai-delivery', id, 'attention'] })

/** The AI Delivery control center: is face matching working for this event, what needs a look, what guests got. */
export default function EventAIDelivery() {
  const { event } = useOutletContext<{ event: EventItem }>()
  const [params, setParams] = useSearchParams()
  const tab = (TABS.find((t) => t.key === params.get('tab'))?.key ?? 'overview') as Tab
  const go = (t: Tab, extra: Record<string, string> = {}) => setParams(t === 'overview' ? {} : { tab: t, ...extra })

  const summary = useQuery({
    queryKey: keys(event.id).summary,
    queryFn: () => aiDelivery.summary(event.id),
    // keeps counting while photos are being prepared or scanned, and stops by itself when done
    refetchInterval: (q) => (q.state.data && (q.state.data.readiness.verdict === 'scanning' || q.state.data.states.waiting > 0) ? 3000 : false),
  })

  return (
    <div className="space-y-5">
      <div role="tablist" aria-label="AI Delivery sections" className="flex gap-1 border-b border-line">
        {TABS.map((t) => (
          <button
            key={t.key}
            type="button"
            role="tab"
            id={`ai-tab-${t.key}`}
            aria-selected={tab === t.key}
            aria-controls="ai-panel"
            onClick={() => go(t.key)}
            className={cn('-mb-px min-h-11 whitespace-nowrap border-b-2 px-3 text-[15px] sm:px-4', tab === t.key ? 'border-brand-600 font-semibold' : 'border-transparent text-muted hover:text-ink')}
          >
            {t.label}
            {t.key === 'attention' && summary.data && summary.data.enabled && attentionCount(summary.data) > 0 && (
              <span className="ml-1.5 rounded-full bg-line px-1.5 text-xs">{attentionCount(summary.data)}</span>
            )}
          </button>
        ))}
      </div>
      <div id="ai-panel" role="tabpanel" aria-labelledby={`ai-tab-${tab}`}>
        {tab === 'people' && <EventPeople />}
        {tab !== 'people' && summary.isPending && <PageSpinner />}
        {tab !== 'people' && summary.error && <Alert>{summary.error.message}</Alert>}
        {tab === 'overview' && summary.data && <Overview event={event} s={summary.data} onAttention={(state) => go('attention', state ? { state } : {})} />}
        {tab === 'attention' && summary.data && <Attention event={event} s={summary.data} initial={params.get('state') ?? ''} />}
      </div>
    </div>
  )
}

const attentionCount = (s: DeliverySummary) => ATTENTION.filter((k) => k !== 'excluded').reduce((n, k) => n + s.states[k], 0)

function Overview({ event, s, onAttention }: { event: EventItem; s: DeliverySummary; onAttention: (state?: AttentionState) => void }) {
  const qc = useQueryClient()
  const toast = useToast()
  const [confirmAll, setConfirmAll] = useState(false)
  const rescan = useMutation({
    mutationFn: (scope: 'needs_attention' | 'all') => aiDelivery.rescan(event.id, { scope }),
    onSuccess: (r) => {
      qc.invalidateQueries({ queryKey: ['ai-delivery', event.id] })
      qc.invalidateQueries({ queryKey: ['processing', event.id] })
      setConfirmAll(false)
      toast.show(
        r.queued === 0 ? 'Nothing needed scanning.' : `Queued ${plural(r.queued, 'photo')} for scanning.${r.skipped_waiting ? ` ${r.skipped_waiting} were already waiting.` : ''}`,
        'success',
      )
    },
    onError: (e) => {
      setConfirmAll(false)
      toast.show(e.message, 'error')
    },
  })
  const v = s.readiness
  const tone = v.verdict === 'ready' ? 'good' : v.verdict === 'attention' ? 'bad' : v.verdict === 'scanning' ? 'accent' : 'neutral'
  const needs = ATTENTION.filter((k) => k !== 'excluded').reduce((n, k) => n + s.states[k], 0)
  const t = s.thresholds

  if (!s.enabled)
    return (
      <EmptyState title={v.verdict === 'archived' ? 'This event is archived' : 'Face matching is off'}>
        {v.verdict === 'archived'
          ? 'Archived events hold no face data. Restore the event in Settings to use AI Delivery.'
          : 'Turn face matching on in Settings so guests can find their photos with a selfie. Guests are asked for consent before using it.'}
      </EmptyState>
    )
  return (
    <div className="space-y-5">
      <Card>
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <div className="flex items-center gap-2">
              <Badge tone={tone}>{{ ready: 'Ready to deliver', scanning: 'Scanning', attention: 'Needs attention', empty: 'No photos', off: 'Off', archived: 'Archived' }[v.verdict]}</Badge>
              <span className="text-sm text-muted" role="status" aria-live="polite">
                {plural(s.photos, 'photo')} · {plural(s.faces, 'face')} searchable
              </span>
            </div>
            <p className="mt-2 max-w-xl text-[15px]">{v.text}</p>
            {(s.updating ?? 0) > 0 && (
              <p className="mt-2 max-w-xl text-sm text-muted" role="status" data-testid="updating-note">
                {plural(s.updating ?? 0, 'photo')} {(s.updating ?? 0) === 1 ? 'was' : 'were'} scanned with earlier settings and {(s.updating ?? 0) === 1 ? 'is' : 'are'} being scanned again automatically. You do not need to do anything.
              </p>
            )}
          </div>
          <div className="flex flex-wrap gap-2">
            <Button onClick={() => rescan.mutate('needs_attention')} loading={rescan.isPending && rescan.variables === 'needs_attention'} disabled={needs === 0}>
              Re-scan photos that need it
            </Button>
            <Button variant="secondary" onClick={() => setConfirmAll(true)} disabled={s.photos === 0}>
              Re-scan everything
            </Button>
          </div>
        </div>
      </Card>

      <section aria-label="Photos by scan result">
        <h2 className="mb-2 text-sm font-medium text-muted">Photos by scan result</h2>
        <ul className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
          {(['scanned', 'waiting', 'partial', 'no_usable', 'no_face', 'failed', 'unscanned', 'excluded'] as DeliveryState[]).map((k) => {
            const n = s.states[k]
            const clickable = (ATTENTION as string[]).includes(k) && n > 0
            return (
              <li key={k} className="rounded-xl border border-line bg-surface p-3">
                <p className="text-2xl font-semibold tabular-nums">{n.toLocaleString()}</p>
                <p className="text-sm text-muted">{STATE_LABEL[k]}</p>
                {clickable && (
                  <button type="button" className="mt-1 text-sm text-brand-700 underline" onClick={() => onAttention(k as AttentionState)}>
                    Show these
                  </button>
                )}
              </li>
            )
          })}
        </ul>
        {s.not_processed > 0 && <p className="mt-2 text-sm text-muted">{plural(s.not_processed, 'more photo')} still being prepared; face scanning starts when they are ready.</p>}
      </section>

      <Card>
        <h2 className="font-semibold">What guests got</h2>
        <p className="mt-1 text-sm text-muted">Counts only. No guest, selfie or photo is identified here.</p>
        <dl className="mt-3 grid gap-3 sm:grid-cols-4">
          {[
            ['Searches', s.guests.searches],
            ['Found photos', s.guests.searches_with_results],
            ['Found nothing', s.guests.searches_without_results],
            ['Consents given', s.guests.consents_given],
          ].map(([k, n]) => (
            <div key={k as string}>
              <dt className="text-sm text-muted">{k}</dt>
              <dd className="text-xl font-semibold tabular-nums">{(n as number).toLocaleString()}</dd>
            </div>
          ))}
        </dl>
        {s.guests.consents_withdrawn > 0 && <p className="mt-2 text-sm text-muted">{plural(s.guests.consents_withdrawn, 'guest')} withdrew consent.</p>}
        {s.guests.enough_data && s.guests.searches_without_results / s.guests.searches > 0.4 && (
          <Alert tone="neutral" className="mt-3">
            {Math.round((s.guests.searches_without_results / s.guests.searches) * 100)}% of the {s.guests.searches.toLocaleString()} searches found nothing. Check that every photo has been scanned, and see “No clear face” and “No face found” under Needs attention.{' '}
            <Link to="../analytics" relative="path" className="underline">See it over time in Analytics</Link>
          </Alert>
        )}
        {!s.guests.enough_data && s.guests.searches > 0 && <p className="mt-2 text-sm text-muted">Too few searches so far to say whether many found nothing (this needs 20). Staff previews are not counted.</p>}
      </Card>

      <Card>
        <h2 className="font-semibold">How matching decides</h2>
        <p className="mt-1 text-sm text-muted">
          These starting values are shown for transparency and cannot be changed here. They have not been tested on a labelled set of real event photos yet (open decision D1), so no accuracy claim is made.
        </p>
        <dl className="mt-3 grid gap-x-6 gap-y-2 text-sm sm:grid-cols-2">
          <Row k="Match similarity (cosine)" v={t.match_threshold.toFixed(3)} />
          <Row k="People grouping" v={t.people_threshold.toFixed(2)} />
          <Row k="Smallest face scanned" v={`${t.min_face_px} px`} />
          <Row k="Minimum detector confidence" v={t.min_det_score.toFixed(2)} />
          <Row k="Largest head turn" v={t.max_yaw_ratio.toFixed(2)} />
          <Row k="Models" v={s.models || '—'} />
        </dl>
      </Card>

      <ConfirmDialog
        open={confirmAll}
        title="Re-scan every photo?"
        confirmLabel="Re-scan everything"
        busy={rescan.isPending}
        onClose={() => setConfirmAll(false)}
        onConfirm={() => rescan.mutate('all')}
      >
        <p>Every photo is scanned again in the background. Guests can still search meanwhile; results update as photos finish. Photos you excluded stay excluded.</p>
      </ConfirmDialog>
    </div>
  )
}

const Row = ({ k, v }: { k: string; v: string }) => (
  <div className="flex justify-between gap-3 border-b border-line py-1">
    <dt className="text-muted">{k}</dt>
    <dd className="font-medium tabular-nums">{v}</dd>
  </div>
)

function Attention({ event, s, initial }: { event: EventItem; s: DeliverySummary; initial: string }) {
  const qc = useQueryClient()
  const toast = useToast()
  const [state, setState] = useState<AttentionState | ''>((ATTENTION as string[]).includes(initial) ? (initial as AttentionState) : '')
  const [excluding, setExcluding] = useState<AttentionItem | null>(null)
  const q = useInfiniteQuery({
    queryKey: [...keys(event.id).attention, state],
    initialPageParam: 0,
    enabled: s.enabled,
    queryFn: ({ pageParam }) => aiDelivery.attention(event.id, state, pageParam),
    getNextPageParam: (last, all) => {
      const n = all.reduce((c, p) => c + p.items.length, 0)
      return n < last.total ? n : undefined
    },
  })
  const items = useMemo(() => q.data?.pages.flatMap((p) => p.items) ?? [], [q.data])
  const done = () => {
    qc.invalidateQueries({ queryKey: ['ai-delivery', event.id] })
    qc.invalidateQueries({ queryKey: ['processing', event.id] })
    qc.invalidateQueries({ queryKey: ['people', event.id] })
  }
  const rescan = useMutation({
    mutationFn: (id: string) => aiDelivery.rescan(event.id, { asset_ids: [id] }),
    onSuccess: (r) => {
      done()
      toast.show(r.queued ? 'Queued for scanning.' : 'Already waiting to be scanned.', 'success')
    },
    onError: (e) => toast.show(e.message, 'error'),
  })
  const exclude = useMutation({
    mutationFn: (id: string) => assetsApi.patch(id, { faces_excluded: true }),
    onSuccess: () => {
      done()
      setExcluding(null)
      toast.show('Excluded. Its face data was deleted and guests are never matched to this photo.', 'success')
    },
  })

  if (!s.enabled) return <EmptyState title="Face matching is off">Nothing to review while face matching is off for this event.</EmptyState>
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <p className="max-w-xl text-sm text-muted">Photos where face matching found nothing, found only some faces, or failed. A photo with no people in it is normal.</p>
        <div className="w-full sm:w-64">
          <SelectField label="Show" value={state} onChange={(e) => setState(e.target.value as AttentionState | '')}>
            <option value="">Everything that needs a look</option>
            {ATTENTION.map((k) => (
              <option key={k} value={k}>
                {STATE_LABEL[k]} ({s.states[k]})
              </option>
            ))}
          </SelectField>
        </div>
      </div>
      {q.isPending && <PageSpinner label="Loading photos" />}
      {q.error && <Alert>{q.error.message}</Alert>}
      {q.isSuccess && items.length === 0 && <EmptyState title="Nothing needs attention">Every scanned photo here is fine.</EmptyState>}
      {items.length > 0 && (
        <ul className="grid gap-3 sm:grid-cols-2" aria-label="Photos that need attention">
          {items.map((a) => (
            <li key={a.asset_id} className="flex gap-3 rounded-xl border border-line bg-surface p-3">
              <img src={a.thumb_url} alt="" loading="lazy" className="size-20 shrink-0 rounded-lg object-cover" />
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-medium">{a.original_filename}</p>
                <p className="mt-0.5 text-xs text-muted">
                  <Badge tone={a.state === 'failed' ? 'bad' : a.state === 'excluded' ? 'neutral' : 'warn'}>{STATE_LABEL[a.state]}</Badge>
                </p>
                <p className="mt-1 text-xs text-muted">
                  {a.reason}
                  {a.faces_detected !== null && a.faces_detected > 0 && ` (${a.faces_indexed ?? 0} of ${a.faces_detected} faces usable)`}
                </p>
                <div className="mt-2 flex flex-wrap gap-2">
                  {a.can_rescan && (
                    <Button size="sm" variant="secondary" onClick={() => rescan.mutate(a.asset_id)} disabled={rescan.isPending} aria-label={`Re-scan ${a.original_filename}`}>
                      Re-scan
                    </Button>
                  )}
                  {a.can_exclude && (
                    <Button size="sm" variant="ghost" onClick={() => setExcluding(a)} aria-label={`Exclude ${a.original_filename} from face matching`}>
                      Exclude
                    </Button>
                  )}
                </div>
              </div>
            </li>
          ))}
        </ul>
      )}
      {q.hasNextPage && (
        <div className="text-center">
          <Button variant="secondary" loading={q.isFetchingNextPage} onClick={() => void q.fetchNextPage()}>
            Show more
          </Button>
        </div>
      )}
      <ConfirmDialog
        open={!!excluding}
        title="Exclude this photo from face matching?"
        confirmLabel="Exclude photo"
        danger
        busy={exclude.isPending}
        error={exclude.error?.message}
        onClose={() => setExcluding(null)}
        onConfirm={() => excluding && exclude.mutate(excluding.asset_id)}
      >
        <p>Its face data is deleted and guests will never be matched to it. The photo stays in the event and can still be browsed. You can undo this later in the Photo Drive.</p>
      </ConfirmDialog>
    </div>
  )
}
