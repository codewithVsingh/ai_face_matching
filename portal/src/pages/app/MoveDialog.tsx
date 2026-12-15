import { useMemo, useState } from 'react'
import { Alert, Button, Dialog, SelectField } from '../../components/ui'
import { buildTree, flattenTree } from '../../lib/folders'
import { useAlbums, useFolders } from './queries'

type Props = {
  open: boolean
  eventId: string
  count: number
  /** replaces the default "Move N photos" (the same picker chooses an upload destination) */
  title?: string
  confirmLabel?: string
  busy?: boolean
  error?: string | null
  onClose: () => void
  onMove: (albumId: string | null, folderId: string | null) => void
}

/** "Move to album / folder" for one photo or a selection. */
export function MoveDialog({ open, eventId, count, title, confirmLabel, busy, error, onClose, onMove }: Props) {
  return (
    <Dialog open={open} onClose={onClose} title={title ?? `Move ${count} photo${count === 1 ? '' : 's'}`} size="sm">
      <MoveForm eventId={eventId} confirmLabel={confirmLabel} busy={busy} error={error} onClose={onClose} onMove={onMove} />
    </Dialog>
  )
}

// mounted only while the dialog is open, so the selection always starts empty
function MoveForm({ eventId, confirmLabel = 'Move', busy, error, onClose, onMove }: Pick<Props, 'eventId' | 'confirmLabel' | 'busy' | 'error' | 'onClose' | 'onMove'>) {
  const albums = useAlbums(eventId)
  const [albumId, setAlbumId] = useState('')
  const [folderId, setFolderId] = useState('')
  const folders = useFolders(albumId || null)
  const options = useMemo(() => flattenTree(buildTree(folders.data ?? [])), [folders.data])
  return (
    <div className="space-y-4">
      <SelectField
        label="Album"
        value={albumId}
        onChange={(e) => {
          setAlbumId(e.target.value)
          setFolderId('')
        }}
      >
        <option value="">No album (unfiled)</option>
        {albums.data?.map((a) => (
          <option key={a.id} value={a.id}>
            {a.title}
          </option>
        ))}
      </SelectField>
      {albumId && (
        <SelectField label="Folder" value={folderId} onChange={(e) => setFolderId(e.target.value)}>
          <option value="">Album root</option>
          {options.map(({ folder, depth }) => (
            <option key={folder.id} value={folder.id}>
              {'\u00A0\u00A0'.repeat(depth)}
              {folder.name}
            </option>
          ))}
        </SelectField>
      )}
      {error && <Alert>{error}</Alert>}
      <div className="flex justify-end gap-2 pt-2">
        <Button variant="ghost" onClick={onClose}>
          Cancel
        </Button>
        <Button loading={busy} onClick={() => onMove(albumId || null, folderId || null)}>
          {confirmLabel}
        </Button>
      </div>
    </div>
  )
}
