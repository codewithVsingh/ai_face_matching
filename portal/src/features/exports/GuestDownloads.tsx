import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { guestExports } from '../../api/guest'
import type { GuestExportScope } from '../../api/types'
import { Alert, Button, useToast } from '../../components/ui'
import { useGuestSession } from '../../lib/session'
import { isBusy } from '../../lib/exports'
import { ExportList } from './ExportList'
import { useDownloadPin } from '../guest/DownloadPin'

/**
 * "Download as ZIP" for a guest: asks the server to build it, then polls until it is ready.
 * Only shown when the link allows downloads. The same bar sits above All photos, Favourites and
 * My photos; `scope` says which of those this one packs.
 */
export function GuestDownloads({ scope, albumId, collectionId, count, label, list: showList = true }: { scope: GuestExportScope; albumId?: string; collectionId?: string; count: number; label: string; list?: boolean }) {
  const session = useGuestSession().data
  const qc = useQueryClient()
  const toast = useToast()
  const pin = useDownloadPin()
  const list = useQuery({
    queryKey: ['guest', 'exports'],
    queryFn: guestExports.list,
    enabled: !!session?.can_download,
    refetchInterval: (q) => (q.state.data?.some(isBusy) ? 2500 : false),
  })
  const create = useMutation({
    mutationFn: () => guestExports.create(scope, albumId, undefined, collectionId),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['guest', 'exports'] })
      if (!showList) toast.show('Your ZIP is being prepared. You’ll find it under Downloads.', 'success')
    },
  })
  const remove = useMutation({
    mutationFn: (id: string) => guestExports.remove(id),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['guest', 'exports'] }),
  })
  if (!session?.can_download) return null
  const quality = session.download_quality
  return (
    <div className="mb-4">
      <div className="flex flex-wrap items-center gap-3">
        <Button variant="secondary" size="sm" loading={create.isPending} disabled={count === 0} onClick={() => pin.guard(() => create.mutate())}>
          {label}
        </Button>
        {showList && (
          <p className="text-sm text-muted">
            {quality === 'original' ? 'Full-size photos, with location and camera details removed.' : 'Web-size photos, ready to share.'}
          </p>
        )}
      </div>
      {pin.dialog}
      {create.error && <Alert className="mt-3">{create.error.message}</Alert>}
      {remove.error && <Alert className="mt-3">{remove.error.message}</Alert>}
      {showList && (
        <ExportList
          heading="Your downloads"
          items={list.data ?? []}
          removingId={remove.isPending ? remove.variables : null}
          onRemove={(id) => remove.mutate(id)}
        />
      )}
    </div>
  )
}
