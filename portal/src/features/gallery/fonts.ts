import { useEffect } from 'react'
import type { BodyFontId, HeadingFontId } from '../../api/types'

/**
 * The only typefaces a gallery may use. All are open-licence (SIL OFL 1.1), bundled with the portal
 * and served from the same origin (no font CDN, nothing is sent to a third party). A family is
 * downloaded only when a gallery that uses it is opened; until then (or if that fails) the system
 * fallback in the stack is used, so text is never invisible.
 */
export type FontId = Exclude<HeadingFontId | BodyFontId, 'theme'>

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
  // Phase 26
  lora: { label: 'Lora', stack: `'Lora Variable', Lora, ${SERIF_FALLBACK}`, load: () => import('@fontsource-variable/lora') },
  libre_baskerville: {
    label: 'Libre Baskerville',
    stack: `'Libre Baskerville Variable', 'Libre Baskerville', ${SERIF_FALLBACK}`,
    load: () => import('@fontsource-variable/libre-baskerville'),
  },
  montserrat: { label: 'Montserrat', stack: `'Montserrat Variable', Montserrat, ${SANS_FALLBACK}`, load: () => import('@fontsource-variable/montserrat') },
  bodoni_moda: {
    label: 'Bodoni Moda',
    stack: `'Bodoni Moda Variable', 'Bodoni Moda', ${SERIF_FALLBACK}`,
    load: () => import('@fontsource-variable/bodoni-moda'),
  },
  josefin_sans: {
    label: 'Josefin Sans',
    stack: `'Josefin Sans Variable', 'Josefin Sans', ${SANS_FALLBACK}`,
    load: () => import('@fontsource-variable/josefin-sans'),
  },
  work_sans: { label: 'Work Sans', stack: `'Work Sans Variable', 'Work Sans', ${SANS_FALLBACK}`, load: () => import('@fontsource-variable/work-sans') },
  manrope: { label: 'Manrope', stack: `'Manrope Variable', Manrope, ${SANS_FALLBACK}`, load: () => import('@fontsource-variable/manrope') },
  // already part of the portal (see main.tsx): nothing more to download
  inter: { label: 'Inter', stack: `'Inter Variable', Inter, ${SANS_FALLBACK}`, load: async () => undefined },
}

export const HEADING_CHOICES: HeadingFontId[] = ['theme', 'playfair', 'cormorant', 'oswald', 'source_serif', 'inter', 'lora', 'libre_baskerville', 'montserrat', 'bodoni_moda', 'josefin_sans']
export const BODY_CHOICES: BodyFontId[] = ['theme', 'inter', 'source_serif', 'lora', 'work_sans', 'manrope']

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
