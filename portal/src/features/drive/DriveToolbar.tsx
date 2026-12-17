import { useEffect, useState } from 'react'
import type { Collection as GalleryCollection, DriveSummary } from '../../api/types'
import { Button, Icon, Menu } from '../../components/ui'
import type { IconName } from '../../components/ui'
import { cn } from '../../lib/format'
import { activeFilterCount } from './driveModel'
import type { Crumb, Density, DriveState, Layout } from './driveModel'

const SORT_LABEL: Record<DriveState['sort'], string> = {
  default: 'Shot time',
  name: 'Name',
  captured: 'Capture date',
  size: 'File size',
  uploaded: 'Upload time',
}
const LAYOUTS: { key: Layout; label: string; icon: IconName }[] = [
  { key: 'grid', label: 'Grid', icon: 'grid' },
  { key: 'list', label: 'List', icon: 'list' },
  { key: 'masonry', label: 'Masonry', icon: 'masonry' },
]

export function Breadcrumbs({ crumbs, onGo }: { crumbs: Crumb[]; onGo: (c: Crumb) => void }) {
  return (
    <nav aria-label="Folder path" className="flex min-w-0 flex-wrap items-center gap-1 text-sm">
      {crumbs.map((c, i) => (
        <span key={`${c.album ?? ''}${c.folder ?? ''}${i}`} className="flex items-center gap-1">
          {i > 0 && <span className="text-muted">/</span>}
          {i === crumbs.length - 1 ? (
            <span aria-current="page" className="font-semibold">
              {c.label}
            </span>
          ) : (
            <button type="button" className="text-brand-700 hover:underline" onClick={() => onGo(c)}>
              {c.label}
            </button>
          )}
        </span>
      ))}
    </nav>
  )
}

/** Search box that waits for a pause in typing before it asks the server. */
function SearchBox({ value, onCommit }: { value: string; onCommit: (v: string) => void }) {
  const [text, setText] = useState(value)
  useEffect(() => setText(value), [value])
  useEffect(() => {
    if (text === value) return
    const t = setTimeout(() => onCommit(text), 300)
    return () => clearTimeout(t)
  }, [text, value, onCommit])
  return (
    <label className="relative block min-w-48 flex-1 sm:max-w-xs">
      <span className="sr-only">Search file names</span>
      <Icon name="search" className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted" />
      <input
        type="search"
        value={text}
        onChange={(e) => setText(e.target.value)}
        placeholder="Search file names…"
        className="h-9 w-full rounded-xl border border-line-strong bg-surface pl-9 pr-8 text-sm transition-colors hover:border-muted/60 focus:border-brand-600 focus:outline-none"
      />
      {text && (
        <button
          type="button"
          aria-label="Clear search"
          onClick={() => {
            setText('')
            onCommit('')
          }}
          className="absolute right-2 top-1/2 grid size-5 -translate-y-1/2 place-items-center rounded-full text-muted hover:bg-ink/10 hover:text-ink"
        >
          <Icon name="close" className="size-3.5" />
        </button>
      )}
    </label>
  )
}

const selectCls = 'select-control h-9 w-full rounded-lg border border-line-strong bg-surface pl-2.5 pr-8 text-xs font-medium text-ink transition-colors hover:border-muted/60'

export function DriveToolbar({
  state,
  summary,
  collections = [],
  onChange,
  onClearFilters,
}: {
  state: DriveState
  summary?: DriveSummary
  collections?: GalleryCollection[]
  onChange: (patch: Partial<DriveState>) => void
  onClearFilters: () => void
}) {
  const filters = activeFilterCount(state) - (state.q ? 1 : 0)
  const hasFormats = (summary?.formats.length ?? 0) > 0
  const hasCameras = (summary?.cameras.length ?? 0) > 0
  const hasCollections = collections.length > 0
  const hasTags = (summary?.tags.length ?? 0) > 0
  const field = (label: string, el: React.ReactNode) => (
    <label className="block text-[11px] font-semibold uppercase tracking-wide text-muted">
      {label}
      <span className="mt-1 block font-normal normal-case tracking-normal text-ink">{el}</span>
    </label>
  )
  const chips: { key: string; label: string; clear: () => void }[] = []
  if (state.status) chips.push({ key: 'status', label: `Status: ${state.status}`, clear: () => onChange({ status: '' }) })
  if (state.format) chips.push({ key: 'format', label: `Format: ${state.format.toUpperCase()}`, clear: () => onChange({ format: '' }) })
  if (state.camera) chips.push({ key: 'camera', label: `Camera: ${state.camera.replace('|', ' ').trim()}`, clear: () => onChange({ camera: '' }) })
  if (state.collection) {
    const c = collections.find((x) => x.id === state.collection)
    chips.push({ key: 'collection', label: `Collection: ${c?.title ?? state.collection}`, clear: () => onChange({ collection: '' }) })
  }
  if (state.tag) chips.push({ key: 'tag', label: `Tag: ${state.tag}`, clear: () => onChange({ tag: '' }) })
  if (state.from) chips.push({ key: 'from', label: `From: ${state.from}`, clear: () => onChange({ from: '' }) })
  if (state.to) chips.push({ key: 'to', label: `To: ${state.to}`, clear: () => onChange({ to: '' }) })
  if (state.favorite) chips.push({ key: 'favorite', label: 'Favorites only', clear: () => onChange({ favorite: false }) })

  return (
    <div className="space-y-2">
      <div role="toolbar" aria-label="Photo Drive tools" className="flex flex-wrap items-center gap-2">
        <SearchBox value={state.q} onCommit={(q) => onChange({ q })} />
        <Menu
          label={filters > 0 ? `Filters (${filters} active)` : 'Filters'}
          trigger={
            <span className="flex items-center gap-1.5 text-sm font-medium">
              <Icon name="filter" className="size-4" />
              <span>Filters</span>
              {filters > 0 && <span className="grid size-5 place-items-center rounded-full bg-brand-600 text-[11px] font-semibold text-white">{filters}</span>}
            </span>
          }
          triggerClassName={cn(
            'h-9 rounded-xl border px-3 transition-colors',
            filters > 0 ? 'border-brand-600/40 bg-brand-50 text-brand-700' : 'border-line-strong bg-surface text-ink hover:bg-paper',
          )}
          panelClassName="w-80 space-y-3 rounded-2xl p-4"
        >
          {({ close }) => (
            <>
              <div className="flex items-center justify-between border-b border-line pb-2">
                <span className="text-xs font-semibold uppercase tracking-wide text-muted">Filter photos</span>
                <button
                  type="button"
                  onClick={onClearFilters}
                  disabled={filters === 0 && !state.q}
                  className="text-xs font-semibold text-brand-700 hover:underline disabled:text-muted/50 disabled:no-underline"
                >
                  Reset all
                </button>
              </div>
              <div className={cn('grid gap-2.5', hasFormats && 'grid-cols-2')}>
                {field(
                  'Status',
                  <select className={selectCls} value={state.status} onChange={(e) => onChange({ status: e.target.value })}>
                    <option value="">All statuses</option>
                    <option value="ready">Ready</option>
                    <option value="processing">Processing</option>
                    <option value="failed">Failed</option>
                    <option value="quarantined">Quarantined</option>
                  </select>,
                )}
                {hasFormats &&
                  field(
                    'Format',
                    <select className={selectCls} value={state.format} onChange={(e) => onChange({ format: e.target.value })}>
                      <option value="">All formats</option>
                      {summary?.formats.map((f) => (
                        <option key={f.name} value={f.name}>
                          {f.name.toUpperCase()} ({f.count})
                        </option>
                      ))}
                    </select>,
                  )}
              </div>
              {(hasCameras || hasTags) && (
                <div className={cn('grid gap-2.5', hasCameras && hasTags && 'grid-cols-2')}>
                  {hasCameras &&
                    field(
                      'Camera',
                      <select className={selectCls} value={state.camera} onChange={(e) => onChange({ camera: e.target.value })}>
                        <option value="">All cameras</option>
                        {summary?.cameras.map((c) => (
                          <option key={`${c.make}|${c.model}`} value={`${c.make}|${c.model ?? ''}`}>
                            {[c.make, c.model].filter(Boolean).join(' ')} ({c.count})
                          </option>
                        ))}
                      </select>,
                    )}
                  {hasTags &&
                    field(
                      'Tag',
                      <select className={selectCls} value={state.tag} onChange={(e) => onChange({ tag: e.target.value })}>
                        <option value="">All tags</option>
                        {summary?.tags.map((t) => (
                          <option key={t.name} value={t.name}>
                            {t.name} ({t.count})
                          </option>
                        ))}
                      </select>,
                    )}
                </div>
              )}
              {hasCollections &&
                field(
                  'Collection',
                  <select className={selectCls} value={state.collection} onChange={(e) => onChange({ collection: e.target.value })}>
                    <option value="">All collections</option>
                    {collections.map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.title}
                        {c.private ? ' (private)' : ''} ({c.asset_count})
                      </option>
                    ))}
                  </select>,
                )}
              <div className="grid grid-cols-2 gap-2.5">
                {field('Uploaded from', <input type="date" className="h-9 w-full rounded-lg border border-line-strong bg-surface px-2 text-xs" value={state.from} onChange={(e) => onChange({ from: e.target.value })} />)}
                {field('Uploaded to', <input type="date" className="h-9 w-full rounded-lg border border-line-strong bg-surface px-2 text-xs" value={state.to} onChange={(e) => onChange({ to: e.target.value })} />)}
              </div>
              <label className="flex cursor-pointer items-center justify-between rounded-xl border border-line bg-paper/60 px-3 py-2 text-xs font-medium hover:bg-paper">
                <span className="flex items-center gap-2">
                  <Icon name="heart" className={cn('size-3.5', state.favorite ? 'fill-rose-600 text-rose-600' : 'text-muted')} />
                  Only favorites
                </span>
                <input type="checkbox" className="size-4 accent-brand-600" checked={state.favorite} onChange={(e) => onChange({ favorite: e.target.checked })} />
              </label>
              <div className="flex items-center justify-end gap-2 pt-1">
                <Button size="sm" variant="secondary" onClick={close}>
                  Done
                </Button>
              </div>
            </>
          )}
        </Menu>
        <label className="flex items-center gap-1.5 text-sm">
          <span className="text-xs font-medium text-muted">Sort</span>
          <select
            aria-label="Sort photos by"
            className="select-control h-9 rounded-xl border border-line-strong bg-surface pl-3 pr-9 text-sm font-medium text-ink transition-colors hover:border-muted/60"
            value={state.sort}
            onChange={(e) => onChange({ sort: e.target.value as DriveState['sort'] })}
          >
            {Object.entries(SORT_LABEL).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
        </label>
        {state.sort !== 'default' && (
          <Button size="sm" variant="secondary" aria-label={state.dir === 'asc' ? 'Ascending, switch to descending' : 'Descending, switch to ascending'} onClick={() => onChange({ dir: state.dir === 'asc' ? 'desc' : 'asc' })}>
            {state.dir === 'asc' ? '↑ A–Z' : '↓ Z–A'}
          </Button>
        )}
        <div role="group" aria-label="Layout" className="ml-auto flex items-center gap-0.5 rounded-xl border border-line bg-surface p-0.5">
          {LAYOUTS.map((l) => (
            <button
              key={l.key}
              type="button"
              aria-pressed={state.layout === l.key}
              aria-label={`${l.label} view`}
              title={`${l.label} view`}
              onClick={() => onChange({ layout: l.key })}
              className={cn(
                'grid h-8 w-8 place-items-center rounded-lg text-muted transition-colors',
                state.layout === l.key ? 'bg-brand-50 text-brand-700 shadow-xs' : 'hover:bg-paper hover:text-ink',
              )}
            >
              <Icon name={l.icon} className="size-4" />
            </button>
          ))}
        </div>
        {state.layout !== 'list' && (
          <label className="flex items-center gap-2 rounded-xl border border-line bg-surface px-2.5 h-9 text-xs text-muted">
            <span className="sr-only">Thumbnail size</span>
            <Icon name="grid" className="size-3.5 opacity-60" />
            <input
              type="range"
              min={0}
              max={2}
              step={1}
              value={(['s', 'm', 'l'] as Density[]).indexOf(state.size)}
              aria-label="Thumbnail size"
              aria-valuetext={{ s: 'Small', m: 'Medium', l: 'Large' }[state.size]}
              onChange={(e) => onChange({ size: (['s', 'm', 'l'] as Density[])[Number(e.target.value)] })}
              className="drive-size-range w-16"
            />
          </label>
        )}
      </div>
      {chips.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5" aria-label="Active filters">
          {chips.map((c) => (
            <button
              key={c.key}
              type="button"
              onClick={c.clear}
              className="inline-flex items-center gap-1.5 rounded-full border border-brand-600/25 bg-brand-50 px-2.5 py-1 text-xs font-medium text-brand-700 transition-colors hover:bg-brand-100"
            >
              <span>{c.label}</span>
              <Icon name="close" className="size-3" />
            </button>
          ))}
          <button type="button" onClick={onClearFilters} className="px-2 py-1 text-xs font-medium text-muted hover:text-ink hover:underline">
            Clear all
          </button>
        </div>
      )}
    </div>
  )
}
