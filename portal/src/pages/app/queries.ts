import { useInfiniteQuery, useQuery } from '@tanstack/react-query'
import { albums, assets, collectionsApi, drive, eventTeam, events, grants, proofings, removalRequests } from '../../api/photographer'
import type { Processing } from '../../api/types'
import type { AssetFilter, AssetSort } from '../../api/photographer'

export const useEvent = (id: string) => useQuery({ queryKey: ['event', id], queryFn: () => events.get(id) })
export const useAlbums = (eventId: string) => useQuery({ queryKey: ['albums', eventId], queryFn: () => albums.list(eventId) })
export const useCollections = (eventId: string, enabled = true) =>
  useQuery({ queryKey: ['collections', eventId], queryFn: () => collectionsApi.list(eventId), enabled: enabled && !!eventId })
export const useFolders = (albumId: string | null) =>
  useQuery({ queryKey: ['folders', albumId], queryFn: () => albums.folders(albumId as string), enabled: !!albumId })

/** Pages of photos (100 at a time). Re-polls every 3 s while any photo is still being processed. */
export function useAssets(eventId: string, filter: AssetFilter, sort: AssetSort = {}) {
  return useInfiniteQuery({
    queryKey: ['assets', eventId, filter, sort],
    initialPageParam: 0,
    queryFn: ({ pageParam }) => assets.page(eventId, filter, pageParam, 100, sort),
    getNextPageParam: (last, all) => {
      const loaded = all.reduce((n, p) => n + p.items.length, 0)
      return loaded < last.total ? loaded : undefined
    },
    refetchInterval: (q) =>
      q.state.data?.pages.some((p) => p.items.some((a) => a.status === 'uploaded' || a.status === 'processing')) ? 3000 : false,
  })
}

export const useProofings = (eventId: string, enabled = true) =>
  useQuery({ queryKey: ['proofings', eventId], queryFn: () => proofings.list(eventId), enabled: enabled && !!eventId })
export const useProofing = (id: string) => useQuery({ queryKey: ['proofing', id], queryFn: () => proofings.get(id), enabled: !!id })
export const useEventTeam = (eventId: string) => useQuery({ queryKey: ['event-team', eventId], queryFn: () => eventTeam.get(eventId) })
export const useGrants = (eventId: string) => useQuery({ queryKey: ['grants', eventId], queryFn: () => grants.list(eventId) })
export const pendingCount = (p?: Processing) => (p?.assets.uploaded ?? 0) + (p?.assets.processing ?? 0)

/** Processing counters. `poll` forces/stops polling; by default it polls while photos are pending. */
export const useProcessing = (eventId: string, poll?: boolean) =>
  useQuery({
    queryKey: ['processing', eventId],
    queryFn: () => events.processing(eventId),
    // bounded: only while something is waiting (or an upload is running), slower when the worker is down, never in a hidden tab
    refetchInterval: (q) => {
      const d = q.state.data
      const busy = poll ?? (pendingCount(d) > 0 || (d?.active_uploads ?? 0) > 0)
      if (!busy) return false
      return d?.worker && !d.worker.alive ? 10000 : 3000
    },
  })

/** How many photos are in this event's trash (cheap: one row requested, only the total is used). */
export const useTrashCount = (eventId: string) =>
  useQuery({
    queryKey: ['assets', eventId, 'trash-count'],
    queryFn: async () => (await assets.page(eventId, { trash: true }, 0, 1)).total,
    enabled: !!eventId,
  })

/** How many photos guests have asked to have removed and nobody has decided on yet. */
export const useRemovalCount = (eventId: string) =>
  useQuery({
    queryKey: ['removal-requests', eventId, 'open-count'],
    queryFn: async () => (await removalRequests.list(eventId, 'open')).open,
    enabled: !!eventId,
    refetchInterval: 60_000,
    refetchIntervalInBackground: false,
  })

/** Every album and folder of an event with counts and covers (the Photo Drive's left column). */
export const useDriveTree = (eventId: string) =>
  useQuery({ queryKey: ['drive-tree', eventId], queryFn: () => albums.tree(eventId), enabled: !!eventId })

/** Library counts (All, Favorites, Processing, ...) and the facets the filters offer. */
export const useDriveSummary = (eventId: string, poll?: boolean) =>
  useQuery({
    queryKey: ['drive-summary', eventId],
    queryFn: () => drive.summary(eventId),
    enabled: !!eventId,
    refetchInterval: poll ? 4000 : false,
  })

/** Everything a Photo Drive change can make stale, in one place. */
export const driveKeys = (eventId: string) => [
  ['assets', eventId],
  ['albums', eventId],
  ['collections', eventId],
  ['folders'],
  ['drive-tree', eventId],
  ['drive-summary', eventId],
  ['event', eventId],
  ['processing', eventId],
  ['account-usage'],
]
