import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { photoInterestApi } from '../../api/photographer'
import { Alert, Card, EmptyState, Icon, PageSpinner, buttonClass } from '../../components/ui'
import { cn } from '../../lib/format'
import { planLimitOf } from '../../lib/plan'

type Sort = 'hearts' | 'downloads'

/** Which photos guests hearted and downloaded. Counts per photo only: nobody is named, listed or followed. */
export function PhotoInterest({ eventId }: { eventId: string }) {
  const [sort, setSort] = useState<Sort>('hearts')
  const q = useQuery({ queryKey: ['photo-interest', eventId, sort], queryFn: () => photoInterestApi.list(eventId, sort), retry: false })
  if (q.error && planLimitOf(q.error)) return null // the plan notice at the top of the page already says it
  return (
    <Card>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="font-display text-lg font-semibold">Photos guests loved</h2>
          <p className="text-sm text-muted">
            {q.data ? `${q.data.total_hearts} hearts and ${q.data.total_downloads} downloads across ${q.data.total_photos} photos. ` : ''}
            Counts only: no guest is named or followed.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <div role="group" aria-label="Sort photos by" className="inline-flex overflow-hidden rounded-lg border border-line-strong">
            {(['hearts', 'downloads'] as const).map((s) => (
              <button key={s} type="button" aria-pressed={sort === s} onClick={() => setSort(s)} className={cn('px-3 py-1.5 text-sm font-medium', sort === s ? 'bg-brand-600 text-white' : 'bg-surface hover:bg-paper')}>
                {s === 'hearts' ? 'Most hearted' : 'Most downloaded'}
              </button>
            ))}
          </div>
          <a className={buttonClass('secondary', 'md')} href={photoInterestApi.csvUrl(eventId, sort)} download>
            <Icon name="download" />
            Export photo list (CSV)
          </a>
        </div>
      </div>
      {q.isPending && <PageSpinner label="Counting" />}
      {q.error && !planLimitOf(q.error) && <Alert className="mt-3">{q.error.message}</Alert>}
      {q.data && q.data.items.length === 0 && (
        <div className="mt-4">
          <EmptyState title="Nothing counted yet">A photo appears here once a guest hearts or downloads it. Hearts and downloads from your own preview are not counted.</EmptyState>
        </div>
      )}
      {q.data && q.data.items.length > 0 && (
        <ul className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6" aria-label="Most loved photos">
          {q.data.items.map((p) => (
            <li key={p.asset_id} className="overflow-hidden rounded-xl border border-line bg-surface">
              <img src={p.thumb_url} alt={p.original_filename} loading="lazy" className="aspect-square w-full object-cover" />
              <div className="p-2 text-xs">
                <p className="truncate font-medium" title={p.original_filename}>{p.original_filename}</p>
                <p className="mt-0.5 text-muted">
                  <span aria-label={`${p.hearts} hearts`}>♥ {p.hearts}</span> · <span aria-label={`${p.downloads} downloads`}>↓ {p.downloads}</span>
                  {p.hidden && <span className="ml-1">(hidden)</span>}
                </p>
              </div>
            </li>
          ))}
        </ul>
      )}
    </Card>
  )
}
