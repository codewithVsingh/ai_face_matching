import { useState } from 'react'
import { Alert, Button, Dialog, TextAreaField } from '../../components/ui'
import type { GuestProofState } from '../../api/types'
import { plural } from './proofModel'
import { useSubmitSelection } from './guestHooks'

export function SubmitDialog({ open, state, onClose }: { open: boolean; state: GuestProofState; onClose: () => void }) {
  return (
    <Dialog open={open} onClose={onClose} title="Submit your final selection" size="md">
      <SubmitForm state={state} onClose={onClose} />
    </Dialog>
  )
}

function SubmitForm({ state, onClose }: { state: GuestProofState; onClose: () => void }) {
  const [note, setNote] = useState('')
  const submit = useSubmitSelection(onClose)
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault()
        submit.mutate(note)
      }}
      className="space-y-4"
    >
      <p className="text-[15px]">
        You are about to send <strong>{plural(state.counts.selected, 'photo')}</strong> to the studio.
      </p>
      <p className="text-sm text-muted">After you submit you cannot change your choices. If you need to, the studio can reopen your selection.</p>
      <TextAreaField label="A message for the studio (optional)" value={note} onChange={(e) => setNote(e.target.value)} maxLength={1000} rows={3} />
      {submit.error && <Alert>{submit.error.message}</Alert>}
      <div className="flex justify-end gap-2 pt-1">
        <Button variant="ghost" onClick={onClose}>
          Keep choosing
        </Button>
        <Button type="submit" loading={submit.isPending}>
          Submit final selection
        </Button>
      </div>
    </form>
  )
}
