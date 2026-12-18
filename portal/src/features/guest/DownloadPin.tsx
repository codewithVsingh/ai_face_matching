import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { guest } from '../../api/guest'
import { ApiError } from '../../api/http'
import { Alert, Button, Dialog, TextField } from '../../components/ui'
import { useGuestSession } from '../../lib/session'

/**
 * Phase 25: some galleries ask for a download PIN before the first download. `guard(action)` runs the
 * action at once when no PIN is needed (or it was already typed in this visit); otherwise it asks for
 * the PIN first and then runs the action. Looking at photos never needs the PIN.
 */
export function useDownloadPin() {
  const session = useGuestSession().data
  const [pending, setPending] = useState<(() => void) | null>(null)
  const guard = (action: () => void) => {
    if (session?.download_pin_required) setPending(() => action)
    else action()
  }
  const dialog = (
    <DownloadPinDialog
      open={pending !== null}
      onClose={() => setPending(null)}
      onUnlocked={() => {
        const run = pending
        setPending(null)
        run?.()
      }}
    />
  )
  return { guard, dialog }
}

function DownloadPinDialog({ open, onClose, onUnlocked }: { open: boolean; onClose: () => void; onUnlocked: () => void }) {
  const qc = useQueryClient()
  const [pin, setPin] = useState('')
  const unlock = useMutation({
    mutationFn: () => guest.unlockDownloads(pin),
    onSuccess: (session) => {
      qc.setQueryData(['guest', 'session'], session)
      setPin('')
      onUnlocked()
    },
  })
  const wrong = unlock.error instanceof ApiError && unlock.error.code === 'wrong_download_pin'
  return (
    <Dialog open={open} onClose={onClose} title="Enter the download PIN" size="sm">
      <form
        className="space-y-4 px-6 pb-6 pt-3"
        onSubmit={(e) => {
          e.preventDefault()
          unlock.mutate()
        }}
      >
        <p className="text-[15px] text-muted">The photographer asks for a PIN before photos can be saved. You only need to enter it once during this visit.</p>
        <TextField
          label="Download PIN"
          type="text"
          inputMode="numeric"
          autoComplete="off"
          maxLength={8}
          value={pin}
          onChange={(e) => setPin(e.target.value.replace(/\D+/g, '').slice(0, 8))}
          autoFocus
          required
          error={wrong ? 'That PIN isn’t right.' : null}
        />
        {unlock.error && !wrong && <Alert>{unlock.error.message}</Alert>}
        <div className="flex justify-end gap-2">
          <Button type="button" variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" loading={unlock.isPending} disabled={pin.length < 4}>
            Unlock downloads
          </Button>
        </div>
      </form>
    </Dialog>
  )
}
