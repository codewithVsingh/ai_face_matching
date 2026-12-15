import { Link } from 'react-router'
import { cn } from '../../lib/format'

export type CollectionCardData = { id: string; title: string; photo_count: number; cover_url: string | null }

const plural = (n: number) => `${n} photo${n === 1 ? '' : 's'}`

export function CollectionCard({ item, to }: { item: CollectionCardData; to?: string }) {
  const body = (
    <>
      {item.cover_url && <img src={item.cover_url} alt="" loading="lazy" />}
      <span className="guest-card-label" style={item.cover_url ? undefined : { background: 'none' }}>
        <span className="guest-serif block text-lg leading-tight">{item.title}</span>
        <span className="text-xs opacity-90">{plural(item.photo_count)}</span>
      </span>
    </>
  )
  const cls = cn('guest-card', !item.cover_url && 'guest-card-plain')
  // in the editor's preview there is nowhere to go: the same card, not a link
  return to ? (
    <Link to={to} className={cls}>
      {body}
    </Link>
  ) : (
    <div className={cls}>{body}</div>
  )
}

/** The collections a photographer chose to feature on the gallery home, in their order. */
export function FeaturedCollections({ items, linkFor }: { items: CollectionCardData[]; linkFor?: (id: string) => string }) {
  if (items.length === 0) return null
  return (
    <section aria-labelledby="featured-h">
      <h2 id="featured-h" className="guest-serif mb-3 text-2xl">
        Collections
      </h2>
      <ul className="gal-featured">
        {items.map((c) => (
          <li key={c.id}>
            <CollectionCard item={c} to={linkFor?.(c.id)} />
          </li>
        ))}
      </ul>
    </section>
  )
}
