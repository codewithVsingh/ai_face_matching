import { publicPortfolioApi } from '../../api/portfolio'
import type { PublicPortfolio } from '../../api/portfolio'

export type Meta = { title: string; description: string; robots: string; canonical: string; image: string | null; jsonLd: object }

/** What the browser tab, link previews that run script, and search engines that read the page see. */
export function metaFor(p: PublicPortfolio, origin: string): Meta {
  const c = p.content
  const title = c.seo.title || [c.headline, p.studio.name].filter(Boolean).join(' | ') || p.studio.name
  const description = c.seo.description || c.tagline || c.bio.split(/\n/)[0]?.slice(0, 160) || `${p.studio.name}: photography portfolio`
  const canonical = `${origin}/p/${p.slug}`
  const image = c.seo.image_asset_id ? `${origin}${publicPortfolioApi.photo(p.slug, c.seo.image_asset_id, 'preview')}` : c.hero_asset_id ? `${origin}${publicPortfolioApi.photo(p.slug, c.hero_asset_id, 'preview')}` : null
  const sameAs = Object.entries(p.studio.social)
    .filter(([k]) => (c.social as string[]).includes(k))
    .map(([, u]) => u)
  const jsonLd = {
    '@context': 'https://schema.org',
    '@type': 'ProfessionalService',
    name: p.studio.name,
    description,
    url: canonical,
    ...(image ? { image } : {}),
    ...(p.studio.email ? { email: p.studio.email } : {}),
    ...(p.studio.phone ? { telephone: p.studio.phone } : {}),
    ...(c.contact.location_text ? { address: c.contact.location_text } : {}),
    ...(sameAs.length ? { sameAs } : {}),
  }
  return { title, description, robots: p.indexable ? 'index, follow' : 'noindex, nofollow', canonical, image, jsonLd }
}
