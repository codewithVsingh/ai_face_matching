import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { eventExports } from '../../api/photographer'
import type { DownloadQuality } from '../../api/types'
import { Alert, Button, Dialog, SelectField } from '../../components/ui'
import { isBusy } from '../../lib/exports'
import { ExportList } from './ExportList'

/** The photographer's own ZIP of the event (or one album): originals exactly as uploaded, or web size. */
export function EventDownloadDialog({ open, eventId, albumId, albumTitle, onClose }: { open: boolean; eventId: string; albumId: string; albumTitle?: string; onClose: () => void }) {
  return (
    <Dialog open={open} onClose={onClose} title="Download photos" size="md" footer={<Button onClick={onClose}>Close</Button>}>
      <Body eventId={eventId} albumId={albumId} albumTitle={albumTitle} />
    </Dialog>
  )
}

function Body({ eventId, albumId, albumTitle }: { eventId: string; albumId: string; albumTitle?: string }) {
  const qc = useQueryClient()
  const [quality, setQuality] = useState<DownloadQuality>('original')
  const list = useQuery({
    queryKey: ['exports', eventId],
    queryFn: () => eventExports.list(eventId),
    refetchInterval: (q) => (q.state.data?.some(isBusy) ? 2500 : false),
  })
  const create = useMutation({
    mutationFn: () => eventExports.create(eventId, { quality, album_id: albumId || null }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['exports', eventId] }),
  })
  const remove = useMutation({
    mutationFn: (id: string) => eventExports.remove(eventId, id),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['exports', eventId] }),
  })
  return (
    <div className="space-y-4">
      <p className="text-[15px] text-muted">
        We pack {albumId ? <>the album “{albumTitle ?? 'selected'}”</> : 'every ready photo in this event'} into one ZIP in the background. You can close this window; come back and it will be waiting.
      </p>
      <SelectField label="What to include" value={quality} onChange={(e) => setQuality(e.target.value as DownloadQuality)}>
        <option value="original">Original files, exactly as uploaded</option>
        <option value="web">Web-size copies (smaller)</option>
      </SelectField>
      {create.error && <Alert>{create.error.message}</Alert>}
      <Button loading={create.isPending} onClick={() => create.mutate()}>
        Prepare download
      </Button>
      <ExportList heading="Your downloads for this event" items={list.data ?? []} removingId={remove.isPending ? remove.variables : null} onRemove={(id) => remove.mutate(id)} />
    </div>
  )
}
