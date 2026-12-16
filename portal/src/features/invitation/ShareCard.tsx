import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useMemo, useState } from 'react'
import { invitationApi } from '../../api/photographer'
import type { EventItem, InvitationState } from '../../api/types'
import { Alert, Badge, Button, Card, ConfirmDialog, Icon, useToast } from '../../components/ui'
import { QrStudioDialog } from '../qr/QrStudioDialog'
import { mailtoLink, whatsappLink } from '../qr/share'
import { inviteMessage } from './invitationModel'

const linkBtn = 'inline-flex min-h-9 items-center rounded-lg border border-line-strong px-3 text-sm font-medium hover:bg-paper'

/** Share the invitation: the link, a message for WhatsApp and mail, the QR poster, and "replace the link". */
export function ShareCard({ event, state, onState }: { event: EventItem; state: InvitationState; onState: (s: InvitationState) => void }) {
  const toast = useToast()
  const qc = useQueryClient()
  const [qr, setQr] = useState(false)
  const [confirm, setConfirm] = useState(false)
  const path = state.link_path
  const url = path ? `${window.location.origin}${path}` : ''
  const content = state.published ?? state.draft
  const title = content?.title ?? event.name
  const message = useMemo(() => (content && url ? inviteMessage(title, content, url) : ''), [content, title, url])
  const replace = useMutation({
    mutationFn: () => invitationApi.replaceLink(event.id),
    onSuccess: (s) => {
      setConfirm(false)
      onState(s)
      void qc.invalidateQueries({ queryKey: ['invitation', event.id] })
      toast.show('The link was replaced. The old link and every QR code made from it stopped working.', 'success')
    },
    onError: () => setConfirm(false),
  })
  const copy = async (text: string, done: string) => {
    try {
      await navigator.clipboard.writeText(text)
      toast.show(done, 'success')
    } catch {
      toast.show('Copy failed - select the text and copy it manually.', 'error')
    }
  }
  if (!path) return null
  const live = state.live
  return (
    <Card>
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="font-display text-lg font-semibold">Share the invitation</h2>
        <Badge tone={live ? 'good' : 'warn'}>{live ? 'Link is on' : 'Link is off'}</Badge>
        {state.rules.has_password && (
          <Badge tone="neutral">
            <Icon name="lock" className="mr-1 size-3.5" aria-hidden="true" />
            Password
          </Badge>
        )}
      </div>
      {!live && <p className="mt-2 text-sm text-muted">Nobody can see anything at this link until you publish. You can already copy it and print the QR code.</p>}
      <p className="mt-3 break-all rounded-lg bg-paper px-3 py-2 text-sm" data-testid="invite-url">
        {url}
      </p>
      <div className="mt-3 flex flex-wrap gap-2">
        <Button size="sm" variant="secondary" onClick={() => void copy(url, 'Link copied.')}>
          Copy link
        </Button>
        <Button size="sm" variant="secondary" onClick={() => void copy(message, 'Message copied.')} disabled={!message}>
          Copy message
        </Button>
        <a className={linkBtn} href={whatsappLink(message)} target="_blank" rel="noopener noreferrer">
          WhatsApp
        </a>
        <a className={linkBtn} href={mailtoLink(event.name, message, `Invitation: ${title}`)}>
          E-mail
        </a>
        <Button size="sm" variant="secondary" onClick={() => setQr(true)}>
          QR code and card
        </Button>
        {live && (
          <a className={linkBtn} href={path} target="_blank" rel="noopener noreferrer">
            Open as a guest
          </a>
        )}
      </div>
      <p className="mt-3 text-sm text-muted">
        Anyone with this link can read the invitation and reply, so send it only to the people it is for. It is separate from your photo gallery link: opening it never shows a photo of the event.
      </p>
      <div className="mt-3">
        <Button size="sm" variant="ghost" onClick={() => setConfirm(true)}>
          Replace the link…
        </Button>
      </div>
      {replace.error && <Alert className="mt-3">{replace.error.message}</Alert>}
      <QrStudioDialog created={qr ? { id: path, path } : null} event={event} purpose="invitation" message={message} onClose={() => setQr(false)} />
      <ConfirmDialog open={confirm} title="Replace the invitation link?" confirmLabel="Replace the link" danger busy={replace.isPending} error={replace.error?.message} onConfirm={() => replace.mutate()} onClose={() => setConfirm(false)}>
        The old link stops working straight away, and so does every QR code or poster made from it. Replies you have already received are kept. You will need to send the new link to your guests.
      </ConfirmDialog>
    </Card>
  )
}
