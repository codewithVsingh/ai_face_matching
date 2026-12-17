import QRCode from 'qrcode'
import { QR_INK, computeLayout, qrFit, underQr } from './layout'
import type { PosterOptions, Rect } from './layout'

export type PosterContent = {
  headline: string
  subline: string
  eventName: string
  /** date and place, already joined */
  meta: string
  studioName: string
  accent: string
  /** what the QR code holds */
  url: string
  /** CSS font stack for all poster text (a bundled open-licence family, or the system stack) */
  fontStack?: string
}
export type PosterImage = { source: CanvasImageSource; width: number; height: number }
export type PosterAssets = { photo: PosterImage | null; logo: PosterImage | null }

const FONT = 'Inter, "Segoe UI", system-ui, -apple-system, Roboto, "Helvetica Neue", Arial, sans-serif'
const INK = '#111827'
const MUTED = '#4b5563'

type Line = { text: string; size: number; weight: number; color: string; maxLines: number; gap: number }

function wrap(ctx: CanvasRenderingContext2D, text: string, maxW: number, maxLines: number): string[] {
  const words = text.split(/\s+/).filter(Boolean)
  const lines: string[] = []
  let cur = ''
  for (const w of words) {
    const t = cur ? `${cur} ${w}` : w
    if (cur && ctx.measureText(t).width > maxW) {
      lines.push(cur)
      cur = w
    } else cur = t
  }
  if (cur) lines.push(cur)
  if (lines.length > maxLines) {
    const kept = lines.slice(0, maxLines)
    let last = kept[maxLines - 1] ?? ''
    while (last.length > 1 && ctx.measureText(`${last}…`).width > maxW) last = last.slice(0, -1)
    kept[maxLines - 1] = `${last}…`
    return kept
  }
  return lines
}

/** Stack the lines top to bottom inside `rect`, shrinking the type a little if it does not fit. */
function flow(ctx: CanvasRenderingContext2D, items: Line[], rect: Rect, font: string) {
  const live = items.filter((i) => i.text.trim())
  let scale = 1
  let laid: { lines: string[]; it: Line; size: number }[] = []
  for (; scale >= 0.5; scale -= 0.05) {
    laid = live.map((it) => {
      const size = it.size * scale
      ctx.font = `${it.weight} ${size}px ${font}`
      return { lines: wrap(ctx, it.text, rect.w, it.maxLines), it, size }
    })
    const total = laid.reduce((n, l, i) => n + l.lines.length * l.size * 1.2 + (i ? l.it.gap * scale : 0), 0)
    if (total <= rect.h) break
  }
  let y = rect.y
  ctx.textAlign = 'center'
  ctx.textBaseline = 'top'
  laid.forEach((l, i) => {
    if (i) y += l.it.gap * scale
    ctx.font = `${l.it.weight} ${l.size}px ${font}`
    ctx.fillStyle = l.it.color
    for (const line of l.lines) {
      ctx.fillText(line, rect.x + rect.w / 2, y)
      y += l.size * 1.2
    }
  })
}

function cover(ctx: CanvasRenderingContext2D, img: PosterImage, r: Rect) {
  const s = Math.max(r.w / img.width, r.h / img.height)
  const sw = r.w / s
  const sh = r.h / s
  ctx.drawImage(img.source, (img.width - sw) / 2, (img.height - sh) / 2, sw, sh, r.x, r.y, r.w, r.h)
}

/** Draws the poster. Returns false when the canvas has no 2d context (tests without a canvas). */
export function drawPoster(canvas: HTMLCanvasElement, opts: PosterOptions, c: PosterContent, assets: PosterAssets): boolean {
  const l = computeLayout(opts)
  const font = c.fontStack || FONT
  canvas.width = l.w
  canvas.height = l.h
  const ctx = canvas.getContext('2d')
  if (!ctx) return false
  ctx.fillStyle = l.background === 'accent' ? c.accent : '#ffffff'
  ctx.fillRect(0, 0, l.w, l.h)

  if (l.band) {
    ctx.fillStyle = c.accent
    ctx.fillRect(l.band.x, l.band.y, l.band.w, l.band.h)
  }
  if (l.border) {
    const b = l.border
    const inset = Math.round(l.w * 0.035)
    ctx.strokeStyle = c.accent
    ctx.lineWidth = b
    ctx.strokeRect(inset + b / 2, inset + b / 2, l.w - 2 * inset - b, l.h - 2 * inset - b)
  }

  if (l.header) {
    if (l.header.kind === 'photo' && assets.photo) {
      cover(ctx, assets.photo, l.header)
    } else {
      ctx.fillStyle = c.accent
      ctx.fillRect(l.header.x, l.header.y, l.header.w, l.header.h)
    }
  }

  const ink = l.textColor === 'white' ? '#ffffff' : INK
  const muted = l.textColor === 'white' ? '#ffffff' : MUTED
  const headline: Line = {
    text: c.headline,
    size: l.font.headline,
    weight: 800,
    color: l.headlineOnAccent ? '#ffffff' : c.accent,
    maxLines: 2,
    gap: 0,
  }
  const sub: Line = { text: c.subline, size: l.font.sub, weight: 500, color: muted, maxLines: 2, gap: l.font.sub * 0.5 }
  const name: Line = { text: c.eventName, size: l.font.name, weight: 700, color: ink, maxLines: 2, gap: l.font.name * 0.6 }
  const meta: Line = { text: c.meta, size: l.font.meta, weight: 500, color: muted, maxLines: 1, gap: l.font.meta * 0.4 }
  if (l.nameBelowQr) {
    flow(ctx, [headline, sub], l.text, font)
    flow(ctx, [{ ...name, gap: 0 }, meta], underQr(l), font)
  } else {
    flow(ctx, [headline, sub, name, meta], l.text, font)
  }

  // the QR code: white plate, integer module size, no smoothing, dark on light whatever the accent is
  const qr = QRCode.create(c.url, { errorCorrectionLevel: 'M' })
  const n = qr.modules.size
  const fit = qrFit(l.qr.w, n)
  ctx.fillStyle = '#ffffff'
  ctx.fillRect(l.qr.x, l.qr.y, l.qr.w, l.qr.h)
  if (l.background === 'white') {
    ctx.strokeStyle = '#e5e7eb'
    ctx.lineWidth = Math.max(2, l.w * 0.002)
    ctx.strokeRect(l.qr.x, l.qr.y, l.qr.w, l.qr.h)
  }
  ctx.fillStyle = QR_INK
  const ox = l.qr.x + fit.offset
  const oy = l.qr.y + fit.offset
  for (let r = 0; r < n; r++) {
    for (let col = 0; col < n; col++) {
      if (qr.modules.get(r, col)) ctx.fillRect(ox + col * fit.module, oy + r * fit.module, fit.module, fit.module)
    }
  }

  if (l.footer && (c.studioName || assets.logo)) {
    const f = l.footer
    ctx.font = `600 ${l.font.footer}px ${font}`
    const textW = c.studioName ? ctx.measureText(c.studioName).width : 0
    const logoH = f.h * 0.8
    const logoW = assets.logo ? (assets.logo.width / assets.logo.height) * logoH : 0
    const gap = assets.logo && c.studioName ? logoH * 0.3 : 0
    let x = f.x + (f.w - (logoW + gap + textW)) / 2
    if (assets.logo) {
      ctx.drawImage(assets.logo.source, x, f.y + (f.h - logoH) / 2, logoW, logoH)
      x += logoW + gap
    }
    if (c.studioName) {
      ctx.fillStyle = muted
      ctx.textAlign = 'left'
      ctx.textBaseline = 'middle'
      ctx.fillText(c.studioName, x, f.y + f.h / 2)
    }
  }
  return true
}

export const canvasBlob = (canvas: HTMLCanvasElement, type: 'image/png' | 'image/jpeg') =>
  new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, type, 0.92))

/** Same-origin image (cover photo, studio logo) as something the canvas can draw. */
export async function loadImage(url: string | null | undefined): Promise<PosterImage | null> {
  if (!url) return null
  try {
    const r = await fetch(url, { credentials: 'same-origin' })
    if (!r.ok) return null
    const bmp = await createImageBitmap(await r.blob())
    return { source: bmp, width: bmp.width, height: bmp.height }
  } catch {
    return null
  }
}
