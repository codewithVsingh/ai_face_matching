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
    <label className="relative block min-w-44 flex-1 sm:max-w-xs">
      <span className="sr-only">Search file names</span>
      <Icon name="search" className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted" />
      <input
        type="search"
        value={text}
        onChange={(e) => setText(e.target.value)}
        placeholder="Search file names"
        className="h-10 w-full rounded-lg border border-line-strong bg-surface pl-9 pr-3 text-sm"
      />
    </label>
  )
}

const selectCls = 'h-9 w-full rounded-lg border border-line-strong bg-surface px-2 text-sm'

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
  const field = (label: string, el: React.ReactNode) => (
    <label className="block text-xs font-medium text-muted">
      {label}
      <span className="mt-1 block text-ink">{el}</span>
    </label>
  )
  return (
    <div role="toolbar" aria-label="Photo Drive tools" className="flex flex-wrap items-center gap-2">
      <SearchBox value={state.q} onCommit={(q) => onChange({ q })} />
      <Menu
        label={filters > 0 ? `Filters (${filters} active)` : 'Filters'}
        trigger={
          <span className="flex items-center gap-1.5 text-sm">
            <Icon name="filter" className="size-4" /> Filters{filters > 0 && <span className="rounded-full bg-brand-600 px-1.5 text-xs text-white">{filters}</span>}
          </span>
        }
        triggerClassName="h-10 rounded-lg border border-line-strong bg-surface px-3"
        panelClassName="w-72 space-y-3 p-3"
      >
        {() => (
          <>
            {field(
              'Status',
              <select className={selectCls} value={state.status} onChange={(e) => onChange({ status: e.target.value })}>
                <option value="">Any</option>
                <option value="ready">Ready</option>
                <option value="processing">Processing</option>
                <option value="failed">Failed</option>
                <option value="quarantined">Quarantined</option>
              </select>,
            )}
            {field(
              'Format',
              <select className={selectCls} value={state.format} onChange={(e) => onChange({ format: e.target.value })}>
                <option value="">Any</option>
                {summary?.formats.map((f) => (
                  <option key={f.name} value={f.name}>
                    {f.name.toUpperCase()} ({f.count})
                  </option>
                ))}
              </select>,
            )}
            {field(
              'Camera',
              <select className={selectCls} value={state.camera} onChange={(e) => onChange({ camera: e.target.value })}>
                <option value="">Any</option>
                {summary?.cameras.map((c) => (
                  <option key={`${c.make}|${c.model}`} value={`${c.make}|${c.model ?? ''}`}>
                    {[c.make, c.model].filter(Boolean).join(' ')} ({c.count})
                  </option>
                ))}
              </select>,
            )}
            {collections.length > 0 &&
              field(
                'Collection',
                <select className={selectCls} value={state.collection} onChange={(e) => onChange({ collection: e.target.value })}>
                  <option value="">Any</option>
                  {collections.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.title}
                      {c.private ? ' (private)' : ''} ({c.asset_count})
                    </option>
                  ))}
                </select>,
              )}
            {field(
              'Tag',
              <select className={selectCls} value={state.tag} onChange={(e) => onChange({ tag: e.target.value })}>
                <option value="">Any</option>
                {summary?.tags.map((t) => (
                  <option key={t.name} value={t.name}>
                    {t.name} ({t.count})
                  </option>
                ))}
              </select>,
            )}
            <div className="grid grid-cols-2 gap-2">
              {field('Uploaded from', <input type="date" className={selectCls} value={state.from} onChange={(e) => onChange({ from: e.target.value })} />)}
              {field('Uploaded to', <input type="date" className={selectCls} value={state.to} onChange={(e) => onChange({ to: e.target.value })} />)}
            </div>
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={state.favorite} onChange={(e) => onChange({ favorite: e.target.checked })} /> Favorites only
            </label>
            <Button size="sm" variant="ghost" onClick={onClearFilters} disabled={filters === 0 && !state.q}>
              Clear filters
            </Button>
          </>
        )}
      </Menu>
      <label className="flex items-center gap-1.5 text-sm">
        <span className="text-muted">Sort</span>
        <select
          aria-label="Sort photos by"
          className="h-10 rounded-lg border border-line-strong bg-surface px-2 text-sm"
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
      <div role="group" aria-label="Layout" className="ml-auto flex overflow-hidden rounded-lg border border-line-strong">
        {LAYOUTS.map((l) => (
          <button
            key={l.key}
            type="button"
            aria-pressed={state.layout === l.key}
            aria-label={`${l.label} view`}
            title={`${l.label} view`}
            onClick={() => onChange({ layout: l.key })}
            className={cn('grid h-10 w-10 place-items-center bg-surface', state.layout === l.key && 'bg-brand-50 text-brand-700')}
          >
            <Icon name={l.icon} className="size-4" />
          </button>
        ))}
      </div>
      {state.layout !== 'list' && (
        <label className="flex items-center gap-1.5 text-sm">
          <span className="sr-only">Thumbnail size</span>
          <input
            type="range"
            min={0}
            max={2}
            step={1}
            value={(['s', 'm', 'l'] as Density[]).indexOf(state.size)}
            aria-label="Thumbnail size"
            aria-valuetext={{ s: 'Small', m: 'Medium', l: 'Large' }[state.size]}
            onChange={(e) => onChange({ size: (['s', 'm', 'l'] as Density[])[Number(e.target.value)] })}
            className="w-20"
          />
        </label>
      )}
    </div>
  )
}
