import type { ReactNode } from 'react'
import type { CoverLayout } from '../../api/types'
import { Icon } from '../../components/ui'

type Props = {
  layout: CoverLayout
  /** the studio's name, shown small above the title */
  studio: string
  title: string
  when: string | null
  where: string | null
  /** the cover photo URL (a guest URL on the real page, a photographer thumb in the editor preview) */
  cover: string | null
  /** focal point percentages (0..100, default 50) */
  coverX?: number
  coverY?: number
  /** buttons or links: they are styled for the layout they sit in */
  actions?: ReactNode
  titleId?: string
}

function Meta({ when, where }: { when: string | null; where: string | null }) {
  if (!when && !where) return null
  return (
    <p className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-[15px] opacity-95">
      {when && (
        <span className="inline-flex items-center gap-1.5">
          <Icon name="calendar" className="size-4" /> {when}
        </span>
      )}
      {where && <span>{where}</span>}
    </p>
  )
}

/**
 * The top of a gallery home. One component for the real guest page AND the editor's preview, so what
 * the photographer sees while designing is what guests get. "full" keeps the original markup.
 */
export function GalleryHero({ layout, studio, title, when, where, cover, coverX = 50, coverY = 50, actions, titleId = 'event-title' }: Props) {
  const pos = { objectPosition: `${coverX}% ${coverY}%` }
  if (layout === 'full') {
    return (
      <section className="guest-hero" aria-labelledby={titleId}>
        {cover && <img src={cover} alt="" className="guest-hero-img" style={pos} fetchPriority="high" />}
        {cover && <div className="guest-hero-scrim" />}
        <div className="guest-hero-body">
          <p className="text-sm uppercase tracking-widest opacity-90">{studio}</p>
          <h1 id={titleId} className="mt-2">
            {title}
          </h1>
          <Meta when={when} where={where} />
          {actions && <div className="mt-5 flex flex-wrap gap-3">{actions}</div>}
        </div>
      </section>
    )
  }
  return (
    <section className={`gal-hero gal-hero--${layout}`} aria-labelledby={titleId}>
      {layout !== 'minimal' && cover && (
        <div className="gal-hero-photo">
          <img src={cover} alt="" style={pos} fetchPriority="high" />
        </div>
      )}
      <div className="gal-hero-copy">
        <p className="text-sm uppercase tracking-widest text-muted">{studio}</p>
        <h1 id={titleId} className="mt-2">
          {title}
        </h1>
        <Meta when={when} where={where} />
        {actions && <div className="gal-hero-actions">{actions}</div>}
      </div>
    </section>
  )
}
