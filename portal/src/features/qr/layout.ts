/** QR Studio layout: paper sizes, templates and where everything goes. Pure functions, no canvas. */

export type SizeKey = 'a4' | 'a5' | 'a6' | 'sticker' | 'story'
export type TemplateKey = 'photo' | 'focus' | 'color' | 'frame' | 'stripe' | 'minimal'

const DPI = 300
const px = (mm: number) => Math.round((mm / 25.4) * DPI)

export const SIZES: Record<SizeKey, { label: string; w: number; h: number; mm: [number, number] | null }> = {
  a4: { label: 'A4 poster (210 × 297 mm)', w: px(210), h: px(297), mm: [210, 297] },
  a5: { label: 'A5 card (148 × 210 mm)', w: px(148), h: px(210), mm: [148, 210] },
  a6: { label: 'A6 table card (105 × 148 mm)', w: px(105), h: px(148), mm: [105, 148] },
  sticker: { label: 'Square sticker (100 × 100 mm)', w: px(100), h: px(100), mm: [100, 100] },
  story: { label: 'Phone story (1080 × 1920 px)', w: 1080, h: 1920, mm: null }, // screen only: no paper size
}

export const TEMPLATES: Record<TemplateKey, { label: string; hint: string }> = {
  photo: { label: 'Photo top', hint: 'Cover photo, names and a QR code' },
  focus: { label: 'QR focus', hint: 'A big, plain QR code that scans from far away' },
  color: { label: 'Colour block', hint: 'Your brand colour with a white QR card' },
  frame: { label: 'Framed', hint: 'A white page with a colour border and a big QR code' },
  stripe: { label: 'Colour stripe', hint: 'A band of your colour runs behind the QR code' },
  minimal: { label: 'Minimal', hint: 'A lot of white, a thin line of colour and a quiet QR code' },
}

export type Rect = { x: number; y: number; w: number; h: number }
export type PosterOptions = {
  template: TemplateKey
  size: SizeKey
  showPhoto: boolean
  showStudio: boolean
}
export type Layout = {
  w: number
  h: number
  background: 'white' | 'accent'
  header: (Rect & { kind: 'photo' | 'color' | 'bar' }) | null
  /** the white plate behind the QR code; the code itself is drawn inside it with a 4-module quiet zone */
  qr: Rect
  /** where headline, subline, event name and meta may flow (top to bottom) */
  text: Rect
  footer: Rect | null
  /** font sizes, px */
  font: { headline: number; sub: number; name: number; meta: number; footer: number }
  textColor: 'ink' | 'white'
  /** headline colour: the accent on white paper, white on the accent */
  headlineOnAccent: boolean
  /** true: headline and subline above the QR code, event name and meta under it */
  nameBelowQr: boolean
  /** a full-width band of the accent colour drawn behind the QR plate (stripe design) */
  band?: Rect | null
  /** stroke width of an accent border inset from the page edge, px (frame design); 0 or absent = none */
  border?: number
}

export function computeLayout(o: PosterOptions): Layout {
  const { w, h } = SIZES[o.size]
  const square = h / w < 1.2
  const footerH = o.showStudio ? Math.round(h * (square ? 0.07 : 0.05)) : 0
  const margin = Math.round(w * 0.07)
  // the framed design draws a border inset from the page edge: everything stays inside it
  const frameB = o.template === 'frame' ? Math.max(10, Math.round(w * 0.014)) : 0
  const edge = o.template === 'frame' ? Math.round(w * 0.035) + frameB + Math.round(h * 0.012) : 0
  const footer: Rect | null = o.showStudio ? { x: margin, y: h - footerH - Math.max(Math.round(h * 0.015), edge), w: w - 2 * margin, h: footerH } : null
  const bottom = footer ? footer.y : h - Math.max(Math.round(h * 0.03), edge)

  if (square) {
    // sticker: headline, QR, name - no photo
    const qrSize = Math.round(w * (o.template === 'frame' ? 0.5 : 0.56)) // the framed sticker needs room under the code
    const headTop = Math.round(h * 0.06)
    const qr: Rect = { x: Math.round((w - qrSize) / 2), y: Math.round(h * 0.25), w: qrSize, h: qrSize }
    const onAccent = o.template === 'color'
    const bandPad = Math.round(h * 0.008)
    return {
      w,
      h,
      background: onAccent ? 'accent' : 'white',
      header: o.template === 'focus' || o.template === 'photo' || o.template === 'minimal' ? { x: 0, y: 0, w, h: Math.round(h * (o.template === 'minimal' ? 0.01 : 0.025)), kind: 'bar' } : null,
      band: o.template === 'stripe' ? { x: 0, y: qr.y - bandPad, w, h: qr.h + 2 * bandPad } : null,
      border: frameB,
      qr,
      text: { x: margin, y: headTop, w: w - 2 * margin, h: qr.y - headTop - Math.round(h * 0.01) },
      footer,
      font: { headline: w * 0.075, sub: w * 0.04, name: w * 0.045, meta: w * 0.032, footer: w * 0.03 },
      textColor: onAccent ? 'white' : 'ink',
      headlineOnAccent: onAccent,
      nameBelowQr: true,
    }
  }

  if (o.template === 'photo') {
    const hasPhoto = o.showPhoto
    const headerH = Math.round(h * (hasPhoto ? 0.4 : 0.1))
    const qrSize = Math.round(Math.min(w * 0.5, h * 0.3))
    const qr: Rect = { x: Math.round((w - qrSize) / 2), y: bottom - qrSize - Math.round(h * 0.02), w: qrSize, h: qrSize }
    const textTop = headerH + Math.round(h * 0.035)
    return {
      w,
      h,
      background: 'white',
      header: { x: 0, y: 0, w, h: headerH, kind: hasPhoto ? 'photo' : 'color' },
      qr,
      text: { x: margin, y: textTop, w: w - 2 * margin, h: qr.y - textTop - Math.round(h * 0.02) },
      footer,
      font: { headline: w * 0.078, sub: w * 0.038, name: w * 0.05, meta: w * 0.034, footer: w * 0.03 },
      textColor: 'ink',
      headlineOnAccent: false,
      nameBelowQr: false,
    }
  }

  if (o.template === 'focus') {
    const qrSize = Math.round(Math.min(w * 0.78, h * 0.46))
    const textTop = Math.round(h * 0.07)
    const qr: Rect = { x: Math.round((w - qrSize) / 2), y: Math.round(h * 0.33), w: qrSize, h: qrSize }
    return {
      w,
      h,
      background: 'white',
      header: { x: 0, y: 0, w, h: Math.round(h * 0.02), kind: 'bar' },
      qr,
      text: { x: margin, y: textTop, w: w - 2 * margin, h: qr.y - textTop - Math.round(h * 0.015) },
      footer,
      font: { headline: w * 0.085, sub: w * 0.038, name: w * 0.05, meta: w * 0.034, footer: w * 0.03 },
      textColor: 'ink',
      headlineOnAccent: false,
      nameBelowQr: true,
    }
  }

  if (o.template === 'frame') {
    const qrSize = Math.round(Math.min(w * 0.66, h * 0.4))
    const textTop = Math.round(h * 0.1)
    const qr: Rect = { x: Math.round((w - qrSize) / 2), y: Math.round(h * 0.35), w: qrSize, h: qrSize }
    const inner = Math.round(w * 0.12)
    return {
      w,
      h,
      background: 'white',
      header: null,
      border: frameB,
      band: null,
      qr,
      text: { x: inner, y: textTop, w: w - 2 * inner, h: qr.y - textTop - Math.round(h * 0.015) },
      footer,
      font: { headline: w * 0.082, sub: w * 0.038, name: w * 0.05, meta: w * 0.034, footer: w * 0.03 },
      textColor: 'ink',
      headlineOnAccent: false,
      nameBelowQr: true,
    }
  }

  if (o.template === 'stripe') {
    const qrSize = Math.round(Math.min(w * 0.6, h * 0.36))
    const pad = Math.round(h * 0.025)
    const textTop = Math.round(h * 0.07)
    const qr: Rect = { x: Math.round((w - qrSize) / 2), y: Math.round(h * 0.36), w: qrSize, h: qrSize }
    return {
      w,
      h,
      background: 'white',
      header: null,
      border: 0,
      band: { x: 0, y: qr.y - pad, w, h: qr.h + 2 * pad },
      qr,
      text: { x: margin, y: textTop, w: w - 2 * margin, h: qr.y - pad - textTop - Math.round(h * 0.01) },
      footer,
      font: { headline: w * 0.085, sub: w * 0.038, name: w * 0.05, meta: w * 0.034, footer: w * 0.03 },
      textColor: 'ink',
      headlineOnAccent: false,
      nameBelowQr: true,
    }
  }

  if (o.template === 'minimal') {
    const qrSize = Math.round(Math.min(w * 0.5, h * 0.3))
    const textTop = Math.round(h * 0.12)
    const qr: Rect = { x: Math.round((w - qrSize) / 2), y: Math.round(h * 0.38), w: qrSize, h: qrSize }
    return {
      w,
      h,
      background: 'white',
      header: { x: 0, y: 0, w, h: Math.round(h * 0.008), kind: 'bar' },
      border: 0,
      band: null,
      qr,
      text: { x: Math.round(w * 0.12), y: textTop, w: w - 2 * Math.round(w * 0.12), h: qr.y - textTop - Math.round(h * 0.02) },
      footer,
      font: { headline: w * 0.07, sub: w * 0.036, name: w * 0.046, meta: w * 0.032, footer: w * 0.03 },
      textColor: 'ink',
      headlineOnAccent: false,
      nameBelowQr: true,
    }
  }

  // colour block: the accent fills the page, a white card holds the QR code
  const qrSize = Math.round(Math.min(w * 0.62, h * 0.36))
  const qr: Rect = { x: Math.round((w - qrSize) / 2), y: Math.round(h * 0.4), w: qrSize, h: qrSize }
  return {
    w,
    h,
    background: 'accent',
    header: null,
    qr,
    text: { x: margin, y: Math.round(h * 0.07), w: w - 2 * margin, h: qr.y - Math.round(h * 0.07) - Math.round(h * 0.015) },
    footer,
    font: { headline: w * 0.09, sub: w * 0.04, name: w * 0.052, meta: w * 0.034, footer: w * 0.03 },
    textColor: 'white',
    headlineOnAccent: true,
    nameBelowQr: true,
  }
}

/** Space under the QR plate for the event name and meta (focus and colour templates). */
export function underQr(l: Layout): Rect {
  const top = l.qr.y + l.qr.h + Math.round(l.h * 0.025)
  const bottom = l.footer ? l.footer.y - Math.round(l.h * 0.01) : l.h - Math.round(l.h * 0.03)
  return { x: l.text.x, y: top, w: l.text.w, h: Math.max(0, bottom - top) }
}

/** Integer module size so the printed code has crisp edges, and a 4-module quiet zone inside the plate. */
export function qrFit(plate: number, modules: number): { module: number; code: number; offset: number } {
  const quiet = 4
  const module = Math.max(1, Math.floor(plate / (modules + 2 * quiet)))
  const code = module * modules
  return { module, code, offset: Math.floor((plate - code) / 2) }
}

export const QR_INK = '#111827'

function channel(c: number) {
  const s = c / 255
  return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4
}
export function luminance(hex: string): number {
  const n = parseInt(hex.slice(1), 16)
  return 0.2126 * channel((n >> 16) & 255) + 0.7152 * channel((n >> 8) & 255) + 0.0722 * channel(n & 255)
}
export function contrast(a: string, b: string): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x) as [number, number]
  return (hi + 0.05) / (lo + 0.05)
}
const HEX = /^#[0-9a-f]{6}$/i
/** A colour white text can sit on (>= 4.5:1): darkened step by step like the guest portal does. */
export function safeAccent(hex: string | null | undefined, fallback = '#1d4ed8'): string {
  let c = hex && HEX.test(hex) ? hex.toLowerCase() : fallback
  for (let i = 0; i < 30 && contrast('#ffffff', c) < 4.5; i++) {
    const n = parseInt(c.slice(1), 16)
    const f = (v: number) => Math.round(v * 0.92).toString(16).padStart(2, '0')
    c = `#${f((n >> 16) & 255)}${f((n >> 8) & 255)}${f(n & 255)}`
  }
  return c
}

/** The words that go on the poster, from the event; the photographer can edit them. */
export function defaultHeadline(): string {
  return 'Scan to find your photos'
}
/** Phase 17: the same poster designer is used for an invitation link. */
export const INVITATION_HEADLINE = 'Scan to open the invitation'
export const INVITATION_SUBLINE = 'See the details and tell us if you can come.'
export function defaultSubline(faceSearch: boolean): string {
  return faceSearch ? 'Take a selfie and we will find the photos you are in.' : 'Open the gallery on your phone.'
}
