import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import type { QueryClient } from '@tanstack/react-query'
import { guest } from '../../api/guest'
import type { GuestAsset } from '../../api/types'

export const useGuestAlbums = () => useQuery({ queryKey: ['guest', 'albums'], queryFn: guest.albums })
export const useGuestFavorites = () => useQuery({ queryKey: ['guest', 'favorites'], queryFn: guest.favorites })
export const useGuestMatches = () => useQuery({ queryKey: ['guest', 'matches'], queryFn: guest.matches })

export function useGuestAssets(albumId?: string) {
  return useInfiniteQuery({
    queryKey: ['guest', 'assets', albumId ?? 'all'],
    initialPageParam: 0,
    queryFn: ({ pageParam }) => guest.assets(pageParam, albumId),
    getNextPageParam: (last, all) => {
      const loaded = all.reduce((n, p) => n + p.items.length, 0)
      return loaded < last.total ? loaded : undefined
    },
  })
}

const withFlag = (list: GuestAsset[], id: string, on: boolean) => list.map((a) => (a.id === id ? { ...a, favorite: on } : a))

/** Flip the heart everywhere the photo appears, without waiting for a refetch. */
function patchCaches(qc: QueryClient, id: string, on: boolean) {
  qc.setQueriesData<{ pages: { items: GuestAsset[] }[] }>({ queryKey: ['guest', 'assets'] }, (d) =>
    d && { ...d, pages: d.pages.map((p) => ({ ...p, items: withFlag(p.items, id, on) })) },
  )
  qc.setQueryData<{ matches: GuestAsset[] } | undefined>(['guest', 'matches'], (d) => d && { ...d, matches: withFlag(d.matches, id, on) })
}

export function useToggleFavorite() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ id, on }: { id: string; on: boolean }) => guest.setFavorite(id, on),
    onMutate: ({ id, on }) => patchCaches(qc, id, on),
    onError: (_e, { id, on }) => patchCaches(qc, id, !on), // roll back
    onSettled: () => qc.invalidateQueries({ queryKey: ['guest', 'favorites'] }),
  })
}
