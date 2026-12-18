import type { PortfolioContent, PortfolioState, PortfolioStatus, SocialKey } from '../../api/portfolio'
import { isHttps } from '../invitation/invitationModel'

export const LIMITS = { services: 12, galleries: 8, perGallery: 60, total: 300, testimonials: 12, people: 8, bio: 3000 }

export const SOCIAL_LABEL: Record<SocialKey, string> = {
  instagram: 'Instagram',
  facebook: 'Facebook',
  youtube: 'YouTube',
  x: 'X',
  linkedin: 'LinkedIn',
  tiktok: 'TikTok',
  pinterest: 'Pinterest',
}

export const STATUS: Record<PortfolioStatus, { label: string; tone: 'good' | 'warn' | 'neutral'; note: string }> = {
  draft: { label: 'Draft', tone: 'neutral', note: 'Nobody can see this yet. It is not published.' },
  published: { label: 'Published', tone: 'good', note: 'Your page is live at the address under Address and search.' },
  changes: { label: 'Published, with changes', tone: 'warn', note: 'Visitors still see the last published version until you publish again.' },
  unpublished: { label: 'Switched off', tone: 'neutral', note: 'The address shows “not available” until you publish again.' },
}

export function emptyContent(): PortfolioContent {
  return {
    v: 1,
    theme: 'classic',
    heading_font: 'theme',
    body_font: 'theme',
    accent: null,
    mode: 'theme',
    headline: '',
    tagline: '',
    photographer_name: '',
    bio: '',
    hero_asset_id: null,
    services: [],
    galleries: [],
    testimonials: [],
    people: [],
    contact: { show_email: false, show_phone: false, show_website: false, location_text: '', map_url: null },
    social: [],
    enquiry_title: '',
    enquiry_intro: '',
    watermark: false,
    seo: { title: '', description: '', image_asset_id: null },
  }
}

/** What the studio edits: the saved draft, else what was published, else a blank page. */
export const workingContent = (s: PortfolioState | undefined): PortfolioContent => ({ ...emptyContent(), ...(s?.draft ?? s?.published_content ?? {}) })

/** Every chosen photo once, in page order (the same rule the server uses for its photo count). */
export function photoIds(c: PortfolioContent): string[] {
  const out: string[] = []
  if (c.hero_asset_id) out.push(c.hero_asset_id)
  for (const g of c.galleries) out.push(...g.photo_ids)
  if (c.seo.image_asset_id) out.push(c.seo.image_asset_id)
  return [...new Set(out)]
}

/** Trim what the server trims, drop blank rows, so "unsaved changes" is not shown for tidying alone. */
export function tidy(c: PortfolioContent): PortfolioContent {
  const t = (s: string) => s.trim()
  return {
    ...c,
    headline: t(c.headline),
    tagline: t(c.tagline),
    photographer_name: t(c.photographer_name),
    bio: c.bio.replace(/\r\n?/g, '\n').trim(),
    services: c.services.map((s) => ({ title: t(s.title), text: t(s.text), from_text: t(s.from_text) })).filter((s) => s.title),
    galleries: c.galleries.map((g) => ({ ...g, title: t(g.title), text: t(g.text), captions: Object.fromEntries(Object.entries(g.captions ?? {}).map(([id, s]) => [id, t(s)]).filter(([id, s]) => s && g.photo_ids.includes(id))) })),
    testimonials: c.testimonials.map((x) => ({ ...x, quote: t(x.quote), name: t(x.name), detail: t(x.detail) })).filter((x) => x.quote || x.name),
    people: c.people.map((p) => ({ name: t(p.name), role: t(p.role), bio: t(p.bio) })).filter((p) => p.name),
    contact: { ...c.contact, location_text: t(c.contact.location_text), map_url: c.contact.map_url?.trim() || null },
    enquiry_title: t(c.enquiry_title),
    enquiry_intro: t(c.enquiry_intro),
    watermark: !!c.watermark,
    seo: { ...c.seo, title: t(c.seo.title), description: t(c.seo.description) },
  }
}

export const sameContent = (a: PortfolioContent, b: PortfolioContent) => JSON.stringify(a) === JSON.stringify(b)

/** A problem the server would refuse the draft for, found before the request. */
export function contentProblem(c: PortfolioContent): string | null {
  if (c.galleries.some((g) => !g.title.trim())) return 'Give every gallery a title (or remove it).'
  if (c.testimonials.some((x) => (x.quote.trim() || x.name.trim()) && !(x.quote.trim() && x.name.trim()))) return 'A testimonial needs both the words and the person’s name.'
  if (c.testimonials.some((x) => x.quote.trim() && !x.permission)) return 'Tick that each person agreed to be quoted, or remove the testimonial.'
  if (c.contact.map_url && c.contact.map_url.trim() && !isHttps(c.contact.map_url.trim())) return 'The map link must start with https://'
  if (photoIds(c).length > LIMITS.total) return `A portfolio can show at most ${LIMITS.total} photos.`
  return null
}

/** What stops publishing even when the draft can be saved. */
export function publishProblem(c: PortfolioContent, missing: string[]): string | null {
  if (!c.headline.trim()) return 'Give the page a headline before publishing.'
  if (missing.length) return `${missing.length} chosen photo${missing.length === 1 ? ' is' : 's are'} no longer available (hidden or in the trash). Remove them first.`
  return null
}

/** The look the shared gallery themes understand. */
export const lookOf = (c: PortfolioContent) => ({
  theme: c.theme,
  heading_font: c.heading_font,
  body_font: c.body_font,
  accent: c.accent,
  mode: c.mode,
})

/** Lower-case, hyphenated, the way the server wants a web address. */
export const slugify = (s: string) =>
  s
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '')
    .slice(0, 40)
