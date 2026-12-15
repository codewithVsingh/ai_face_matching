import { useMutation } from '@tanstack/react-query'
import { useState } from 'react'
import { guestExtras } from '../../api/guest'
import { ApiError } from '../../api/http'
import { Alert, Button, Dialog, TextAreaField } from '../../components/ui'

const MAX = 300

/**
 * "Ask the studio to remove this photo". Anonymous: no name, no e-mail, nothing but an optional short
 * reason. The studio decides; nothing is hidden automatically.
 */
export function RemovalDialog(props: { assetId: string | null; studio: string; onClose: () => void }) {
  // a new photo (or closing) remounts the form, so a previous reason or answer never carries over
  return <RemovalForm key={props.assetId ?? 'none'} {...props} />
}

function RemovalForm({ assetId, studio, onClose }: { assetId: string | null; studio: string; onClose: () => void }) {
  const [reason, setReason] = useState('')
  const send = useMutation({ mutationFn: (id: string) => guestExtras.askRemoval(id, reason) })
  const done = send.isSuccess
  return (
    <Dialog
      open={assetId !== null}
      onClose={onClose}
      title="Ask the studio to remove this photo"
      size="sm"
      footer={
        done ? (
          <Button onClick={onClose}>Close</Button>
        ) : (
          <>
            <Button variant="secondary" onClick={onClose}>
              Cancel
            </Button>
            <Button loading={send.isPending} onClick={() => assetId && send.mutate(assetId)}>
              Send request
            </Button>
          </>
        )
      }
    >
      {done ? (
        <Alert tone="good">
          {send.data?.already ? 'You already asked about this photo. ' : 'Your request was sent. '}
          {studio || 'The studio'} will decide whether to hide or remove it. The photo is not removed automatically, and you stay
          anonymous.
        </Alert>
      ) : (
        <div className="space-y-4">
          <p className="text-sm text-muted">
            This goes to {studio || 'the studio'}. We don’t ask for your name or e-mail, and the photo is not removed automatically: the
            studio decides.
          </p>
          <TextAreaField
            label="Why? (optional)"
            rows={3}
            maxLength={MAX}
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            hint={`${reason.length}/${MAX} - please don’t put contact details or other people’s names here.`}
          />
          {send.error && (
            <Alert>
              {send.error instanceof ApiError && send.error.status === 429
                ? 'You have sent a lot of requests. Please try again later.'
                : 'The request didn’t go through. Please try again.'}
            </Alert>
          )}
        </div>
      )}
    </Dialog>
  )
}
