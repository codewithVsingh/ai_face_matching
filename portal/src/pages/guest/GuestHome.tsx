import { Link, Navigate } from 'react-router'
import { Icon } from '../../components/ui'
import { FeaturedCollections } from '../../features/gallery/FeaturedCollections'
import { GalleryHero } from '../../features/gallery/GalleryHero'
import { useGalleryLook } from '../../features/gallery/layouts'
import { AlertsCard } from '../../features/guest/AlertsCard'
import { LeadCard } from '../../features/guest/LeadCard'
import { formatDate } from '../../lib/format'
import { useGuestSession } from '../../lib/session'
import { useGuestCollections, useGuestHighlights } from './hooks'

const safeHref = (u: string) => (/^https?:\/\//i.test(u) ? u : null)
const label = (k: string) => k.charAt(0).toUpperCase() + k.slice(1)

/** Event landing page: everything on it comes from the event and the studio record. */
export default function GuestHome() {
  const s = useGuestSession().data
  const hl = useGuestHighlights()
  const look = useGalleryLook()
  const sets = useGuestCollections()
  if (!s) return null
  // a client's proofing link opens straight into choosing photos
  if (s.proofing) return <Navigate to="/guest/proofing" replace />
  // a quick-share link opens straight onto its one photo
  if (s.access.photo_scoped) return <Navigate to="/guest/albums/all" replace />
  const canFind = s.face_search.available && !s.access.preview
  const when = look.show_date && s.event.event_date ? formatDate(s.event.event_date) : null
  const where = look.show_location ? s.event.location : null
  const about = look.description ?? s.event.description
  // featured collections: the photographer's order, only those this link can open (the server filters too)
  const featured = look.featured_collection_ids
    .map((id) => sets.data?.find((c) => c.id === id))
    .filter((c): c is NonNullable<typeof c> => !!c)
  const links = Object.entries(s.studio.social_links).filter(([, v]) => safeHref(v))
  const site = s.studio.website && safeHref(s.studio.website)
  const steps = canFind
    ? [
        ['Take a selfie', 'Agree to face matching, then use the camera or upload a photo. It is used once and discarded.'],
        ['See your photos', 'We search only this event and show the photos that match. Browse the albums too, matching can miss some.'],
        [s.can_download ? 'Save or share' : 'Keep your favourites', s.can_download ? 'Download one photo or a ZIP of the ones you pick.' : 'Tap the heart on any photo to keep it for this visit.'],
      ]
    : [
        ['Open an album', 'Photos are organised by the photographer. Scroll or swipe through them.'],
        ['Pick your favourites', 'Tap the heart on any photo to keep it for this visit.'],
        [s.can_download ? 'Save or share' : 'Enjoy the gallery', s.can_download ? 'Download one photo or a ZIP of the ones you pick.' : 'The photographer has not enabled downloads on this link.'],
      ]
  return (
    <div>
      <GalleryHero
        layout={look.cover_layout}
        studio={s.studio.name}
        title={look.headline ?? s.event.name}
        when={when}
        where={where}
        cover={s.event.cover_url}
        coverX={look.cover_x}
        coverY={look.cover_y}
        actions={
          <>
            {canFind ? (
              <Link to="/guest/find" className="guest-btn-light">
                <Icon name="user" className="size-5" /> Find my photos
              </Link>
            ) : (
              <Link to="/guest/albums/all" className="guest-btn-light">
                <Icon name="photo" className="size-5" /> Browse photos
              </Link>
            )}
            <Link to="/guest/albums" className="guest-btn-ghost-light">
              <Icon name="folder" className="size-5" /> Browse albums
            </Link>
          </>
        }
      />

      <div className="guest-page space-y-10">
        {s.access.collection_scoped && s.access.collection_title && (
          <p className="text-sm text-muted">This link opens one collection: “{s.access.collection_title}”.</p>
        )}
        {about && <p className="guest-serif max-w-2xl whitespace-pre-line text-lg leading-relaxed">{about}</p>}

        <FeaturedCollections items={featured} linkFor={(id) => `/guest/collections/${id}`} />

        {s.highlights_count > 0 && hl.data && hl.data.items.length > 0 && (
          <section aria-labelledby="hl-h">
            <div className="mb-3 flex items-end justify-between">
              <h2 id="hl-h" className="guest-serif text-2xl">Highlights</h2>
              <Link to="/guest/highlights" className="text-sm underline">See all</Link>
            </div>
            <ul className="flex snap-x gap-2 overflow-x-auto pb-2" aria-label="Highlight photos">
              {hl.data.items.slice(0, 8).map((a) => (
                <li key={a.id} className="w-40 shrink-0 snap-start">
                  <Link to="/guest/highlights" aria-label="Open highlights" className="block overflow-hidden rounded-lg">
                    <img src={a.thumb_url} alt="" loading="lazy" className="aspect-[4/5] w-full object-cover" />
                  </Link>
                </li>
              ))}
            </ul>
          </section>
        )}

        <section aria-labelledby="how-h">
          <h2 id="how-h" className="guest-serif text-2xl">How it works</h2>
          <ol className="mt-4 grid gap-4 sm:grid-cols-3">
            {steps.map(([t, d], i) => (
              <li key={t} className="border-t border-line-strong pt-3">
                <span className="guest-serif text-brand-600 text-2xl">{i + 1}</span>
                <h3 className="mt-1 font-semibold">{t}</h3>
                <p className="mt-1 text-sm leading-relaxed text-muted">{d}</p>
              </li>
            ))}
          </ol>
        </section>

        <AlertsCard />
        <LeadCard />

        <section aria-labelledby="studio-h" className="rounded-2xl border border-line bg-surface p-5">
          <h2 id="studio-h" className="guest-serif text-xl">Photos by {s.studio.name}</h2>
          {(site || links.length > 0) && (
            <ul className="mt-3 flex flex-wrap gap-x-5 gap-y-1 text-[15px]">
              {site && (
                <li>
                  <a href={site} target="_blank" rel="noopener noreferrer" className="underline">Website</a>
                </li>
              )}
              {links.map(([k, v]) => (
                <li key={k}>
                  <a href={v} target="_blank" rel="noopener noreferrer" className="underline">{label(k)}</a>
                </li>
              ))}
            </ul>
          )}
          <p className="mt-3 text-sm text-muted">
            <Link to="/guest/help" className="underline">Help &amp; privacy</Link> explains how your photos and selfie are handled.
          </p>
        </section>
      </div>
    </div>
  )
}
