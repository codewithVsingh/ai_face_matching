/** Working title. Keep in step with portal/src/lib/brand.ts and portal/index.html. */
export const SITE_NAME = 'EventLens'

const PORTAL = (import.meta.env.PUBLIC_PORTAL_URL || 'http://localhost:5173').replace(/\/+$/, '')

/**
 * The only door from this site into the product. Every "Sign in" / "Get started" button must go
 * through here, so the website never needs to know anything about the portal's internals.
 */
export function portalUrl(path = '/'): string {
  return PORTAL + (path.startsWith('/') ? path : `/${path}`)
}

/** Empty until the owner provides a real address (never hard-code a personal one). */
export const CONTACT_EMAIL: string = (import.meta.env.PUBLIC_CONTACT_EMAIL || '').trim()

export const NAV = [
  { href: '/features/', label: 'Features' },
  { href: '/how-it-works/', label: 'How it works' },
  { href: '/privacy/', label: 'Privacy' },
  { href: '/faq/', label: 'FAQ' },
  { href: '/contact/', label: 'Contact' },
] as const

export const AUDIENCES = [
  { href: '/for-photographers/', label: 'For photographers', detail: 'From upload to final delivery.' },
  { href: '/for-event-organisers/', label: 'For event organisers', detail: 'A clear route for every attendee.' },
] as const

export const INDEXING_ENABLED = __SITE_INDEXING_ENABLED__
