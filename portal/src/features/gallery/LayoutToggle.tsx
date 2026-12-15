import type { PhotoLayoutId } from '../../api/types'
import { Icon } from '../../components/ui'
import { cn } from '../../lib/format'
import { PHOTO_LAYOUTS } from './themes'

/** The guest's grid / masonry / editorial switch (only rendered when the photographer allows it). */
export function LayoutToggle({ layout, onChange }: { layout: PhotoLayoutId; onChange: (l: PhotoLayoutId) => void }) {
  return (
    <div role="group" aria-label="Photo layout" className="flex gap-1">
      {PHOTO_LAYOUTS.map((m) => (
        <button
          key={m.id}
          type="button"
          aria-pressed={layout === m.id}
          aria-label={`${m.label} layout`}
          title={m.blurb}
          onClick={() => onChange(m.id)}
          className={cn('grid size-11 place-items-center rounded-lg border', layout === m.id ? 'guest-on-ink' : 'border-line-strong bg-surface')}
        >
          <Icon name={m.id === 'grid' ? 'grid' : m.id === 'masonry' ? 'masonry' : 'panel'} className="size-5" />
        </button>
      ))}
    </div>
  )
}
