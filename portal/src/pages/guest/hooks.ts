import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import type { QueryClient } from '@tanstack/react-query'
import { guest, guestCorporate } from '../../api/guest'
import type { GuestAsset } from '../../api/types'

export const useGuestAlbums = () => useQuery({ queryKey: ['guest', 'albums'], queryFn: guest.albums })
export const useGuestTree = () => useQuery({ queryKey: ['guest', 'tree'], queryFn: guest.tree })
export const useGuestHighlights = () => useQuery({ queryKey: ['guest', 'highlights'], queryFn: guest.highlights })
export const useGuestCollections = () => useQuery({ queryKey: ['guest', 'collections'], queryFn: guest.collections })
export const useGuestFavorites = () => useQuery({ queryKey: ['guest', 'favorites'], queryFn: guest.favorites })
export const useGuestMatches = () => useQuery({ queryKey: ['guest', 'matches'], queryFn: guest.matches })

export function useGuestAssets(albumId?: string, folderId?: string, enabled = true, collectionId?: string) {
  return useInfiniteQuery({
    queryKey: ['guest', 'assets', albumId ?? 'all', folderId ?? 'any', collectionId ?? 'none'],
    enabled,
    initialPageParam: 0,
    queryFn: ({ pageParam }) => guest.assets(pageParam, albumId, 60, folderId, collectionId),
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
  qc.setQueryData<{ items: GuestAsset[] } | undefined>(['guest', 'highlights'], (d) => d && { ...d, items: withFlag(d.items, id, on) })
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

/** Phase 18: the sponsors to thank and the host's consent card (both optional; an empty answer means show nothing). */
export const useGuestCorporate = () => useQuery({ queryKey: ['guest', 'corporate'], queryFn: guestCorporate.get, staleTime: 60_000 })
