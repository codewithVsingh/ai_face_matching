import { useEffect, useState } from 'react'
import type { ReactNode } from 'react'
import { inviteApi } from '../../api/invite'
import type { InvitationTemplate, PublicInvitationContent } from '../../api/types'
import { Icon } from '../../components/ui'
import { APP_NAME } from '../../lib/brand'
import { useGalleryFonts } from '../gallery/fonts'
import { isHttps, joinNames, parseWall, wallDate, wallTime, whenText } from './invitationModel'
import { invitationStyle, resolveHeading } from './templates'

const EYEBROW: Record<InvitationTemplate, string> = {
  wedding: 'Together with their families',
  celebration: 'You are invited to celebrate',
  corporate: 'You are invited',
  conference: 'Join us',
}

/**
 * A photo the host chose for the page. Without a password it is a plain image; behind one it is fetched with the
 * pass header (an `<img>` cannot send one) and shown from memory. Nothing is stored beyond this page.
 */
export function InviteImage({ src, pass, alt }: { src: string; pass?: string | null; alt: string }) {
  const [url, setUrl] = useState<string | null>(pass ? null : src)
  useEffect(() => {
    if (!pass) {
      setUrl(src)
      return
    }
    let live = true
    let made: string | null = null
    inviteApi
      .blob(src, pass)
      .then((b) => {
        if (!live) return
        made = URL.createObjectURL(b)
        setUrl(made)
      })
      .catch(() => live && setUrl(null))
    return () => {
      live = false
      if (made) URL.revokeObjectURL(made)
    }
  }, [src, pass])
  return url ? <img src={url} alt={alt} loading="lazy" decoding="async" /> : <span className="iv-img-wait" aria-hidden="true" />
}

type Props = {
  content: PublicInvitationContent
  /** where a chosen photo comes from: the public link for guests, the studio's own photo address in the editor */
  photoSrc: (assetId: string, size: 'thumb' | 'preview') => string
  pass?: string | null
  /** the "Add to calendar" button (guests only: the editor has nothing to download yet) */
  calendar?: ReactNode
  /** the RSVP card */
  children?: ReactNode
  /** inside the editor: the title is not the page's main heading */
  preview?: boolean
}

/**
 * The invitation page, drawn the same way for guests and in the editor's preview. Plain text only: whatever the
 * host typed is shown as text, a link only when it is an https maps link.
 */
export function InvitationView({ content, photoSrc, pass, calendar, children, preview }: Props) {
  const { attrs, style } = invitationStyle(content)
  useGalleryFonts(resolveHeading(content), null)
  const Heading = preview ? 'h2' : 'h1'
  const layout = content.cover_layout
  const cover = content.cover_asset_id && layout !== 'minimal' ? content.cover_asset_id : null
  const when = whenText(content)
  const start = parseWall(content.starts_at)
  const startDay = start ? `${start.y}-${start.mo}-${start.d}` : ''
  const paragraphs = (content.message ?? '').split(/\n+/).filter((p) => p.trim())
  const place = [content.venue_name, content.address].filter(Boolean)
  const maps = isHttps(content.maps_url) ? content.maps_url : null
  return (
    <article className="iv-root" {...attrs} style={style} aria-label={`Invitation: ${content.title}`}>
      <header className={`iv-hero iv-hero-${layout}${cover ? '' : ' iv-nophoto'}`}>
        {cover && (
          <div className="iv-cover">
            <InviteImage src={photoSrc(cover, 'preview')} pass={pass} alt="" />
          </div>
        )}
        <div className="iv-hero-text">
          <p className="iv-eyebrow">{EYEBROW[content.template]}</p>
          <Heading className="iv-title">{content.title}</Heading>
          {content.tagline && <p className="iv-tagline">{content.tagline}</p>}
          {content.hosts.length > 0 && <p className="iv-hosts">Hosted by {joinNames(content.hosts)}</p>}
        </div>
      </header>

      <div className="iv-body">
        <section className="iv-card iv-when" aria-label="When and where">
          <div className="iv-when-row">
            <Icon name="calendar" className="iv-icon" aria-hidden="true" />
            <div>
              <p className="iv-label">When</p>
              <p className="iv-strong">{when || 'Date to be announced'}</p>
              {content.starts_at && <p className="iv-note">Times are local time at the venue ({content.timezone.replace(/_/g, ' ')}).</p>}
              {calendar}
            </div>
          </div>
          {(place.length > 0 || maps) && (
            <div className="iv-when-row">
              <Icon name="home" className="iv-icon" aria-hidden="true" />
              <div>
                <p className="iv-label">Where</p>
                {content.venue_name && <p className="iv-strong">{content.venue_name}</p>}
                {content.address && <p className="iv-address">{content.address}</p>}
                {maps && (
                  <a className="iv-link" href={maps} target="_blank" rel="noopener noreferrer">
                    Open in maps
                    <span className="sr-only"> (opens a new tab on a maps website)</span>
                  </a>
                )}
              </div>
            </div>
          )}
        </section>

        {paragraphs.length > 0 && (
          <section className="iv-message" aria-label="A message from the hosts">
            {paragraphs.map((p, i) => (
              <p key={i}>{p}</p>
            ))}
          </section>
        )}

        {content.schedule.length > 0 && (
          <section className="iv-block" aria-labelledby="iv-schedule">
            <h2 id="iv-schedule" className="iv-h2">
              Schedule
            </h2>
            <ol className="iv-schedule">
              {content.schedule.map((s, i) => {
                const w = parseWall(s.at)
                const otherDay = !!w && `${w.y}-${w.mo}-${w.d}` !== startDay
                return (
                  <li key={i}>
                    <span className="iv-when-time">
                      {otherDay && <span className="iv-when-day">{wallDate(s.at, 'short')}</span>}
                      {wallTime(s.at)}
                    </span>
                    <span>
                      <span className="iv-strong">{s.title}</span>
                      {s.place && <span className="iv-note"> · {s.place}</span>}
                    </span>
                  </li>
                )
              })}
            </ol>
          </section>
        )}

        {content.details.length > 0 && (
          <section className="iv-block iv-soft" aria-labelledby="iv-details">
            <h2 id="iv-details" className="iv-h2">
              Good to know
            </h2>
            <dl className="iv-details">
              {content.details.map((d, i) => (
                <div key={i}>
                  <dt>{d.label}</dt>
                  <dd>{d.text}</dd>
                </div>
              ))}
            </dl>
          </section>
        )}

        {content.photo_ids.length > 0 && (
          <section className="iv-block" aria-label="Photos">
            <ul className="iv-photos">
              {content.photo_ids.map((id, i) => (
                <li key={id}>
                  <InviteImage src={photoSrc(id, 'thumb')} pass={pass} alt={`Photo ${i + 1} chosen by the hosts`} />
                </li>
              ))}
            </ul>
          </section>
        )}

        {children}

        {content.contact_line && <p className="iv-contact">{content.contact_line}</p>}
      </div>
      <footer className="iv-foot">Invitation made with {APP_NAME}</footer>
    </article>
  )
}
