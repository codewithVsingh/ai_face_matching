import { useMemo, useState } from 'react'
import type { ReactNode } from 'react'
import type { PortfolioContent, SocialKey } from '../../api/portfolio'
import { Lightbox } from '../../components/Lightbox'
import { APP_NAME } from '../../lib/brand'
import { useGalleryFonts } from '../gallery/fonts'
import { DEFAULT_LOOK, galleryStyle, resolveBody, resolveHeading } from '../gallery/themes'
import { isHttps } from '../invitation/invitationModel'
import { SOCIAL_LABEL, lookOf } from './model'

export type PublicStudioInfo = {
  name: string
  brand_color: string | null
  email: string | null
  phone: string | null
  website: string | null
  social: Record<string, string>
}

type Props = {
  content: PortfolioContent
  studio: PublicStudioInfo
  /** where the logo comes from; null = no logo */
  logoSrc: string | null
  /** where a chosen photo comes from: the public address for visitors, the studio's own address in the editor */
  photoSrc: (assetId: string, size: 'thumb' | 'preview') => string
  /** the enquiry card */
  children?: ReactNode
  /** inside the editor: links do not navigate, and the headline is not the page's main heading */
  preview?: boolean
}

const paragraphs = (s: string) => s.split(/\n{2,}/).map((p) => p.trim()).filter(Boolean)

/**
 * The portfolio page: one component for the public address and for the editor's preview, so what the studio
 * sees is what a visitor gets. It is laid out with container queries (not screen widths), which is what makes the
 * 390 / 820 / 1280 preview honest. No script from anywhere else, no map, no analytics, no tracking.
 */
export function PortfolioView({ content: c, studio, logoSrc, photoSrc, children, preview }: Props) {
  const look = useMemo(() => ({ ...DEFAULT_LOOK, ...lookOf(c) }), [c])
  const { attrs, style } = galleryStyle(look, studio.brand_color)
  useGalleryFonts(resolveHeading(look), resolveBody(look))
  const [open, setOpen] = useState<number | null>(null)

  const flat = useMemo(
    () => c.galleries.flatMap((g) => g.photo_ids.map((id, i) => ({ id, src: photoSrc(id, 'preview'), alt: g.captions?.[id] || `${g.title}, photo ${i + 1} of ${g.photo_ids.length}` }))),
    [c.galleries, photoSrc],
  )
  const offset = (gi: number) => c.galleries.slice(0, gi).reduce((n, g) => n + g.photo_ids.length, 0)

  const H1 = preview ? 'h2' : 'h1'
  const name = c.photographer_name || studio.name
  const links = (Object.entries(studio.social) as [SocialKey, string][]).filter(([k, u]) => c.social.includes(k) && isHttps(u))
  const hasContact = !!(studio.email || studio.phone || studio.website || c.contact.location_text || c.contact.map_url || links.length)
  const nav = [
    c.galleries.length > 0 && { id: 'pf-work', label: 'Work' },
    (c.bio || c.people.length > 0) && { id: 'pf-about', label: 'About' },
    c.services.length > 0 && { id: 'pf-services', label: 'Services' },
    c.testimonials.length > 0 && { id: 'pf-reviews', label: 'Kind words' },
    hasContact && { id: 'pf-contact', label: 'Contact' },
    children && { id: 'pf-enquire', label: 'Enquire' },
  ].filter(Boolean) as { id: string; label: string }[]
  const go = (id: string) => (preview ? undefined : { href: `#${id}` })

  return (
    <div className="guest-root pf-root" style={style} {...attrs}>
      <header className="pf-bar">
        <div className="pf-bar-in">
          <span className="pf-brand">
            {logoSrc && <img src={logoSrc} alt="" className="pf-logo" />}
            <span className="pf-brand-name">{studio.name}</span>
          </span>
          {nav.length > 0 && (
            <nav aria-label={preview ? 'Page sections (sample)' : 'Page sections'} className="pf-nav">
              {nav.map((n) =>
                preview ? (
                  <span key={n.id}>{n.label}</span>
                ) : (
                  <a key={n.id} {...go(n.id)}>
                    {n.label}
                  </a>
                ),
              )}
            </nav>
          )}
        </div>
      </header>

      <main>
        <section className={c.hero_asset_id ? 'pf-hero pf-hero-photo' : 'pf-hero'} aria-label="Introduction">
          {c.hero_asset_id && <img className="pf-hero-img" src={photoSrc(c.hero_asset_id, 'preview')} alt="" decoding="async" />}
          <div className="pf-hero-text">
            <p className="pf-eyebrow">{name}</p>
            <H1 className="pf-headline">{c.headline || 'Your headline goes here'}</H1>
            {c.tagline && <p className="pf-tagline">{c.tagline}</p>}
            {children && (
              <p className="pf-cta">
                {preview ? <span className="pf-btn">Ask about my work</span> : <a className="pf-btn" href="#pf-enquire">Ask about my work</a>}
              </p>
            )}
          </div>
        </section>

        {c.galleries.length > 0 && (
          <section id="pf-work" className="pf-section" aria-labelledby="pf-work-h">
            <h2 id="pf-work-h" className="pf-h2">Selected work</h2>
            {c.galleries.map((g, gi) => (
              <div key={g.id} className="pf-gallery">
                <h3 className="pf-h3">{g.title}</h3>
                {g.text && <p className="pf-lead">{g.text}</p>}
                <ul className="pf-grid" aria-label={`${g.title}: photos`}>
                  {g.photo_ids.map((id, i) => (
                    <li key={id}>
                      <button type="button" className="pf-tile" aria-label={`Open photo ${i + 1} of ${g.photo_ids.length} in ${g.title}${g.captions?.[id] ? `: ${g.captions[id]}` : ''}`} onClick={() => setOpen(offset(gi) + i)}>
                        <img src={photoSrc(id, 'thumb')} alt="" loading="lazy" decoding="async" />
                      </button>
                      {g.captions?.[id] && <p className="pf-cap">{g.captions[id]}</p>}
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </section>
        )}

        {(c.bio || c.people.length > 0) && (
          <section id="pf-about" className="pf-section" aria-labelledby="pf-about-h">
            <h2 id="pf-about-h" className="pf-h2">About</h2>
            {c.bio && (
              <div className="pf-prose">
                {c.photographer_name && <h3 className="pf-h3">{c.photographer_name}</h3>}
                {paragraphs(c.bio).map((p, i) => (
                  <p key={i}>{p}</p>
                ))}
              </div>
            )}
            {c.people.length > 0 && (
              <ul className="pf-people" aria-label="The team">
                {c.people.map((p, i) => (
                  <li key={i} className="pf-card">
                    <p className="pf-card-title">{p.name}</p>
                    {p.role && <p className="pf-card-meta">{p.role}</p>}
                    {p.bio && <p className="pf-card-text">{p.bio}</p>}
                  </li>
                ))}
              </ul>
            )}
          </section>
        )}

        {c.services.length > 0 && (
          <section id="pf-services" className="pf-section" aria-labelledby="pf-services-h">
            <h2 id="pf-services-h" className="pf-h2">Services</h2>
            <ul className="pf-services">
              {c.services.map((s, i) => (
                <li key={i} className="pf-card">
                  <p className="pf-card-title">{s.title}</p>
                  {s.from_text && <p className="pf-card-meta">{s.from_text}</p>}
                  {s.text && <p className="pf-card-text">{s.text}</p>}
                </li>
              ))}
            </ul>
          </section>
        )}

        {c.testimonials.length > 0 && (
          <section id="pf-reviews" className="pf-section" aria-labelledby="pf-reviews-h">
            <h2 id="pf-reviews-h" className="pf-h2">Kind words</h2>
            <ul className="pf-quotes">
              {c.testimonials.map((t, i) => (
                <li key={i}>
                  <figure className="pf-quote">
                    <blockquote>{t.quote}</blockquote>
                    <figcaption>
                      {t.name}
                      {t.detail && <span>, {t.detail}</span>}
                    </figcaption>
                  </figure>
                </li>
              ))}
            </ul>
          </section>
        )}

        {hasContact && (
          <section id="pf-contact" className="pf-section" aria-labelledby="pf-contact-h">
            <h2 id="pf-contact-h" className="pf-h2">Contact</h2>
            <ul className="pf-contact">
              {c.contact.location_text && <li>{c.contact.location_text}</li>}
              {c.contact.map_url && isHttps(c.contact.map_url) && (
                <li>
                  <a href={c.contact.map_url} target="_blank" rel="noopener noreferrer" onClick={(e) => preview && e.preventDefault()}>
                    Open in maps
                  </a>
                </li>
              )}
              {studio.email && (
                <li>
                  <a href={`mailto:${studio.email}`} onClick={(e) => preview && e.preventDefault()}>{studio.email}</a>
                </li>
              )}
              {studio.phone && (
                <li>
                  <a href={`tel:${studio.phone.replace(/[^+\d]/g, '')}`} onClick={(e) => preview && e.preventDefault()}>{studio.phone}</a>
                </li>
              )}
              {studio.website && isHttps(studio.website) && (
                <li>
                  <a href={studio.website} target="_blank" rel="noopener noreferrer" onClick={(e) => preview && e.preventDefault()}>
                    {studio.website.replace(/^https:\/\//i, '').replace(/\/$/, '')}
                  </a>
                </li>
              )}
            </ul>
            {links.length > 0 && (
              <ul className="pf-social" aria-label="Social media">
                {links.map(([k, u]) => (
                  <li key={k}>
                    <a href={u} target="_blank" rel="noopener noreferrer" onClick={(e) => preview && e.preventDefault()}>
                      {SOCIAL_LABEL[k]}
                    </a>
                  </li>
                ))}
              </ul>
            )}
          </section>
        )}

        {children && (
          <section id="pf-enquire" className="pf-section pf-enquire" aria-labelledby="pf-enquire-h">
            <h2 id="pf-enquire-h" className="pf-h2">{c.enquiry_title || 'Ask about pricing or a date'}</h2>
            <p className="pf-lead">{c.enquiry_intro || 'Tell me a little about what you have in mind and I will reply with availability and prices.'}</p>
            {children}
          </section>
        )}
      </main>

      <footer className="pf-foot">
        <p>© {studio.name}</p>
        <p className="pf-foot-small">Portfolio made with {APP_NAME}</p>
      </footer>

      <Lightbox items={flat} index={open} onIndexChange={setOpen} onClose={() => setOpen(null)} />
    </div>
  )
}
