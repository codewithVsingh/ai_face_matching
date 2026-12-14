import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { guestExports } from '../../api/guest'
import type { GuestExportScope } from '../../api/types'
import { Alert, Button } from '../../components/ui'
import { useGuestSession } from '../../lib/session'
import { isBusy } from '../../lib/exports'
import { ExportList } from './ExportList'

/**
 * "Download as ZIP" for a guest: asks the server to build it, then polls until it is ready.
 * Only shown when the link allows downloads. The same bar sits above All photos, Favourites and
 * My photos; `scope` says which of those this one packs.
 */
export function GuestDownloads({ scope, albumId, count, label }: { scope: GuestExportScope; albumId?: string; count: number; label: string }) {
  const session = useGuestSession().data
  const qc = useQueryClient()
  const list = useQuery({
    queryKey: ['guest', 'exports'],
    queryFn: guestExports.list,
    enabled: !!session?.can_download,
    refetchInterval: (q) => (q.state.data?.some(isBusy) ? 2500 : false),
  })
  const create = useMutation({
    mutationFn: () => guestExports.create(scope, albumId),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['guest', 'exports'] }),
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
        <Button variant="secondary" size="sm" loading={create.isPending} disabled={count === 0} onClick={() => create.mutate()}>
          {label}
        </Button>
        <p className="text-sm text-muted">
          {quality === 'original' ? 'Full-size photos, with location and camera details removed.' : 'Web-size photos, ready to share.'}
        </p>
      </div>
      {create.error && <Alert className="mt-3">{create.error.message}</Alert>}
      {remove.error && <Alert className="mt-3">{remove.error.message}</Alert>}
      <ExportList
        heading="Your downloads"
        items={list.data ?? []}
        removingId={remove.isPending ? remove.variables : null}
        onRemove={(id) => remove.mutate(id)}
      />
    </div>
  )
}
