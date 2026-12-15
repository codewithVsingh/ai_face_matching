import { QRCodeCanvas } from 'qrcode.react'
import { Alert, Button, Dialog, useToast } from '../../components/ui'
import type { ProofClientCreated } from '../../api/types'
import { mailtoLink, whatsappLink } from '../qr/share'

/** The one place a client's private link is shown. Only its fingerprint is kept, so it cannot be shown again. */
export function ClientLinkDialog({
  created,
  eventName,
  proofingTitle,
  protectedByPassword,
  onClose,
}: {
  created: Pick<ProofClientCreated, 'name' | 'path'> | null
  eventName: string
  proofingTitle: string
  protectedByPassword: boolean
  onClose: () => void
}) {
  const toast = useToast()
  const url = created ? `${window.location.origin}${created.path}` : ''
  const message = created ? `Hi ${created.name}, please choose your photos from ${eventName} (${proofingTitle}) here: ${url}` : ''
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(url)
      toast.show('Link copied.', 'success')
    } catch {
      toast.show('Copy failed - select the link and copy it manually.', 'error')
    }
  }
  return (
    <Dialog open={created !== null} onClose={onClose} title={created ? `${created.name}’s private link` : 'Private link'} size="md" footer={<Button onClick={onClose}>Done</Button>}>
      {created && (
        <div className="space-y-4">
          <Alert tone="warn">
            Copy it now. For security the link is shown <strong>only once</strong>: we keep just a fingerprint of it. If it is lost, use “Replace link” on this client. Nothing is sent from here: you send it yourself.
          </Alert>
          <div className="flex gap-2">
            <input readOnly value={url} aria-label="Client link" onFocus={(e) => e.currentTarget.select()} className="h-11 min-w-0 flex-1 rounded-lg border border-line-strong bg-paper px-3 text-sm" />
            <Button variant="secondary" onClick={copy}>
              Copy
            </Button>
          </div>
          {protectedByPassword && <p className="text-sm text-muted">This client will also be asked for the password you chose. Give it to them separately.</p>}
          <div className="flex flex-wrap gap-2">
            <a className="ui-button inline-flex h-9 items-center rounded-lg border border-line-strong px-3 text-sm font-medium hover:bg-paper" href={whatsappLink(message)} target="_blank" rel="noopener noreferrer">
              Send with WhatsApp
            </a>
            <a className="ui-button inline-flex h-9 items-center rounded-lg border border-line-strong px-3 text-sm font-medium hover:bg-paper" href={mailtoLink(eventName, message)}>
              Write an e-mail
            </a>
          </div>
          <div className="flex justify-center rounded-xl bg-paper p-4">
            <QRCodeCanvas value={url} size={180} marginSize={2} level="M" title="QR code for the client link" />
          </div>
        </div>
      )}
    </Dialog>
  )
}
