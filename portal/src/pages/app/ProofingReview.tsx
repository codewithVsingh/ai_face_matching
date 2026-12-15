import { useInfiniteQuery, useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useOutletContext, useParams, useSearchParams } from 'react-router'
import { proofings } from '../../api/photographer'
import type { EventItem, ProofExportFormat, ProofExportInclude, ProofReviewFilter, ProofReviewItem } from '../../api/types'
import { Alert, Badge, Button, CheckField, EmptyState, ErrorState, PageSpinner, SelectField, TextField } from '../../components/ui'
import { plural } from '../../features/proofing/proofModel'
import { cn } from '../../lib/format'
import { useProofing } from './queries'

const FILTERS: { id: ProofReviewFilter; label: string; combined?: boolean }[] = [
  { id: 'selected', label: 'Selected' },
  { id: 'maybe', label: 'Maybe' },
  { id: 'rejected', label: 'Rejected' },
  { id: 'favorite', label: 'Favourites' },
  { id: 'noted', label: 'With notes' },
  { id: 'all', label: 'Everything marked' },
  { id: 'selected_all', label: 'Chosen by everyone', combined: true },
  { id: 'unavailable', label: 'No longer available' },
]
const CHOICE_LABEL = { selected: 'Selected', maybe: 'Maybe', rejected: 'Rejected' } as const

/** What a client (or all of them) chose, photo by photo, and the files the studio can take from it. */
export default function ProofingReview() {
  const { event } = useOutletContext<{ event: EventItem }>()
  const { proofingId = '' } = useParams()
  const [params, setParams] = useSearchParams()
  const client = params.get('client') ?? 'all'
  const choice = (params.get('choice') as ProofReviewFilter | null) ?? 'selected'
  const [search, setSearch] = useState('')
  const [typed, setTyped] = useState('')
  const p = useProofing(proofingId)
  const review = useInfiniteQuery({
    queryKey: ['proofing-review', proofingId, client, choice, search],
    initialPageParam: 0,
    queryFn: ({ pageParam }) => proofings.review(proofingId, { client, choice, q: search, offset: pageParam }),
    getNextPageParam: (last, all) => {
      const loaded = all.reduce((n, pg) => n + pg.items.length, 0)
      return loaded < last.total ? loaded : undefined
    },
    enabled: !!proofingId,
  })
  const set = (k: string, v: string) =>
    setParams((old) => {
      const n = new URLSearchParams(old)
      n.set(k, v)
      return n
    }, { replace: true })

  if (p.isPending) return <PageSpinner label="Loading proofing" />
  if (p.error || !p.data) return <ErrorState message={p.error?.message} onRetry={() => p.refetch()} />
  const proof = p.data
  const one = proof.clients.find((c) => c.id === client)
  const items = review.data?.pages.flatMap((pg) => pg.items) ?? []
  const total = review.data?.pages[0]?.total ?? 0
  const count = (f: ProofReviewFilter): number | null =>
    !one ? null : f === 'selected' ? one.counts.selected : f === 'maybe' ? one.counts.maybe : f === 'rejected' ? one.counts.rejected : f === 'favorite' ? one.counts.favorites : f === 'noted' ? one.counts.noted : null

  return (
    <div className="space-y-5">
      <nav aria-label="Breadcrumb" className="text-sm text-muted">
        <Link to="../.." relative="path" className="hover:underline">
          Proofing
        </Link>{' '}
        /{' '}
        <Link to=".." relative="path" className="hover:underline">
          {proof.title}
        </Link>{' '}
        / <span aria-current="page">Review</span>
      </nav>
      <div className="flex flex-wrap items-end gap-3">
        <SelectField className="min-w-56" label="Whose choices" value={client} onChange={(e) => set('client', e.target.value)}>
          <option value="all">All clients together</option>
          {proof.clients.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
            </option>
          ))}
        </SelectField>
        <form
          role="search"
          className="min-w-56 flex-1"
          onSubmit={(e) => {
            e.preventDefault()
            setSearch(typed)
          }}
        >
          <TextField label="Find a file name" type="search" value={typed} onChange={(e) => setTyped(e.target.value)} onBlur={() => setSearch(typed)} placeholder="IMG_0412" maxLength={100} />
        </form>
      </div>
      {one && (one.state === 'submitted' || one.state === 'approved') && (
        <p className="text-sm text-muted">
          {one.name} {one.state === 'approved' ? 'has an approved selection' : 'submitted this selection'}
          {one.round > 1 ? ` (round ${one.round})` : ''}.
        </p>
      )}

      <div role="group" aria-label="Show" className="flex flex-wrap gap-2">
        {FILTERS.filter((f) => !f.combined || client === 'all').map((f) => {
          const n = count(f.id)
          const on = choice === f.id
          return (
            <button key={f.id} type="button" aria-pressed={on} onClick={() => set('choice', f.id)} className={cn('proof-chip', on && 'is-on')}>
              {f.label}
              {n !== null && <span className="ml-1.5 text-muted">{n}</span>}
            </button>
          )
        })}
      </div>

      {review.isPending && <PageSpinner label="Loading choices" />}
      {review.error && <ErrorState message={review.error.message} onRetry={() => review.refetch()} />}
      {review.data && items.length === 0 && <EmptyState title="Nothing here">No photos match this filter{one ? ` for ${one.name}` : ''}.</EmptyState>}
      {items.length > 0 && (
        <>
          <p className="text-sm text-muted" aria-live="polite">
            Showing {items.length} of {plural(total, 'photo')}
          </p>
          <ul className="grid gap-3 sm:grid-cols-2 2xl:grid-cols-3" aria-label="Chosen photos">
            {items.map((it) => (
              <ReviewTile key={it.asset_id} item={it} single={!!one} />
            ))}
          </ul>
          {review.hasNextPage && (
            <div className="flex justify-center">
              <Button variant="secondary" onClick={() => review.fetchNextPage()} loading={review.isFetchingNextPage}>
                Show more
              </Button>
            </div>
          )}
        </>
      )}

      <ExportPanel proofingId={proofingId} client={client} clientName={one?.name} choice={choice} canExport={event.access ? event.access.includes('proofing.view') : true} />
    </div>
  )
}

function ReviewTile({ item, single }: { item: ProofReviewItem; single: boolean }) {
  const [broken, setBroken] = useState(false)
  return (
    <li className="proof-review-tile">
      <div className="proof-review-thumb">
        {broken || !item.available ? (
          <span className="grid size-full place-items-center px-2 text-center text-xs text-muted">{item.available ? 'Preview not available' : 'No longer available'}</span>
        ) : (
          <img src={item.thumb_url} alt="" loading="lazy" onError={() => setBroken(true)} />
        )}
      </div>
      <div className="min-w-0 space-y-1.5 p-3">
        <p className="truncate text-sm font-semibold" title={item.filename}>
          {item.filename}
        </p>
        <div className="flex flex-wrap gap-1.5">
          {!item.available && <Badge tone="bad">Hidden or removed since</Badge>}
          {item.renamed_since_submission && <Badge tone="warn">File name changed since submission</Badge>}
          {item.album && <Badge tone="neutral">{item.album}</Badge>}
        </div>
        <ul className="space-y-1 text-sm">
          {item.marks.map((m) => (
            <li key={m.client_id}>
              {!single && <strong>{m.client_name}: </strong>}
              {m.choice ? CHOICE_LABEL[m.choice] : 'No choice'}
              {m.favorite ? ' · ♥ favourite' : ''}
              {m.note && <span className="mt-0.5 block whitespace-pre-line rounded bg-paper px-2 py-1 text-muted">{m.note}</span>}
            </li>
          ))}
        </ul>
      </div>
    </li>
  )
}

const FORMAT_LABEL: Record<ProofExportFormat, string> = {
  csv: 'Spreadsheet (CSV)',
  filenames: 'File names, one per line',
  lightroom: 'Lightroom file-name filter (one line)',
}
const INCLUDE_FOR: Partial<Record<ProofReviewFilter, ProofExportInclude>> = { selected: 'selected', maybe: 'maybe', rejected: 'rejected', favorite: 'favorites', noted: 'noted', all: 'all' }

function ExportPanel({ proofingId, client, clientName, choice, canExport }: { proofingId: string; client: string; clientName?: string; choice: ProofReviewFilter; canExport: boolean }) {
  const [format, setFormat] = useState<ProofExportFormat>('lightroom')
  const [include, setInclude] = useState<ProofExportInclude>(INCLUDE_FOR[choice] ?? 'selected')
  const [ext, setExt] = useState<boolean | undefined>(undefined)
  const list = format !== 'csv'
  const effectiveExt = ext ?? format === 'filenames'
  const q = { format, client, include, ext: list ? effectiveExt : undefined }
  const check = useQuery({
    queryKey: ['proofing-export-check', proofingId, format, client, include, q.ext],
    queryFn: () => proofings.exportCheck(proofingId, q),
    enabled: list && canExport,
  })
  const c = check.data
  const warnings: string[] = []
  if (c) {
    if (c.unavailable > 0) warnings.push(`${plural(c.unavailable, 'chosen photo')} ${c.unavailable === 1 ? 'is' : 'are'} hidden or removed and not listed.`)
    if (c.duplicates.length) warnings.push(`Different photos would read the same in the list: ${c.duplicates.slice(0, 5).join(', ')}. Include the extension, or use the CSV, which carries each photo’s id.`)
    if (format === 'lightroom' && c.with_spaces.length) warnings.push(`File names with spaces can be unreliable in Lightroom: ${c.with_spaces.slice(0, 3).join(', ')}${c.with_spaces.length > 3 ? '…' : ''}.`)
    if (format === 'lightroom' && c.with_commas.length) warnings.push(`File names containing a comma would split in the list: ${c.with_commas.slice(0, 3).join(' | ')}.`)
    if (c.with_line_breaks.length) warnings.push('Some file names contain a line break and will not paste cleanly.')
    if (format === 'lightroom' && c.long_list) warnings.push('This is a long list. Lightroom can be slow to apply hundreds of names at once: try it in parts.')
  }
  return (
    <section aria-labelledby="export-h" className="space-y-3 rounded-2xl border border-line bg-surface p-5">
      <h3 id="export-h" className="font-display text-lg font-semibold">
        Export
      </h3>
      <p className="text-sm text-muted">
        Built when you download and never stored. For {clientName ? <strong>{clientName}</strong> : 'all clients together (each photo once)'}.
      </p>
      <div className="grid gap-3 sm:grid-cols-2">
        <SelectField label="Format" value={format} onChange={(e) => (setFormat(e.target.value as ProofExportFormat), setExt(undefined))}>
          {(Object.keys(FORMAT_LABEL) as ProofExportFormat[]).map((f) => (
            <option key={f} value={f}>
              {FORMAT_LABEL[f]}
            </option>
          ))}
        </SelectField>
        <SelectField label="Which photos" value={include} onChange={(e) => setInclude(e.target.value as ProofExportInclude)}>
          <option value="selected">Selected</option>
          <option value="maybe">Maybe</option>
          <option value="rejected">Rejected</option>
          <option value="favorites">Favourites</option>
          <option value="noted">With notes</option>
          <option value="all">Everything marked</option>
        </SelectField>
      </div>
      {list && <CheckField label="Include the file extension (.jpg)" hint={format === 'lightroom' ? 'Leave this off if your catalogue holds RAW files and your client chose among JPEG copies.' : undefined} checked={effectiveExt} onChange={(e) => setExt(e.target.checked)} />}
      {list && check.isPending && <p className="text-sm text-muted">Checking the list…</p>}
      {c && (
        <p className="text-sm" aria-live="polite">
          {plural(c.photos, 'photo')} will be listed.
        </p>
      )}
      {warnings.map((w) => (
        <Alert key={w} tone="warn">
          {w}
        </Alert>
      ))}
      {check.error && <Alert>{check.error.message}</Alert>}
      {format === 'lightroom' && (
        <details className="text-sm">
          <summary className="cursor-pointer font-medium">How to use this in Lightroom</summary>
          <ol className="mt-2 list-decimal space-y-1 pl-5 text-muted">
            <li>Open the downloaded .txt file and copy the whole line.</li>
            <li>In Lightroom Classic’s Library, open the Library Filter bar (press the backslash key) and choose Text.</li>
            <li>Set the first menu to File Name and the second to <strong>Contains</strong> (not “Contains All”), then paste the line into the box.</li>
          </ol>
          <p className="mt-2 text-muted">
            This follows what Adobe Community users describe. <strong>It has not been tried in Lightroom here</strong>: if it does not match your catalogue, use the CSV or the one-per-line list instead.
          </p>
        </details>
      )}
      <div className="flex justify-end">
        {canExport ? (
          <a href={proofings.exportUrl(proofingId, q)} download className="ui-button inline-flex h-11 items-center rounded-lg bg-brand-600 px-4 text-[15px] font-medium text-white hover:bg-brand-700">
            Download {format === 'csv' ? 'CSV' : 'list'}
          </a>
        ) : (
          <p className="text-sm text-muted">Your role cannot export.</p>
        )}
      </div>
    </section>
  )
}
