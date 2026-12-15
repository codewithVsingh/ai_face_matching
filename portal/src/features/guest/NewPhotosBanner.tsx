import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { guestExtras } from '../../api/guest'
import { Button } from '../../components/ui'
import { useGuestSession } from '../../lib/session'

/**
 * "N new photos - show them". Asks the server once a minute (only while this tab is visible) how many
 * photos this link shows and compares it with what was there when the page was opened (or last
 * refreshed). No push, no websocket: a quiet nudge, never an automatic reload while someone is
 * looking at a photo.
 */
export function NewPhotosBanner() {
  const s = useGuestSession().data
  const qc = useQueryClient()
  const [later, setLater] = useState(0)
  const enabled = !!s && !s.access.preview
  // the count when the gallery was opened; it is fetched again only when the guest taps "Show them"
  const baseline = useQuery({
    queryKey: ['guest', 'pulse-baseline'],
    queryFn: async () => (await guestExtras.pulse()).photos,
    enabled,
    staleTime: Infinity,
  })
  const pulse = useQuery({
    queryKey: ['guest', 'pulse'],
    queryFn: guestExtras.pulse,
    enabled,
    refetchInterval: 60_000,
    refetchIntervalInBackground: false,
    refetchOnWindowFocus: true,
    staleTime: 20_000,
  })
  if (baseline.data === undefined || pulse.data === undefined) return null
  const added = pulse.data.photos - baseline.data
  if (added <= 0 || added <= later) return null
  return (
    <div role="status" className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-line bg-surface px-4 py-3 text-sm">
      <span>
        <strong>{added === 1 ? '1 new photo' : `${added} new photos`}</strong> {added === 1 ? 'was' : 'were'} added to this gallery.
      </span>
      <span className="flex gap-2">
        <Button
          size="sm"
          onClick={() => {
            setLater(0)
            void qc.invalidateQueries({ queryKey: ['guest'] })
          }}
        >
          Show them
        </Button>
        <Button size="sm" variant="ghost" onClick={() => setLater(added)}>
          Later
        </Button>
      </span>
    </div>
  )
}
