import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useMemo, useRef, useState } from 'react'
import { posterApi } from '../../api/billing'
import type { PosterDesign, PosterFontId } from '../../api/billing'
import { assets as assetsApi } from '../../api/photographer'
import type { EventItem } from '../../api/types'
import { Alert, Button, CheckField, Dialog, SelectField, TextAreaField, TextField, useToast } from '../../components/ui'
import { formatDate } from '../../lib/format'
import { FONTS, loadFont } from '../gallery/fonts'
import type { FontId } from '../gallery/fonts'
import { useWorkspaceProfile } from '../../lib/workspace'
import { canvasBlob, drawPoster, loadImage } from './drawPoster'
import type { PosterAssets } from './drawPoster'
import { INVITATION_HEADLINE, INVITATION_SUBLINE, SIZES, TEMPLATES, defaultHeadline, defaultSubline, safeAccent } from './layout'
import type { SizeKey, TemplateKey } from './layout'
import { jpegToPdf } from './pdf'
import { defaultMessage, fileStem, mailtoLink, whatsappLink } from './share'

const save = (blob: Blob, name: string) => {
  const a = document.createElement('a')
  a.href = URL.createObjectURL(blob)
  a.download = name
  a.click()
  setTimeout(() => URL.revokeObjectURL(a.href), 1000)
}

/** What the poster designer needs of a link: which one it is and where it opens. */
export type QrLink = { id: string; path: string }
export type QrPurpose = 'gallery' | 'invitation'

/** Poster designer and share kit for one link. Everything happens in the browser: the link's secret
 * is never sent anywhere, and closing this window forgets it (a gallery link is shown once, by design;
 * an invitation link is always available to the studio). */
export function QrStudioDialog({ created, event, onClose, purpose = 'gallery', message }: { created: QrLink | null; event: EventItem; onClose: () => void; purpose?: QrPurpose; message?: string }) {
  return (
    <Dialog open={created !== null} onClose={onClose} title={purpose === 'invitation' ? 'QR code and card for the invitation' : 'QR code and poster'} size="xl">
      {created && <Studio key={created.id} created={created} event={event} purpose={purpose} startMessage={message} />}
    </Dialog>
  )
}

function Studio({ created, event, purpose, startMessage }: { created: QrLink; event: EventItem; purpose: QrPurpose; startMessage?: string }) {
  const invitation = purpose === 'invitation'
  const toast = useToast()
  const profile = useWorkspaceProfile().data
  const canvas = useRef<HTMLCanvasElement>(null)
  const url = `${window.location.origin}${created.path}`
  const [template, setTemplate] = useState<TemplateKey>('photo')
  const [size, setSize] = useState<SizeKey>('a4')
  const [headline, setHeadline] = useState(invitation ? INVITATION_HEADLINE : defaultHeadline())
  const [subline, setSubline] = useState(invitation ? INVITATION_SUBLINE : defaultSubline(event.face_search_enabled))
  const [showPhoto, setShowPhoto] = useState(!!event.cover_url)
  const [showDate, setShowDate] = useState(!!event.event_date)
  const [showPlace, setShowPlace] = useState(!!event.location)
  const [showStudio, setShowStudio] = useState(true)
  const [picked, setPicked] = useState<string | null>(null) // a colour the user chose beats the studio colour
  const accent = picked ?? safeAccent(profile?.brand_color)
  const [message, setMessage] = useState(() => startMessage ?? defaultMessage(event.name, url))
  const [assets, setAssets] = useState<PosterAssets>({ photo: null, logo: null })
  const [font, setFont] = useState<PosterFontId>('system')
  const [bg, setBg] = useState<string | null>(null) // one of this event's own photos, for the photo design
  const qc = useQueryClient()
  // Phase 22 (P13-2): the design the studio saved last time comes back the next time (galleries only; the invitation card has its own words)
  const saved = useQuery({ queryKey: ['poster-design', event.id], queryFn: () => posterApi.get(event.id), enabled: !invitation })
  const hydrated = useRef(false)
  useEffect(() => {
    const d = saved.data?.design
    if (!d || hydrated.current) return
    hydrated.current = true
    setTemplate(d.template)
    setSize(d.size)
    setHeadline(d.headline || defaultHeadline())
    setSubline(d.subline)
    setPicked(d.accent ? safeAccent(d.accent) : null)
    setFont(d.font)
    setShowPhoto(d.show_photo)
    setShowStudio(d.show_studio)
    setShowDate(d.show_date)
    setShowPlace(d.show_place)
    setBg(d.background_asset_id)
  }, [saved.data])
  const design: PosterDesign = { template, size, headline, subline, accent: picked, font, show_photo: showPhoto, show_studio: showStudio, show_date: showDate, show_place: showPlace, background_asset_id: bg }
  const saveDesign = useMutation({
    mutationFn: () => posterApi.save(event.id, design),
    onSuccess: () => {
      toast.show('Design saved. It will be here next time.', 'success')
      void qc.invalidateQueries({ queryKey: ['poster-design', event.id] })
    },
    onError: (e) => toast.show(e.message, 'error'),
  })

  useEffect(() => {
    let live = true
    const photoUrl = bg ? `/api/assets/${bg}/preview` : event.cover_url?.replace(/\/thumb$/, '/preview')
    void Promise.all([loadImage(photoUrl), loadImage(profile?.logo_url)]).then(([photo, logo]) => {
      if (live) setAssets({ photo, logo })
    })
    return () => {
      live = false
    }
  }, [event.cover_url, profile?.logo_url, bg])

  const meta = [showDate ? formatDate(event.event_date) : '', showPlace ? (event.location ?? '') : ''].filter(Boolean).join(' · ')
  const studioName = showStudio ? (profile?.name ?? '') : ''
  const options = useMemo(() => ({ template, size, showPhoto: showPhoto && !!assets.photo, showStudio: showStudio && (!!studioName || !!assets.logo) }), [template, size, showPhoto, assets.photo, showStudio, studioName, assets.logo])
  const content = useMemo(
    // only the code inside the poster carries ?s=qr, so a scan is told apart from a pasted link in the visit numbers;
    // the link people copy or send stays plain
    () => ({ headline, subline, eventName: event.name, meta, studioName, accent, url: `${url}?s=qr`, fontStack: font === 'system' ? undefined : FONTS[font as FontId].stack }),
    [headline, subline, event.name, meta, studioName, accent, url, font],
  )
  const drawn = useMemo(() => ({ ...assets, logo: showStudio ? assets.logo : null }), [assets, showStudio])

  useEffect(() => {
    const t = setTimeout(() => {
      // a bundled font is downloaded first (once); until then, or if that fails, the system font is drawn
      void (font === 'system' ? Promise.resolve() : loadFont(font as FontId).then(() => document.fonts?.load(`700 40px ${FONTS[font as FontId].stack}`))).finally(() => {
        if (canvas.current) drawPoster(canvas.current, options, content, drawn)
      })
    }, 150)
    return () => clearTimeout(t)
  }, [options, content, drawn, font])

  const stem = `${fileStem(event.name)}-qr-${template}-${size}`
  const redraw = () => {
    if (!canvas.current) return null
    drawPoster(canvas.current, options, content, drawn)
    return canvas.current
  }
  const png = async () => {
    const c = redraw()
    const b = c && (await canvasBlob(c, 'image/png'))
    if (b) save(b, `${stem}.png`)
    else toast.show('Could not create the image in this browser.', 'error')
  }
  const jpeg = async () => {
    const c = redraw()
    const b = c && (await canvasBlob(c, 'image/jpeg'))
    if (b) save(b, `${stem}.jpg`)
    else toast.show('Could not create the image in this browser.', 'error')
  }
  const pdf = async () => {
    const c = redraw()
    const mm = SIZES[size].mm
    const b = c && mm && (await canvasBlob(c, 'image/jpeg'))
    if (!b || !mm || !c) return toast.show('Could not create the PDF in this browser.', 'error')
    save(new Blob([jpegToPdf(new Uint8Array(await b.arrayBuffer()), c.width, c.height, mm) as BlobPart], { type: 'application/pdf' }), `${stem}.pdf`)
  }
  const copy = async (text: string, done: string) => {
    try {
      await navigator.clipboard.writeText(text)
      toast.show(done, 'success')
    } catch {
      toast.show('Copy failed - select the text and copy it manually.', 'error')
    }
  }
  const canShare = typeof navigator !== 'undefined' && 'share' in navigator

  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_22rem]">
      <div className="flex flex-col items-center gap-3 rounded-xl bg-paper p-4">
        <canvas ref={canvas} aria-label="Poster preview" className="h-auto max-h-[65dvh] w-auto max-w-full rounded-md bg-white shadow-md" />
        <p className="text-center text-sm text-muted">
          {SIZES[size].label}.{' '}
          {SIZES[size].mm
            ? 'Print at 100% (no “fit to page”) and test-scan it with a phone before printing many.'
            : 'Made for sharing on a phone or a screen.'}
        </p>
      </div>

      <div className="space-y-4">
        <SelectField label="Design" value={template} onChange={(e) => setTemplate(e.target.value as TemplateKey)} hint={TEMPLATES[template].hint}>
          {(Object.keys(TEMPLATES) as TemplateKey[]).map((k) => (
            <option key={k} value={k}>
              {TEMPLATES[k].label}
            </option>
          ))}
        </SelectField>
        <SelectField label="Size" value={size} onChange={(e) => setSize(e.target.value as SizeKey)}>
          {(Object.keys(SIZES) as SizeKey[]).map((k) => (
            <option key={k} value={k}>
              {SIZES[k].label}
            </option>
          ))}
        </SelectField>
        <TextField label="Headline" value={headline} maxLength={60} onChange={(e) => setHeadline(e.target.value)} />
        <TextField label="Line under it" value={subline} maxLength={100} onChange={(e) => setSubline(e.target.value)} />
        <div className="grid grid-cols-2 gap-x-3 gap-y-1">
          {template === 'photo' && size !== 'sticker' && (
            <CheckField label={bg ? 'Photo at the top' : 'Cover photo'} checked={showPhoto && (!!event.cover_url || !!bg)} disabled={!event.cover_url && !bg} onChange={(e) => setShowPhoto(e.target.checked)} />
          )}
          <CheckField label="Date" checked={showDate} disabled={!event.event_date} onChange={(e) => setShowDate(e.target.checked)} />
          <CheckField label="Place" checked={showPlace} disabled={!event.location} onChange={(e) => setShowPlace(e.target.checked)} />
          <CheckField label="Studio name and logo" checked={showStudio} onChange={(e) => setShowStudio(e.target.checked)} />
        </div>
        <SelectField label="Lettering" value={font} onChange={(e) => setFont(e.target.value as PosterFontId)} hint="Open-licence fonts bundled with the portal; nothing is fetched from another site.">
          <option value="system">Standard</option>
          {(Object.keys(FONTS) as FontId[]).map((k) => (
            <option key={k} value={k}>
              {FONTS[k].label}
            </option>
          ))}
        </SelectField>
        {template === 'photo' && size !== 'sticker' && <PhotoChoice eventId={event.id} value={bg} hasCover={!!event.cover_url} onChange={(id) => { setBg(id); if (id) setShowPhoto(true) }} />}
        <label className="flex items-center gap-3 text-sm font-medium">
          Colour
          <input
            type="color"
            value={accent}
            aria-label="Poster colour"
            onChange={(e) => setPicked(safeAccent(e.target.value))}
            className="h-9 w-14 cursor-pointer rounded border border-line-strong bg-paper p-0.5"
          />
          <span className="text-xs font-normal text-muted">Made dark enough for white text. The QR code stays black on white.</span>
        </label>
        <div className="flex flex-wrap gap-2">
          <Button onClick={() => void png()}>Download PNG</Button>
          {size === 'story' && (
            <Button variant="secondary" onClick={() => void jpeg()}>
              Download JPEG
            </Button>
          )}
          {!invitation && (
            <Button variant="ghost" loading={saveDesign.isPending} onClick={() => saveDesign.mutate()}>
              Save this design
            </Button>
          )}
          <Button variant="secondary" onClick={() => void pdf()} disabled={!SIZES[size].mm} title={SIZES[size].mm ? undefined : 'The phone story size is screen-only'}>
            Download PDF
          </Button>
        </div>

        <div className="space-y-2 border-t border-line pt-4">
          <h3 className="font-semibold">Share the link</h3>
          <Alert tone="warn">
            {invitation
              ? 'Anyone with this link or QR code can read the invitation and reply to it. Send it only to the people it is for.'
              : 'Anyone with this link or QR code can open the gallery. Send it only to the people it is for.'}
          </Alert>
          <TextAreaField label="Message" rows={3} value={message} onChange={(e) => setMessage(e.target.value)} />
          <div className="flex flex-wrap gap-2">
            <Button size="sm" variant="secondary" onClick={() => void copy(url, 'Link copied.')}>
              Copy link
            </Button>
            <Button size="sm" variant="secondary" onClick={() => void copy(message, 'Message copied.')}>
              Copy message
            </Button>
            <a className="inline-flex min-h-9 items-center rounded-lg border border-line-strong px-3 text-sm font-medium hover:bg-paper" href={whatsappLink(message)} target="_blank" rel="noopener noreferrer">
              WhatsApp
            </a>
            <a className="inline-flex min-h-9 items-center rounded-lg border border-line-strong px-3 text-sm font-medium hover:bg-paper" href={mailtoLink(event.name, message, invitation ? `Invitation: ${event.name}` : undefined)}>
              E-mail
            </a>
            {canShare && (
              <Button size="sm" variant="secondary" onClick={() => void navigator.share({ title: event.name, text: message }).catch(() => undefined)}>
                Share…
              </Button>
            )}
          </div>
          <p className="text-xs text-muted">WhatsApp and your mail app open with this text filled in; nothing is sent through EventLens.</p>
        </div>
      </div>
    </div>
  )
}

/** Pick the poster's top photo from this event's own photos (nothing is uploaded; only a photo id is saved). */
function PhotoChoice({ eventId, value, hasCover, onChange }: { eventId: string; value: string | null; hasCover: boolean; onChange: (id: string | null) => void }) {
  const [open, setOpen] = useState(false)
  const q = useQuery({
    queryKey: ['poster-photos', eventId],
    queryFn: () => assetsApi.page(eventId, {}, 0, 24, { sort: 'uploaded', dir: 'desc' }),
    enabled: open,
  })
  const ready = (q.data?.items ?? []).filter((a) => a.status === 'ready' && !a.hidden)
  return (
    <div>
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <Button size="sm" variant="secondary" onClick={() => setOpen((o) => !o)} aria-expanded={open}>
          {value ? 'Change the photo' : 'Choose a photo'}
        </Button>
        {value && hasCover && (
          <Button size="sm" variant="ghost" onClick={() => onChange(null)}>
            Use the cover photo
          </Button>
        )}
        {value && !hasCover && (
          <Button size="sm" variant="ghost" onClick={() => onChange(null)}>
            Remove
          </Button>
        )}
      </div>
      {open && (
        <ul role="list" className="mt-2 grid max-h-48 grid-cols-4 gap-1.5 overflow-y-auto">
          {q.isPending && <li className="col-span-4 text-sm text-muted">Loading…</li>}
          {ready.map((a) => (
            <li key={a.id}>
              <button type="button" onClick={() => { onChange(a.id); setOpen(false) }} aria-label={`Use ${a.original_filename}`} className={`block aspect-square w-full overflow-hidden rounded border-2 ${value === a.id ? 'border-brand-600' : 'border-transparent'}`}>
                <img src={a.thumb_url} alt="" loading="lazy" className="size-full object-cover" />
              </button>
            </li>
          ))}
          {q.data && ready.length === 0 && <li className="col-span-4 text-sm text-muted">No photos yet.</li>}
        </ul>
      )}
    </div>
  )
}
