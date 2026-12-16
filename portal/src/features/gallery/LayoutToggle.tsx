import type { PhotoLayoutId } from '../../api/types'
import { Icon } from '../../components/ui'
import { cn } from '../../lib/format'
import { useGalleryLook } from './layouts'
import { PHOTO_LAYOUTS } from './themes'

/** The guest's grid / masonry / editorial switch (only rendered when the photographer allows it). */
export function LayoutToggle({ layout, onChange }: { layout: PhotoLayoutId; onChange: (l: PhotoLayoutId) => void }) {
  // "sessions" is part of a conference design: it is offered only to galleries designed with it
  const sessions = useGalleryLook().photo_layout === 'sessions'
  return (
    <div role="group" aria-label="Photo layout" className="flex gap-1">
      {PHOTO_LAYOUTS.filter((m) => m.id !== 'sessions' || sessions).map((m) => (
        <button
          key={m.id}
          type="button"
          aria-pressed={layout === m.id}
          aria-label={`${m.label} layout`}
          title={m.blurb}
          onClick={() => onChange(m.id)}
          className={cn('grid size-11 place-items-center rounded-lg border', layout === m.id ? 'guest-on-ink' : 'border-line-strong bg-surface')}
        >
          <Icon name={m.id === 'grid' ? 'grid' : m.id === 'masonry' ? 'masonry' : m.id === 'sessions' ? 'list' : 'panel'} className="size-5" />
        </button>
      ))}
    </div>
  )
}
