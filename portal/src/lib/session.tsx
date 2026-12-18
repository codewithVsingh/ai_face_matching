import { QueryClient, useQuery } from '@tanstack/react-query'
import { Navigate, useLocation } from 'react-router'
import type { ReactNode } from 'react'
import { auth } from '../api/photographer'
import { guest } from '../api/guest'
import { ApiError, isPaused, isUnauthorized } from '../api/http'
import { PageSpinner } from '../components/ui'
import { PausedNotice } from '../pages/guest/PausedNotice'

export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      refetchOnWindowFocus: false,
      staleTime: 15_000,
      // 4xx answers are decisions, not glitches: do not retry them
      retry: (count, err) => !(err instanceof ApiError && err.status < 500 && err.status !== 0) && !isPaused(err) && count < 2,
    },
  },
})

/** The signed-in photographer, `null` when signed out. */
export function useMe() {
  return useQuery({
    queryKey: ['me'],
    queryFn: async () => {
      try {
        return await auth.me()
      } catch (e) {
        if (isUnauthorized(e)) return null
        throw e
      }
    },
    staleTime: 60_000,
  })
}

/** The current guest session, `null` when there is none (or it ended). */
export function useGuestSession() {
  return useQuery({
    queryKey: ['guest', 'session'],
    queryFn: async () => {
      try {
        return await guest.session()
      } catch (e) {
        if (isUnauthorized(e)) return null
        throw e
      }
    },
    staleTime: 30_000,
    // while photos are still being added/scanned, keep the "still being prepared" count fresh
    refetchInterval: (q) => ((q.state.data?.face_search.photos_pending ?? 0) > 0 ? 15_000 : false),
  })
}

export function RequireAuth({ children }: { children: ReactNode }) {
  const me = useMe()
  const location = useLocation()
  if (me.isPending) return <PageSpinner label="Checking your session" />
  if (!me.data) return <Navigate to="/login" replace state={{ from: location.pathname }} />
  return children
}

export function RequireGuest({ children }: { children: ReactNode }) {
  const s = useGuestSession()
  if (s.isPending) return <PageSpinner label="Opening the gallery" />
  if (isPaused(s.error)) return <PausedNotice note={(s.error as ApiError).message} onRetry={() => void s.refetch()} />
  if (s.error instanceof ApiError && s.error.status === 410) return <GalleryClosedNotice />
  if (!s.data) return <Navigate to="/guest/ended" replace />
  return children
}

/** Phase 25: the studio's closing date has passed (or the keepsake window ended). The studio keeps every photo. */
function GalleryClosedNotice() {
  return (
    <div className="mx-auto max-w-md px-4 py-20 text-center">
      <h1 className="font-display text-3xl font-semibold">This gallery has closed</h1>
      <p className="mt-3 text-muted">The photographer set a closing date and it has passed. Ask them to open it again.</p>
    </div>
  )
}
