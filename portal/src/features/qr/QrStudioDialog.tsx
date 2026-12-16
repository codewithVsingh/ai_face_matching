import { useEffect, useMemo, useRef, useState } from 'react'
import type { EventItem } from '../../api/types'
import { Alert, Button, CheckField, Dialog, SelectField, TextAreaField, TextField, useToast } from '../../components/ui'
import { formatDate } from '../../lib/format'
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

  useEffect(() => {
    let live = true
    void Promise.all([loadImage(event.cover_url?.replace(/\/thumb$/, '/preview')), loadImage(profile?.logo_url)]).then(([photo, logo]) => {
      if (live) setAssets({ photo, logo })
    })
    return () => {
      live = false
    }
  }, [event.cover_url, profile?.logo_url])

  const meta = [showDate ? formatDate(event.event_date) : '', showPlace ? (event.location ?? '') : ''].filter(Boolean).join(' · ')
  const studioName = showStudio ? (profile?.name ?? '') : ''
  const options = useMemo(() => ({ template, size, showPhoto: showPhoto && !!assets.photo, showStudio: showStudio && (!!studioName || !!assets.logo) }), [template, size, showPhoto, assets.photo, showStudio, studioName, assets.logo])
  const content = useMemo(
    // only the code inside the poster carries ?s=qr, so a scan is told apart from a pasted link in the visit numbers;
    // the link people copy or send stays plain
    () => ({ headline, subline, eventName: event.name, meta, studioName, accent, url: `${url}?s=qr` }),
    [headline, subline, event.name, meta, studioName, accent, url],
  )
  const drawn = useMemo(() => ({ ...assets, logo: showStudio ? assets.logo : null }), [assets, showStudio])

  useEffect(() => {
    const t = setTimeout(() => {
      if (canvas.current) drawPoster(canvas.current, options, content, drawn)
    }, 150)
    return () => clearTimeout(t)
  }, [options, content, drawn])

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
            <CheckField label="Cover photo" checked={showPhoto && !!event.cover_url} disabled={!event.cover_url} onChange={(e) => setShowPhoto(e.target.checked)} />
          )}
          <CheckField label="Date" checked={showDate} disabled={!event.event_date} onChange={(e) => setShowDate(e.target.checked)} />
          <CheckField label="Place" checked={showPlace} disabled={!event.location} onChange={(e) => setShowPlace(e.target.checked)} />
          <CheckField label="Studio name and logo" checked={showStudio} onChange={(e) => setShowStudio(e.target.checked)} />
        </div>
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
