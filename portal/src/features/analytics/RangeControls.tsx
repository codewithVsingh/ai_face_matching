import type { AnalyticsGrain } from '../../api/types'
import { addDays, daysBetween, deviceZone, GRAINS, PRESETS, rangeFor, todayIn, type RangeState, type Preset } from './model'

export function RangeControls({ value, onChange, workspaceZone }: { value: RangeState; onChange: (r: RangeState) => void; workspaceZone?: string }) {
  const zone = value.tz ?? workspaceZone ?? deviceZone()
  const days = daysBetween(value.first, value.last)
  const set = (patch: Partial<RangeState>) => onChange({ ...value, ...patch })
  const pick = (p: Preset) => {
    if (p === 'custom') return set({ preset: p })
    set({ preset: p, ...rangeFor(p, zone) })
  }
  const today = todayIn(zone)
  return (
    <div className="analytics-controls flex flex-wrap items-end gap-3" role="group" aria-label="Date range">
      <div className="flex flex-wrap gap-1.5" role="radiogroup" aria-label="Period">
        {PRESETS.map((p) => (
          <button
            key={p.id}
            type="button"
            role="radio"
            aria-checked={value.preset === p.id}
            onClick={() => pick(p.id)}
            className={value.preset === p.id ? 'rounded-full bg-ink px-3.5 py-1.5 text-sm text-white' : 'rounded-full border border-line px-3.5 py-1.5 text-sm'}
          >
            {p.label}
          </button>
        ))}
      </div>
      {value.preset === 'custom' && (
        <div className="flex flex-wrap items-end gap-2">
          <label className="text-sm">
            <span className="mb-1 block text-muted">From</span>
            <input type="date" className="rounded-lg border border-line bg-surface px-2 py-1.5" value={value.first} max={value.last} onChange={(e) => e.target.value && set({ first: e.target.value })} />
          </label>
          <label className="text-sm">
            <span className="mb-1 block text-muted">To</span>
            <input type="date" className="rounded-lg border border-line bg-surface px-2 py-1.5" value={value.last} min={value.first} max={addDays(today, 0)} onChange={(e) => e.target.value && set({ last: e.target.value })} />
          </label>
        </div>
      )}
      <label className="text-sm">
        <span className="mb-1 block text-muted">Group by</span>
        <select className="select-control rounded-lg border border-line-strong bg-surface py-1.5 pl-3 pr-9" value={value.grain ?? 'auto'} onChange={(e) => set({ grain: e.target.value === 'auto' ? null : (e.target.value as AnalyticsGrain) })}>
          <option value="auto">Automatic</option>
          {GRAINS.map((g) => (
            <option key={g.id} value={g.id} disabled={g.id === 'hour' && days > 31}>
              {g.label}
              {g.id === 'hour' && days > 31 ? ' (31 days at most)' : ''}
            </option>
          ))}
        </select>
      </label>
      <label className="text-sm">
        <span className="mb-1 block text-muted">Time zone</span>
        <select className="select-control rounded-lg border border-line-strong bg-surface py-1.5 pl-3 pr-9" value={value.tz ?? ''} onChange={(e) => set({ tz: e.target.value || null })}>
          <option value="">Workspace default{workspaceZone ? ` (${workspaceZone})` : ''}</option>
          <option value={deviceZone()}>This device ({deviceZone()})</option>
          <option value="UTC">UTC</option>
        </select>
      </label>
    </div>
  )
}
