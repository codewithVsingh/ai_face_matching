import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useEffect, useMemo, useRef, useState } from 'react'
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router'
import { guest } from '../../api/guest'
import { useGalleryFonts } from '../../features/gallery/fonts'
import { galleryStyle, resolveBody, resolveHeading } from '../../features/gallery/themes'
import { NewPhotosBanner } from '../../features/guest/NewPhotosBanner'
import { LeadGate } from '../../features/guest/LeadGate'
import { SponsorBand } from '../../features/guest/SponsorBand'
import { registerGuestShell, useGuestManifest } from '../../features/guest/pwa'
import { useGuestSession } from '../../lib/session'
import { Icon, Logo, type IconName } from '../ui'
import { APP_NAME } from '../../lib/brand'

type Item = { to: string; label: string; icon: IconName; end?: boolean }

/** What the guest can actually use on this link: nothing is listed unless it works. */
export function guestNav(s: NonNullable<ReturnType<typeof useGuestSession>['data']>): Item[] {
  // a client's proofing link is for choosing photos: the selection comes first and the session-only heart is not offered
  if (s.proofing) {
    const items: Item[] = [{ to: '/guest/proofing', label: 'My selection', icon: 'check' }]
    if (s.can_download) items.push({ to: '/guest/downloads', label: 'Downloads', icon: 'download' })
    if (s.access.kind === 'password') items.push({ to: '/guest/access', label: 'Private access', icon: 'lock' })
    items.push({ to: '/guest/help', label: 'Help & privacy', icon: 'help' })
    return items
  }
  // a quick-share link opens one photo: no home page, albums or collections to wander into
  if (s.access.photo_scoped) {
    const items: Item[] = [{ to: '/guest/albums/all', label: 'Photo', icon: 'photo' }]
    if (s.can_download) items.push({ to: '/guest/downloads', label: 'Downloads', icon: 'download' })
    items.push({ to: '/guest/access', label: 'Private access', icon: 'lock' }, { to: '/guest/help', label: 'Help & privacy', icon: 'help' })
    return items
  }
  const items: Item[] = [{ to: '/guest', label: 'Event home', icon: 'home', end: true }]
  if (s.face_search.available && !s.access.preview) items.push({ to: '/guest/find', label: 'My photos', icon: 'user' })
  items.push({ to: '/guest/albums', label: 'Albums', icon: 'folder' })
  if (s.highlights_count > 0) items.push({ to: '/guest/highlights', label: 'Highlights', icon: 'star' })
  // a link made for one collection opens straight into it: the list is only for wider links
  if ((s.collections_count ?? 0) > 0 && !s.access.collection_scoped) items.push({ to: '/guest/collections', label: 'Collections', icon: 'panel' })
  items.push({ to: '/guest/favorites', label: 'Favourites', icon: 'eye' })
  if (s.upload_allowed) items.push({ to: '/guest/add', label: 'Add photos', icon: 'upload' })
  if (s.can_download) items.push({ to: '/guest/downloads', label: 'Downloads', icon: 'download' })
  if (s.access.kind === 'password' || s.access.album_scoped || s.access.collection_scoped) items.push({ to: '/guest/access', label: 'Private access', icon: 'lock' })
  items.push({ to: '/guest/help', label: 'Help & privacy', icon: 'help' })
  return items
}

function StudioMark({ name, logo }: { name: string; logo: string | null }) {
  return (
    <span className="flex min-w-0 items-center gap-2">
      {logo ? (
        <img src={logo} alt="" className="size-8 shrink-0 rounded-full object-cover" />
      ) : (
        <span aria-hidden="true" className="guest-serif grid size-8 shrink-0 place-items-center rounded-full bg-brand-50 text-sm font-semibold">
          {name.slice(0, 1).toUpperCase()}
        </span>
      )}
      <span className="truncate text-sm font-medium">{name}</span>
    </span>
  )
}

export function GuestLayout() {
  const session = useGuestSession()
  const qc = useQueryClient()
  const navigate = useNavigate()
  const location = useLocation()
  const [more, setMore] = useState(false)
  const sheet = useRef<HTMLDialogElement>(null)
  const s = session.data
  useGuestManifest()
  useEffect(() => {
    registerGuestShell()
  }, [])

  const leave = useMutation({
    mutationFn: guest.exit,
    onSettled: () => {
      qc.removeQueries({ queryKey: ['guest'] })
      navigate('/guest/ended', { replace: true, state: { left: true } })
    },
  })

  // the "More" sheet is a native dialog; close it whenever the page changes
  useEffect(() => {
    setMore(false)
  }, [location.pathname])
  useEffect(() => {
    const d = sheet.current
    if (!d) return
    if (more && !d.open) d.showModal()
    if (!more && d.open) d.close()
  }, [more])

  const nav = useMemo(() => (s ? guestNav(s) : []), [s])
  const look = useMemo(() => (s ? galleryStyle(s.design, s.studio.brand_color) : undefined), [s])
  // the families this gallery's design asks for are fetched from our own server, only when used
  useGalleryFonts(s?.design ? resolveHeading(s.design) : null, s?.design ? resolveBody(s.design) : null)
  if (!s) return null
  // the studio asks for details before the gallery opens (Phase 27)
  if (s.lead_gate) return <LeadGate session={s} onLeave={() => leave.mutate()} />
  const primary = nav.slice(0, 4)
  const rest = nav.slice(4)
  const studioName = s.studio.name

  return (
    <div
      className={s.view_only ? 'guest-root guest-view-only' : 'guest-root'}
      style={look?.style}
      {...look?.attrs}
      // view only deters casual saving of a photo (right-click, long-press); it cannot stop a screenshot
      onContextMenu={(e) => {
        if (s.view_only && (e.target as HTMLElement).tagName === 'IMG') e.preventDefault()
      }}
    >
      <a href="#main" className="sr-only-focusable guest-on-ink fixed left-3 top-3 z-50 rounded px-3 py-2">
        Skip to content
      </a>
      {s.platform_badge !== false && (
        <header className="guest-brand-bar" aria-label={APP_NAME}>
          <Logo className="size-6 shrink-0" />
          <span className="font-display text-base font-semibold tracking-tight">{APP_NAME}</span>
        </header>
      )}
      {s.access.preview && (
        <div className="guest-preview-bar" role="status">
          <span>
            <strong>{s.access.design_draft ? 'Draft preview.' : 'Preview.'}</strong>{' '}
            {s.access.design_draft ? 'This is the unpublished design: guests do not see it until you publish' : 'This is how guests see the event'}
            {s.access.album_scoped ? ' through an album link' : ''}
            {s.access.collection_scoped ? ' through a collection link' : ''}
            {s.access.photo_scoped ? ' through a one-photo link' : ''}. Nothing you do here counts as guest activity.
          </span>
          <button type="button" className="underline" onClick={() => leave.mutate()}>
            Close preview
          </button>
        </div>
      )}
      <div className="guest-shell">
        <aside className="guest-side" aria-label="Event navigation">
          <div>
            <StudioMark name={studioName} logo={s.studio.logo_url} />
            <p className="guest-serif mt-4 text-xl font-medium leading-snug">{s.event.name}</p>
          </div>
          <nav aria-label="Event sections" className="flex flex-col gap-1">
            {nav.map((i) => (
              <NavLink key={i.to} to={i.to} end={i.end} className="guest-nav-link">
                <Icon name={i.icon} className="size-5" /> {i.label}
              </NavLink>
            ))}
          </nav>
          <div className="mt-auto pt-4">
            <button type="button" className="guest-nav-link w-full" onClick={() => leave.mutate()} disabled={leave.isPending}>
              <Icon name="logout" className="size-5" /> Leave this event
            </button>
          </div>
        </aside>

        <div className="min-w-0">
          <header className="guest-top">
            <StudioMark name={studioName} logo={s.studio.logo_url} />
            <span className="truncate text-xs text-muted">{s.event.name}</span>
          </header>
          <main id="main" className="guest-main">
            <NewPhotosBanner />
            <Outlet />
            <SponsorBand />
          </main>
        </div>
      </div>

      <nav aria-label="Event sections" className="guest-tabs">
        {primary.map((i) => (
          <NavLink key={i.to} to={i.to} end={i.end} className="guest-tab">
            <Icon name={i.icon} className="size-6" />
            <span>{i.label === 'Event home' ? 'Home' : i.label === 'Help & privacy' ? 'Help' : i.label}</span>
          </NavLink>
        ))}
        <button type="button" className="guest-tab" aria-haspopup="dialog" onClick={() => setMore(true)}>
          <Icon name="more" className="size-6" />
          <span>More</span>
        </button>
      </nav>
      <dialog ref={sheet} className="guest-sheet" aria-label="More" onClose={() => setMore(false)} onClick={(e) => e.target === e.currentTarget && setMore(false)}>
          {rest.map((i) => (
            <NavLink key={i.to} to={i.to} end={i.end}>
              <Icon name={i.icon} className="size-5" /> {i.label}
            </NavLink>
          ))}
          <button type="button" className="guest-sheet-link" onClick={() => leave.mutate()}>
            <Icon name="logout" className="size-5" /> Leave this event
          </button>
      </dialog>
    </div>
  )
}
