import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router'
import { guestExports } from '../../api/guest'
import { Alert, EmptyState } from '../../components/ui'
import { ExportList } from '../../features/exports/ExportList'
import { GuestDownloads } from '../../features/exports/GuestDownloads'
import { isBusy } from '../../lib/exports'
import { useGuestSession } from '../../lib/session'
import { useGuestFavorites, useGuestMatches, useGuestTree } from './hooks'

/** One place for every ZIP this visit has asked for, plus the ways to ask for more. */
export default function GuestDownloadsPage() {
  const s = useGuestSession().data
  const qc = useQueryClient()
  const tree = useGuestTree()
  const favs = useGuestFavorites()
  const matches = useGuestMatches()
  const enabled = !!s?.can_download
  const list = useQuery({
    queryKey: ['guest', 'exports'],
    queryFn: guestExports.list,
    enabled,
    refetchInterval: (q) => (q.state.data?.some(isBusy) ? 2500 : false),
  })
  const remove = useMutation({
    mutationFn: (id: string) => guestExports.remove(id),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['guest', 'exports'] }),
  })
  if (!s) return null
  if (!s.can_download)
    return (
      <div className="guest-page">
        <EmptyState title="Downloads aren’t enabled on this link" action={<Link to="/guest/albums" className="underline">Browse albums</Link>}>
          You can still look through every photo. Ask the photographer if you’d like copies.
        </EmptyState>
      </div>
    )
  const total = (tree.data?.albums.reduce((n, a) => n + a.photo_count, 0) ?? 0) + (tree.data?.unfiled_count ?? 0)
  const nFav = favs.data?.items.length ?? 0
  const nMatch = matches.data?.count ?? 0
  return (
    <div className="guest-page">
      <h1 className="guest-serif text-3xl">Downloads</h1>
      <p className="mt-1 text-sm text-muted">
        {s.download_quality === 'original' ? 'Full-size photos' : 'Web-size photos'}, with location and camera details removed. ZIPs are prepared in the background and stay available for a limited time.
      </p>
      <div className="mt-5 flex flex-col items-start gap-3">
        <GuestDownloads scope="all" albumId={s.album_id ?? undefined} count={total} label={`Download all ${total} photos`} list={false} />
        {nMatch > 0 && <GuestDownloads scope="matches" count={nMatch} label={`Download my ${nMatch} photo${nMatch === 1 ? '' : 's'}`} list={false} />}
        {nFav > 0 && <GuestDownloads scope="favorites" count={nFav} label={`Download ${nFav} favourite${nFav === 1 ? '' : 's'}`} list={false} />}
      </div>
      <p className="mt-2 text-sm text-muted">To download only some photos, open an album and choose <em>Select photos</em>.</p>
      {remove.error && <Alert className="mt-3">{remove.error.message}</Alert>}
      {list.data && list.data.length === 0 && <p className="mt-6 text-sm text-muted">Nothing prepared yet.</p>}
      <ExportList heading="Your downloads" items={list.data ?? []} removingId={remove.isPending ? remove.variables : null} onRemove={(id) => remove.mutate(id)} />
    </div>
  )
}
