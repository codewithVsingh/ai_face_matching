import { useLayoutEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import type { GalleryLook } from '../../api/types'
import { formatDate } from '../../lib/format'
import { FeaturedCollections } from './FeaturedCollections'
import type { CollectionCardData } from './FeaturedCollections'
import { useGalleryFonts } from './fonts'
import { GalleryHero } from './GalleryHero'
import { LAYOUT_CLASS } from './layouts'
import { galleryStyle, resolveBody, resolveHeading } from './themes'

export type Device = 'mobile' | 'tablet' | 'desktop'
export const DEVICES: { id: Device; label: string; width: number }[] = [
  { id: 'mobile', label: 'Mobile', width: 390 },
  { id: 'tablet', label: 'Tablet', width: 820 },
  { id: 'desktop', label: 'Desktop', width: 1280 },
]

export type PreviewPhoto = { id: string; thumb_url: string; width: number | null; height: number | null }

type Props = {
  look: GalleryLook
  studioName: string
  brandColor: string | null
  eventName: string
  eventDate: string | null
  eventLocation: string | null
  eventDescription: string | null
  cover: string | null
  photos: PreviewPhoto[]
  featured: CollectionCardData[]
}

/**
 * What the gallery home looks like for a given design, drawn with the SAME components and styles the
 * guest pages use (the real guest portal cannot be framed inside the editor: it refuses to be embedded).
 */
export function GalleryPreview({ look, studioName, brandColor, eventName, eventDate, eventLocation, eventDescription, cover, photos, featured }: Props) {
  const { attrs, style } = galleryStyle(look, brandColor)
  useGalleryFonts(resolveHeading(look), resolveBody(look))
  const about = look.description ?? eventDescription
  return (
    <div className="guest-root" style={style} {...attrs}>
      <div className="gallery-stage">
        <GalleryHero
          layout={look.cover_layout}
          studio={studioName}
          title={look.headline ?? eventName}
          when={look.show_date && eventDate ? formatDate(eventDate) : null}
          where={look.show_location ? eventLocation : null}
          cover={cover}
          coverX={look.cover_x}
          coverY={look.cover_y}
          titleId="preview-title"
          actions={
            <>
              <span className="guest-btn-light">Browse photos</span>
              <span className="guest-btn-ghost-light">Browse albums</span>
            </>
          }
        />
        <div className="guest-page space-y-8">
          {about && <p className="guest-serif max-w-2xl whitespace-pre-line text-lg leading-relaxed">{about}</p>}
          <FeaturedCollections items={featured} />
          <section aria-label="Photos">
            {photos.length === 0 ? (
              <p className="rounded-xl border border-dashed border-line-strong p-6 text-center text-sm text-muted">Photos you upload will appear here.</p>
            ) : (
              <div className={LAYOUT_CLASS[look.photo_layout]} role="list" aria-label="Sample photos">
                {photos.map((p) => (
                  <div key={p.id} role="listitem" className="guest-tile" style={look.photo_layout === 'masonry' && p.width && p.height ? { aspectRatio: `${p.width} / ${p.height}` } : undefined}>
                    <img src={p.thumb_url} alt="" loading="lazy" />
                  </div>
                ))}
              </div>
            )}
          </section>
        </div>
      </div>
    </div>
  )
}

/** A fixed-width "screen" scaled down to fit the space available, so a 1280px desktop fits a small column. */
export function ScaledFrame({ width, label, children }: { width: number; label: string; children: ReactNode }) {
  const outer = useRef<HTMLDivElement>(null)
  const inner = useRef<HTMLDivElement>(null)
  const [avail, setAvail] = useState(width)
  const [height, setHeight] = useState(0)
  useLayoutEffect(() => {
    const measure = () => {
      setAvail(outer.current?.clientWidth || width)
      setHeight(inner.current?.scrollHeight ?? 0)
    }
    measure()
    if (typeof ResizeObserver === 'undefined') return
    const ro = new ResizeObserver(measure)
    if (outer.current) ro.observe(outer.current)
    if (inner.current) ro.observe(inner.current)
    return () => ro.disconnect()
  }, [width])
  const scale = Math.min(1, avail / width)
  return (
    <div ref={outer} className="gallery-preview-frame" role="group" aria-label={label} style={{ maxHeight: 720, overflowY: 'auto' }}>
      <div style={{ width: width * scale, height: height * scale, overflow: 'hidden', margin: '0 auto' }}>
        <div ref={inner} style={{ width, transform: `scale(${scale})`, transformOrigin: 'top left' }}>
          {children}
        </div>
      </div>
    </div>
  )
}
