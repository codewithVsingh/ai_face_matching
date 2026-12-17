import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { Outlet, Route, Routes } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { EventItem, Grant, GrantCreated } from '../api/types'
import { SIZES, TEMPLATES, computeLayout, contrast, qrFit, safeAccent, underQr } from '../features/qr/layout'
import type { SizeKey, TemplateKey } from '../features/qr/layout'
import { jpegToPdf } from '../features/qr/pdf'
import { defaultMessage, fileStem, mailtoLink, whatsappLink } from '../features/qr/share'
import EventSharing from '../pages/app/EventSharing'
import { mockFetch, renderApp } from './utils'

afterEach(() => vi.restoreAllMocks())

const event = (over: Partial<EventItem> = {}): EventItem => ({
  id: 'e1',
  org_id: 'o1',
  name: 'Priya & Arjun',
  event_date: '2026-12-05',
  state: 'active',
  face_search_enabled: true,
  watermark_text: null,
  created_at: '2026-12-01T00:00:00Z',
  asset_count: 3,
  location: 'Udaipur',
  cover_url: null,
  ...over,
})
const grant = (over: Partial<Grant> = {}): Grant => ({
  id: 'g1',
  event_id: 'e1',
  kind: 'invite',
  label: 'Family',
  album_id: null,
  can_download: false,
  download_quality: 'web',
  expires_at: null,
  revoked_at: null,
  created_at: '2026-12-01T00:00:00Z',
  active_sessions: 1,
  visits: 3,
  searches: 6,
  last_visit_at: '2026-12-05T10:00:00Z',
  ...over,
})
const fresh: GrantCreated = { ...grant({ id: 'g2', visits: 0, searches: 0, last_visit_at: null }), token: 'secretTOKEN', path: '/g/secretTOKEN', url: 'http://x/g/secretTOKEN' }

// ---- layout -----------------------------------------------------------------------------------
describe('poster layout', () => {
  const sizes = Object.keys(SIZES) as SizeKey[]
  const templates = Object.keys(TEMPLATES) as TemplateKey[]

  it('has real paper sizes at 300 dpi', () => {
    expect([SIZES.a4.w, SIZES.a4.h]).toEqual([2480, 3508])
    expect([SIZES.a6.w, SIZES.a6.h]).toEqual([1240, 1748])
    expect([SIZES.sticker.w, SIZES.sticker.h]).toEqual([1181, 1181])
    expect(SIZES.story.mm).toBeNull() // screen only
  })

  it('keeps the QR code and the text inside the page for every size, template and option', () => {
    for (const size of sizes)
      for (const template of templates)
        for (const showPhoto of [true, false])
          for (const showStudio of [true, false]) {
            const l = computeLayout({ size, template, showPhoto, showStudio })
            const where = `${size}/${template}/${showPhoto}/${showStudio}`
            expect(l.qr.x, where).toBeGreaterThanOrEqual(0)
            expect(l.qr.x + l.qr.w, where).toBeLessThanOrEqual(l.w)
            expect(l.qr.y + l.qr.h, where).toBeLessThanOrEqual(l.footer ? l.footer.y : l.h)
            expect(l.qr.w, where).toBeGreaterThanOrEqual(l.w * 0.4) // large enough to scan
            expect(l.text.h, where).toBeGreaterThan(l.h * 0.08)
            if (l.header && l.header.kind !== 'bar') expect(l.header.y + l.header.h, where).toBeLessThanOrEqual(l.qr.y)
            if (l.nameBelowQr) {
              const u = underQr(l)
              expect(u.y, where).toBeGreaterThanOrEqual(l.qr.y + l.qr.h)
              expect(u.h, where).toBeGreaterThan(l.h * 0.05)
            }
          }
  })

  it('gives the QR code a four-module quiet zone and whole-pixel modules', () => {
    for (const modules of [25, 41, 57, 77]) {
      const f = qrFit(1000, modules)
      expect(Number.isInteger(f.module)).toBe(true)
      expect(f.offset).toBeGreaterThanOrEqual(4 * f.module)
      expect(f.offset * 2 + f.code).toBeLessThanOrEqual(1000)
    }
  })

  it('makes any studio colour dark enough for white text', () => {
    for (const c of ['#ffff00', '#ffffff', '#7a4b2a', '#1d4ed8', '#00ff00']) expect(contrast('#ffffff', safeAccent(c))).toBeGreaterThanOrEqual(4.5)
    expect(safeAccent('not a colour')).toBe('#1d4ed8')
    expect(safeAccent('#7A4B2A')).toBe('#7a4b2a') // already dark enough: unchanged
  })
})

// ---- PDF and share text -------------------------------------------------------------------------
describe('pdf and share kit', () => {
  it('wraps a JPEG in a valid one-page PDF at the exact paper size', () => {
    const jpeg = new Uint8Array([0xff, 0xd8, 0xff, 0xe0, 1, 2, 3, 0xff, 0xd9])
    const pdf = jpegToPdf(jpeg, 2480, 3508, [210, 297])
    const text = new TextDecoder('latin1').decode(pdf)
    expect(text.startsWith('%PDF-1.4')).toBe(true)
    expect(text.trimEnd().endsWith('%%EOF')).toBe(true)
    expect(text).toContain('/MediaBox [0 0 595.28 841.89]')
    expect(text).toContain('/Width 2480 /Height 3508')
    const xref = Number(/startxref\n(\d+)/.exec(text)![1])
    expect(text.slice(xref, xref + 4)).toBe('xref')
    const offsets = [...text.slice(xref).matchAll(/(\d{10}) 00000 n/g)].map((m) => Number(m[1]))
    expect(offsets).toHaveLength(5)
    offsets.forEach((o, i) => expect(text.slice(o, o + 7)).toBe(`${i + 1} 0 obj`))
    const at = pdf.findIndex((_, i) => pdf[i] === 0xff && pdf[i + 1] === 0xd8 && pdf[i + 2] === 0xff && pdf[i + 3] === 0xe0)
    expect([...pdf.slice(at, at + jpeg.length)]).toEqual([...jpeg]) // image bytes are intact
    expect(text).toContain(`/Length ${jpeg.length}`)
  })

  it('builds encoded WhatsApp and e-mail links and safe file names', () => {
    const msg = defaultMessage('Priya & Arjun', 'http://x/g/abc')
    expect(msg).toContain('Priya & Arjun')
    expect(msg).toContain('http://x/g/abc')
    expect(whatsappLink(msg)).toBe(`https://wa.me/?text=${encodeURIComponent(msg)}`)
    expect(whatsappLink(msg)).not.toContain(' ')
    const mail = mailtoLink('Priya & Arjun', msg)
    expect(mail.startsWith('mailto:?subject=Photos%20from%20Priya%20%26%20Arjun&body=')).toBe(true)
    expect(fileStem('Priya & Arjun — Wedding!')).toBe('priya-arjun-wedding')
    expect(fileStem('???')).toBe('event')
  })
})

// ---- the studio -----------------------------------------------------------------------------------
describe('QR Studio', () => {
  const saved: { name: string; blob: unknown }[] = []
  beforeEach(() => {
    saved.length = 0
    let last: unknown
    HTMLCanvasElement.prototype.toBlob = function (cb: BlobCallback, type?: string) {
      cb({ size: 3, type: type ?? 'image/png', arrayBuffer: async () => new Uint8Array([0xff, 0xd8, 0xff]).buffer } as unknown as Blob)
    }
    URL.createObjectURL = vi.fn((b: unknown) => {
      last = b
      return 'blob:test'
    })
    URL.revokeObjectURL = vi.fn()
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (this: HTMLAnchorElement) {
      saved.push({ name: this.download, blob: last })
    })
  })

  function Page({ ev }: { ev: EventItem }) {
    return <Outlet context={{ event: ev }} />
  }
  const open = async (ev = event()) => {
    const m = mockFetch({
      'GET /api/events/e1/grants': { body: [grant()] },
      'GET /api/events/e1/albums': { body: [] },
      'GET /api/events/e1/guest-activity': { body: { guest_sessions: 3, active_guest_sessions: 1, searches: 6, consents_active: 0, consents_withdrawn: 0 } },
      'POST /api/grants/g1/replace': { status: 201, body: fresh },
    })
    renderApp(
      <Routes>
        <Route element={<Page ev={ev} />}>
          <Route index element={<EventSharing />} />
        </Route>
      </Routes>,
    )
    await userEvent.click(await screen.findByRole('button', { name: 'Replace Family and make a QR code' }))
    const d = await screen.findByRole('dialog')
    await userEvent.click(within(d).getByRole('checkbox', { name: /previously printed qr codes/i }))
    await userEvent.type(within(d).getByRole('textbox', { name: /type replace to confirm/i }), 'REPLACE')
    await userEvent.click(within(d).getByRole('button', { name: 'Replace link' }))
    await userEvent.click(await screen.findByRole('button', { name: /Design poster/ }))
    return m
  }

  it('shows each link’s usage as counts only', async () => {
    mockFetch({
      'GET /api/events/e1/grants': { body: [grant()] },
      'GET /api/events/e1/albums': { body: [] },
      'GET /api/events/e1/guest-activity': { body: { guest_sessions: 3, active_guest_sessions: 1, searches: 6, consents_active: 0, consents_withdrawn: 0 } },
    })
    renderApp(
      <Routes>
        <Route element={<Page ev={event()} />}>
          <Route index element={<EventSharing />} />
        </Route>
      </Routes>,
    )
    expect(await screen.findByText(/3 visits · 6 searches/)).toBeInTheDocument()
  })

  it('replaces a link only after confirming, then offers the poster for the new link', async () => {
    const m = await open()
    expect(m.calls.filter((c) => c.key === 'POST /api/grants/g1/replace')).toHaveLength(1)
    expect(await screen.findByRole('dialog', { name: 'QR code and poster' })).toBeInTheDocument()
    expect(screen.getByLabelText('Poster preview')).toBeInTheDocument()
  })

  it('warns before replacing: printed QR warning, live guest impact, and verification lock', async () => {
    mockFetch({
      'GET /api/events/e1/grants': { body: [grant({ kind: 'password' })] },
      'GET /api/events/e1/albums': { body: [] },
      'GET /api/events/e1/guest-activity': { body: { guest_sessions: 0, active_guest_sessions: 0, searches: 0, consents_active: 0, consents_withdrawn: 0 } },
    })
    renderApp(
      <Routes>
        <Route element={<Page ev={event()} />}>
          <Route index element={<EventSharing />} />
        </Route>
      </Routes>,
    )
    await userEvent.click(await screen.findByRole('button', { name: 'Replace Family and make a QR code' }))
    const d = await screen.findByRole('dialog')
    expect(within(d).getByText(/printed this qr code/i)).toBeInTheDocument()
    expect(within(d).getByText(/same password/i)).toBeInTheDocument()
    expect(within(d).getByRole('button', { name: 'Replace link' })).toBeDisabled()
  })

  it('downloads the poster as PNG and as a print-size PDF, and keeps the story size PNG-only', async () => {
    await open()
    await userEvent.click(await screen.findByRole('button', { name: 'Download PNG' }))
    expect(saved.at(-1)?.name).toBe('priya-arjun-qr-photo-a4.png')
    await userEvent.click(screen.getByRole('button', { name: 'Download PDF' }))
    await waitFor(() => expect(saved.at(-1)?.name).toBe('priya-arjun-qr-photo-a4.pdf'))
    expect((saved[saved.length - 1]!.blob as Blob).type).toBe('application/pdf')
    await userEvent.click(screen.getByRole('combobox', { name: 'Size' }))
    await userEvent.click(await screen.findByRole('option', { name: /Phone story/ }))
    expect(screen.getByRole('button', { name: 'Download PDF' })).toBeDisabled()
  })

  it('changes design and words, and only offers what the event has', async () => {
    mockFetch({
      'GET /api/events/e1/grants': { body: [grant()] },
      'GET /api/events/e1/albums': { body: [] },
      'GET /api/events/e1/guest-activity': { body: { guest_sessions: 0, active_guest_sessions: 0, searches: 0, consents_active: 0, consents_withdrawn: 0 } },
      'POST /api/grants/g1/replace': { status: 201, body: fresh },
    })
    renderApp(
      <Routes>
        <Route element={<Page ev={event({ event_date: null, location: null, face_search_enabled: false })} />}>
          <Route index element={<EventSharing />} />
        </Route>
      </Routes>,
    )
    await userEvent.click(await screen.findByRole('button', { name: 'Replace Family and make a QR code' }))
    const d = await screen.findByRole('dialog')
    await userEvent.click(within(d).getByRole('checkbox', { name: /previously printed qr codes/i }))
    await userEvent.type(within(d).getByRole('textbox', { name: /type replace to confirm/i }), 'REPLACE')
    await userEvent.click(within(d).getByRole('button', { name: 'Replace link' }))
    await userEvent.click(await screen.findByRole('button', { name: /Design poster/ }))
    expect(screen.getByRole('textbox', { name: 'Headline' })).toHaveValue('Scan to find your photos')
    expect(screen.getByRole('textbox', { name: 'Line under it' })).toHaveValue('Open the gallery on your phone.') // no selfie promise when face search is off
    expect(screen.getByRole('checkbox', { name: 'Date' })).toBeDisabled()
    expect(screen.getByRole('checkbox', { name: 'Place' })).toBeDisabled()
    expect(screen.getByRole('checkbox', { name: 'Cover photo' })).toBeDisabled() // no cover chosen
    await userEvent.clear(screen.getByRole('textbox', { name: 'Headline' }))
    await userEvent.type(screen.getByRole('textbox', { name: 'Headline' }), 'Find your photos')
    expect(screen.getByRole('textbox', { name: 'Headline' })).toHaveValue('Find your photos')
  })

  it('has a share kit that warns, prefills the message and opens WhatsApp and e-mail without our servers', async () => {
    await open()
    expect(screen.getByText(/Anyone with this link or QR code can open the gallery/)).toBeInTheDocument()
    const message = screen.getByRole('textbox', { name: 'Message' }) as HTMLTextAreaElement
    expect(message.value).toContain('Priya & Arjun')
    expect(message.value).toContain('/g/secretTOKEN')
    const wa = screen.getByRole('link', { name: 'WhatsApp' })
    expect(wa.getAttribute('href')).toBe(`https://wa.me/?text=${encodeURIComponent(message.value)}`)
    expect(wa).toHaveAttribute('rel', 'noopener noreferrer')
    expect(screen.getByRole('link', { name: 'E-mail' }).getAttribute('href')).toMatch(/^mailto:\?subject=/)
  })
})
