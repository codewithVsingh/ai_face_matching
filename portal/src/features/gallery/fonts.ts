import { useEffect } from 'react'
import type { BodyFontId, HeadingFontId } from '../../api/types'

/**
 * The only typefaces a gallery may use. All are open-licence (SIL OFL 1.1), bundled with the portal
 * and served from the same origin (no font CDN, nothing is sent to a third party). A family is
 * downloaded only when a gallery that uses it is opened; until then (or if that fails) the system
 * fallback in the stack is used, so text is never invisible.
 */
export type FontId = Exclude<HeadingFontId, 'theme'>

type Font = { label: string; stack: string; load: () => Promise<unknown> }

// Hindi, Marathi and other Devanagari text: none of the families below has those letters, so the browser would use whatever
// the phone has. Noto Sans Devanagari (SIL OFL) comes next in every stack; its CSS lists the letter ranges, so the font file
// itself is downloaded only when a page really contains Devanagari (22.7, D12).
const DEVANAGARI = "'Noto Sans Devanagari Variable'"
const SERIF_FALLBACK = `${DEVANAGARI}, Georgia, 'Times New Roman', serif`
const SANS_FALLBACK = `${DEVANAGARI}, system-ui, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif`

export const FONTS: Record<FontId, Font> = {
  playfair: {
    label: 'Playfair Display',
    stack: `'Playfair Display Variable', 'Playfair Display', ${SERIF_FALLBACK}`,
    load: () => import('@fontsource-variable/playfair-display'),
  },
  cormorant: {
    label: 'Cormorant Garamond',
    stack: `'Cormorant Garamond Variable', 'Cormorant Garamond', ${SERIF_FALLBACK}`,
    load: () => import('@fontsource-variable/cormorant-garamond'),
  },
  oswald: {
    label: 'Oswald',
    stack: `'Oswald Variable', Oswald, Impact, ${SANS_FALLBACK}`,
    load: () => import('@fontsource-variable/oswald'),
  },
  source_serif: {
    label: 'Source Serif',
    stack: `'Source Serif 4 Variable', 'Source Serif 4', ${SERIF_FALLBACK}`,
    load: () => import('@fontsource-variable/source-serif-4'),
  },
  // already part of the portal (see main.tsx): nothing more to download
  inter: { label: 'Inter', stack: `'Inter Variable', Inter, ${SANS_FALLBACK}`, load: async () => undefined },
}

export const HEADING_CHOICES: HeadingFontId[] = ['theme', 'playfair', 'cormorant', 'oswald', 'source_serif', 'inter']
export const BODY_CHOICES: BodyFontId[] = ['theme', 'inter', 'source_serif']

const started = new Map<FontId, Promise<unknown>>()

/** Download one family once. A failure is swallowed: the fallback stack keeps the page readable. */
export function loadFont(id: FontId): Promise<unknown> {
  let p = started.get(id)
  if (!p) {
    p = FONTS[id].load().catch(() => undefined) // the Devanagari face is already part of the app's own CSS (main.tsx)
    started.set(id, p)
  }
  return p
}

/** Make sure the families a look asks for are being loaded. */
export function useGalleryFonts(heading: FontId | null, body: FontId | null) {
  useEffect(() => {
    if (heading) void loadFont(heading)
    if (body) void loadFont(body)
  }, [heading, body])
}
