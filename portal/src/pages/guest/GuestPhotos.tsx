import { useMemo, useState } from 'react'
import type { GuestAsset } from '../../api/types'
import { Lightbox } from '../../components/Lightbox'
import type { LightboxItem } from '../../components/Lightbox'
import { PhotoGrid } from '../../components/PhotoGrid'
import { buttonClass } from '../../components/ui'
import { cn } from '../../lib/format'
import { useToggleFavorite } from './hooks'

type Props = { items: GuestAsset[]; label: string; onNearEnd?: () => void }

/** Grid + viewer used by the gallery, "my photos" and favourites. */
export function GuestPhotos({ items, label, onNearEnd }: Props) {
  const [open, setOpen] = useState<number | null>(null)
  const fav = useToggleFavorite()
  const lightbox: LightboxItem[] = useMemo(
    () => items.map((a, i) => ({ id: a.id, src: a.preview_url, alt: `Photo ${i + 1} of ${items.length}` })),
    [items],
  )
  const current = open !== null ? items[open] : undefined

  return (
    <>
      <PhotoGrid<GuestAsset>
        label={label}
        items={items}
        getKey={(a) => a.id}
        onNearEnd={onNearEnd}
        minTile={150}
        renderTile={(a, i) => (
          <div className="group relative aspect-square overflow-hidden rounded-lg bg-line">
            <button type="button" onClick={() => setOpen(i)} aria-label={`Open photo ${i + 1}${a.favorite ? ', favourite' : ''}`} className="absolute inset-0 size-full">
              <img src={a.thumb_url} alt="" loading="lazy" decoding="async" className="size-full object-cover" />
            </button>
            <button
              type="button"
              onClick={() => fav.mutate({ id: a.id, on: !a.favorite })}
              aria-pressed={a.favorite}
              aria-label={a.favorite ? `Remove photo ${i + 1} from favourites` : `Add photo ${i + 1} to favourites`}
              className={cn(
                'absolute right-1.5 top-1.5 grid size-9 place-items-center rounded-full text-lg shadow',
                a.favorite ? 'bg-white text-brand-600' : 'bg-black/35 text-white opacity-90 hover:bg-black/55',
              )}
            >
              <span aria-hidden="true">{a.favorite ? '♥' : '♡'}</span>
            </button>
          </div>
        )}
      />
      <Lightbox
        items={lightbox}
        index={open !== null && current ? open : null}
        onIndexChange={setOpen}
        onClose={() => setOpen(null)}
        actions={() =>
          current && (
            <>
              <button
                type="button"
                aria-pressed={current.favorite}
                onClick={() => fav.mutate({ id: current.id, on: !current.favorite })}
                className="h-10 rounded-lg bg-white/10 px-4 text-sm font-medium hover:bg-white/20"
              >
                {current.favorite ? '♥ Favourite' : '♡ Favourite'}
              </button>
              {current.download_url && (
                <a href={current.download_url} download className={buttonClass('secondary', 'sm', 'h-10 !bg-white/10 !text-white !border-0 hover:!bg-white/20')}>
                  Download
                </a>
              )}
            </>
          )
        }
      />
    </>
  )
}
