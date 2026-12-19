import { useMutation } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { QRCodeCanvas } from 'qrcode.react'
import { grants } from '../../api/photographer'
import type { Asset, EventItem } from '../../api/types'
import { Alert, Button, Dialog, Switch, useToast } from '../../components/ui'
import { can } from '../../lib/events'
import { mailtoLink, whatsappLink } from '../qr/share'

/** A link that opens ONE photo (mount it with `key` = the photo, so the download choice starts off for each photo).
 * The same photo and download choice always gives the same link, so tapping
 *  again never piles up links; the gallery's PIN, closing date and view-only setting still apply to it. */
export function QuickShareDialog({ event, asset, onClose }: { event: EventItem; asset: Asset | null; onClose: () => void }) {
  const toast = useToast()
  const [download, setDownload] = useState(false)
  const canDownload = can(event, 'links.download_toggle')
  const share = useMutation({ mutationFn: (v: { id: string; download: boolean }) => grants.quickShare(event.id, v.id, { can_download: v.download }) })
  const { mutate, reset } = share
  const id = asset?.id

  useEffect(() => {
    if (id) mutate({ id, download })
    else reset()
  }, [id, download, mutate, reset])

  const url = share.data ? share.data.url : ''
  const message = `A photo from ${event.name}: ${url}`
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(url)
      toast.show('Link copied.', 'success')
    } catch {
      toast.show('Copy failed - select the link and copy it manually.', 'error')
    }
  }
  return (
    <Dialog open={asset !== null} onClose={onClose} title="Share this photo" size="md" footer={<Button onClick={onClose}>Done</Button>}>
      {asset && (
        <div className="space-y-4">
          <p className="text-sm text-muted">
            This link opens only <strong className="break-all text-ink">{asset.original_filename}</strong>. Nothing else in the gallery is shown through it.
          </p>
          {share.isError && <Alert tone="bad">{share.error.message}</Alert>}
          {share.isPending && <p className="text-sm text-muted" role="status">Making the link…</p>}
          {share.data && (
            <>
              <div className="flex gap-2">
                <input readOnly value={url} aria-label="Photo link" onFocus={(e) => e.currentTarget.select()} className="h-11 min-w-0 flex-1 rounded-lg border border-line-strong bg-paper px-3 text-sm" />
                <Button variant="secondary" onClick={copy}>
                  Copy
                </Button>
              </div>
              <div className="flex flex-wrap gap-2">
                <a className="ui-button inline-flex h-9 items-center rounded-lg border border-line-strong px-3 text-sm font-medium hover:bg-paper" href={whatsappLink(message)} target="_blank" rel="noopener noreferrer">
                  Send with WhatsApp
                </a>
                <a className="ui-button inline-flex h-9 items-center rounded-lg border border-line-strong px-3 text-sm font-medium hover:bg-paper" href={mailtoLink(event.name, message, `A photo from ${event.name}`)}>
                  Write an e-mail
                </a>
              </div>
              <div className="flex justify-center rounded-xl bg-paper p-4">
                <QRCodeCanvas value={url} size={160} marginSize={2} level="M" title="QR code for the photo link" />
              </div>
            </>
          )}
          {canDownload && (
            <div className="flex items-center justify-between gap-3 rounded-lg border border-line px-3 py-2">
              <span className="text-sm">Let guests download this photo</span>
              <Switch label="Let guests download this photo" checked={download} onChange={setDownload} disabled={share.isPending} />
            </div>
          )}
          <p className="text-xs text-muted">
            The gallery’s PIN, closing date and view-only setting still apply. To end the link, revoke it under Sharing (it is listed as “Photo: …”).
          </p>
        </div>
      )}
    </Dialog>
  )
}
