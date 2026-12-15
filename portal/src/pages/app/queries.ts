import { useInfiniteQuery, useQuery } from '@tanstack/react-query'
import { albums, assets, eventTeam, events, grants } from '../../api/photographer'
import type { Processing } from '../../api/types'
import type { AssetFilter } from '../../api/photographer'

export const useEvent = (id: string) => useQuery({ queryKey: ['event', id], queryFn: () => events.get(id) })
export const useAlbums = (eventId: string) => useQuery({ queryKey: ['albums', eventId], queryFn: () => albums.list(eventId) })
export const useFolders = (albumId: string | null) =>
  useQuery({ queryKey: ['folders', albumId], queryFn: () => albums.folders(albumId as string), enabled: !!albumId })

/** Pages of photos (100 at a time). Re-polls every 3 s while any photo is still being processed. */
export function useAssets(eventId: string, filter: AssetFilter) {
  return useInfiniteQuery({
    queryKey: ['assets', eventId, filter],
    initialPageParam: 0,
    queryFn: ({ pageParam }) => assets.page(eventId, filter, pageParam),
    getNextPageParam: (last, all) => {
      const loaded = all.reduce((n, p) => n + p.items.length, 0)
      return loaded < last.total ? loaded : undefined
    },
    refetchInterval: (q) =>
      q.state.data?.pages.some((p) => p.items.some((a) => a.status === 'uploaded' || a.status === 'processing')) ? 3000 : false,
  })
}

export const useEventTeam = (eventId: string) => useQuery({ queryKey: ['event-team', eventId], queryFn: () => eventTeam.get(eventId) })
export const useGrants = (eventId: string) => useQuery({ queryKey: ['grants', eventId], queryFn: () => grants.list(eventId) })
export const pendingCount = (p?: Processing) => (p?.assets.uploaded ?? 0) + (p?.assets.processing ?? 0)

/** Processing counters. `poll` forces/stops polling; by default it polls while photos are pending. */
export const useProcessing = (eventId: string, poll?: boolean) =>
  useQuery({
    queryKey: ['processing', eventId],
    queryFn: () => events.processing(eventId),
    refetchInterval: (q) => ((poll ?? pendingCount(q.state.data) > 0) ? 3000 : false),
  })

/** How many photos are in this event's trash (cheap: one row requested, only the total is used). */
export const useTrashCount = (eventId: string) =>
  useQuery({
    queryKey: ['assets', eventId, 'trash-count'],
    queryFn: async () => (await assets.page(eventId, { trash: true }, 0, 1)).total,
    enabled: !!eventId,
  })
