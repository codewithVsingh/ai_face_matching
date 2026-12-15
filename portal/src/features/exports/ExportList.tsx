import type { ExportItem } from '../../api/types'
import { Badge, Button } from '../../components/ui'
import { isBusy } from '../../lib/exports'
import { formatBytes, formatDateTime } from '../../lib/format'

const scopeText: Record<string, string> = {
  all: 'All photos',
  matches: 'My photos',
  favorites: 'Favourites',
  event: 'Whole event',
  selected: 'Selected photos',
}

/** ZIP downloads and what state each is in. The page that shows it polls while any is busy. */
export function ExportList({
  items,
  onRemove,
  removingId,
  heading,
}: {
  items: ExportItem[]
  onRemove: (id: string) => void
  removingId?: string | null
  heading: string
}) {
  if (items.length === 0) return null
  return (
    <section aria-label={heading} className="mt-3 rounded-xl border border-line bg-surface p-4">
      <h3 className="text-sm font-medium">{heading}</h3>
      <ul className="mt-2 divide-y divide-line">
        {items.map((e) => (
          <li key={e.id} className="flex flex-wrap items-center gap-x-4 gap-y-2 py-3">
            <div className="min-w-0 flex-1">
              <p className="text-[15px] font-medium">
                {scopeText[e.scope] ?? 'Photos'} · {e.photo_count} photo{e.photo_count === 1 ? '' : 's'}{' '}
                <span className="font-normal text-muted">({e.quality === 'original' ? 'full size' : 'web size'})</span>
              </p>
              <p className="text-sm text-muted" role="status" aria-live="polite">
                {isBusy(e) && 'Preparing your download… this page updates by itself.'}
                {e.state === 'ready' && `${formatBytes(e.byte_size ?? 0)}, ${e.file_count} file${e.file_count === 1 ? '' : 's'} · available until ${formatDateTime(e.expires_at)}`}
                {e.state === 'failed' && (e.error ?? 'This download could not be prepared.')}
                {e.state === 'expired' && 'This download has expired.'}
              </p>
              {e.state === 'ready' && e.error && <p className="text-sm text-amber-800">{e.error}</p>}
            </div>
            {isBusy(e) && <Badge tone="accent">Preparing</Badge>}
            {e.state === 'ready' && e.download_url && (
              <a
                href={e.download_url}
                download
                className="inline-flex h-9 items-center rounded-lg bg-brand-600 px-3 text-sm font-medium text-white hover:bg-brand-700"
              >
                Download ZIP
              </a>
            )}
            <Button size="sm" variant="ghost" loading={removingId === e.id} onClick={() => onRemove(e.id)} aria-label={`Remove this download (${scopeText[e.scope] ?? 'photos'})`}>
              Remove
            </Button>
          </li>
        ))}
      </ul>
      <p className="mt-2 text-xs text-muted">Downloads are deleted automatically after a day, or as soon as access ends.</p>
    </section>
  )
}
