import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { proofings } from '../../api/photographer'
import type { DownloadQuality, EventItem, Proofing } from '../../api/types'
import { Alert, Button, CheckField, Dialog, SelectField, TextAreaField, TextField, useToast } from '../../components/ui'
import { useAlbums, useCollections } from '../../pages/app/queries'
import { fromLocalInput, toLocalInput } from './proofModel'

type Props = {
  event: EventItem
  open: boolean
  /** null = a new proofing */
  editing: Proofing | null
  onClose: () => void
  onSaved: (p: Proofing) => void
}

export function ProofingDialog({ open, onClose, ...rest }: Props) {
  return (
    <Dialog open={open} onClose={onClose} title={rest.editing ? 'Proofing settings' : 'New proofing'} size="md">
      <ProofingForm onClose={onClose} {...rest} />
    </Dialog>
  )
}

const asCount = (v: string): number | null => {
  const n = Number.parseInt(v, 10)
  return Number.isFinite(n) && n > 0 ? n : null
}

// Mounted only while the dialog is open, so every new proofing starts from the safe defaults.
function ProofingForm({ event, editing, onClose, onSaved }: Omit<Props, 'open'>) {
  const qc = useQueryClient()
  const toast = useToast()
  const albums = useAlbums(event.id)
  const collections = useCollections(event.id)
  const [title, setTitle] = useState(editing?.title ?? '')
  const [instructions, setInstructions] = useState(editing?.instructions ?? '')
  const [scope, setScope] = useState('')
  const [min, setMin] = useState(editing?.min_select ? String(editing.min_select) : '')
  const [max, setMax] = useState(editing?.max_select ? String(editing.max_select) : '')
  const [deadline, setDeadline] = useState(toLocalInput(editing?.deadline_at))
  const [expires, setExpires] = useState(toLocalInput(editing?.link_expires_at))
  const [autoRemind, setAutoRemind] = useState(editing?.auto_remind ?? false)
  const [canDownload, setCanDownload] = useState(editing?.can_download ?? false)
  const [quality, setQuality] = useState<DownloadQuality>(editing?.download_quality ?? 'web')
  const lo = asCount(min)
  const hi = asCount(max)
  const range = lo && hi && lo > hi ? 'The minimum cannot be more than the maximum.' : null
  const save = useMutation({
    mutationFn: () => {
      const common = {
        title: title.trim(),
        instructions: instructions.trim() || null,
        min_select: lo,
        max_select: hi,
        deadline_at: fromLocalInput(deadline),
        can_download: canDownload,
        auto_remind: autoRemind,
        download_quality: canDownload ? quality : ('web' as const),
      }
      if (editing) {
        // an expiry that did not change is not sent (an old one would be refused as "in the past")
        const changed = expires !== toLocalInput(editing.link_expires_at)
        return proofings.patch(editing.id, { ...common, ...(changed ? { link_expires_at: fromLocalInput(expires) } : {}) })
      }
      return proofings.create(event.id, {
        ...common,
        album_id: scope.startsWith('album:') ? scope.slice(6) : null,
        collection_id: scope.startsWith('collection:') ? scope.slice(11) : null,
        link_expires_at: fromLocalInput(expires),
      })
    },
    onSuccess: (p) => {
      qc.invalidateQueries({ queryKey: ['proofings', event.id] })
      qc.invalidateQueries({ queryKey: ['proofing', p.id] })
      qc.invalidateQueries({ queryKey: ['grants', event.id] })
      toast.show(editing ? 'Changes saved.' : 'Proofing created.', 'success')
      onSaved(p)
    },
  })
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault()
        save.mutate()
      }}
      className="space-y-4"
    >
      <TextField label="Name" value={title} onChange={(e) => setTitle(e.target.value)} maxLength={100} placeholder="Album selection" required autoFocus />
      <TextAreaField
        label="Instructions for your clients (optional)"
        value={instructions}
        onChange={(e) => setInstructions(e.target.value)}
        maxLength={1000}
        rows={3}
        hint="Shown at the top of their page, for example “Choose your 60 favourites for the album.”"
      />
      {editing ? (
        <p className="text-sm text-muted">
          Photos they choose from: <strong>{editing.album_title ? `Album: ${editing.album_title}` : editing.collection_title ? `Collection: ${editing.collection_title}` : 'The whole event'}</strong> ({editing.total_photos}). This cannot be changed once clients are invited.
        </p>
      ) : (
        <SelectField label="Photos they choose from" value={scope} onChange={(e) => setScope(e.target.value)} hint="A private collection’s photos are only offered when you choose that collection.">
          <option value="">Whole event</option>
          {albums.data?.map((a) => (
            <option key={a.id} value={`album:${a.id}`}>
              Album: {a.title}
            </option>
          ))}
          {collections.data?.map((c) => (
            <option key={c.id} value={`collection:${c.id}`}>
              Collection: {c.title}
              {c.private ? ' (private)' : ''}
            </option>
          ))}
        </SelectField>
      )}
      <div className="grid gap-3 sm:grid-cols-2">
        <TextField label="At least (optional)" type="number" inputMode="numeric" min={1} value={min} onChange={(e) => setMin(e.target.value)} hint="They cannot submit with fewer." />
        <TextField label="At most (optional)" type="number" inputMode="numeric" min={1} value={max} onChange={(e) => setMax(e.target.value)} hint="They cannot select more." error={range} />
      </div>
      <TextField
        label="Selection deadline (optional)"
        type="datetime-local"
        value={deadline}
        onChange={(e) => setDeadline(e.target.value)}
        hint="After this time clients can look but not change anything. You can extend it, or set a past time to close selection now."
      />
      <CheckField
        label="Send one reminder before the deadline"
        hint="Two days before, to clients who have an e-mail or mobile number here and have not submitted."
        checked={autoRemind}
        onChange={(e) => setAutoRemind(e.target.checked)}
      />
      <TextField
        label="Links expire (optional)"
        type="datetime-local"
        value={expires}
        onChange={(e) => setExpires(e.target.value)}
        hint="Applies to every client link of this proofing, including the ones already sent."
      />
      <CheckField label="Allow clients to download photos" hint="Same as a gallery link: single photos or a ZIP of what they can see." checked={canDownload} onChange={(e) => setCanDownload(e.target.checked)} />
      {canDownload && (
        <SelectField label="What a download contains" value={quality} onChange={(e) => setQuality(e.target.value as DownloadQuality)}>
          <option value="web">Web size (with watermark)</option>
          <option value="original">Full-size original (details removed)</option>
        </SelectField>
      )}
      {save.error && <Alert>{save.error.message}</Alert>}
      <div className="flex justify-end gap-2 pt-1">
        <Button variant="ghost" onClick={onClose}>
          Cancel
        </Button>
        <Button type="submit" loading={save.isPending} disabled={!title.trim() || !!range}>
          {editing ? 'Save changes' : 'Create proofing'}
        </Button>
      </div>
    </form>
  )
}
