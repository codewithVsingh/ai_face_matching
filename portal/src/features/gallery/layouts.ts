import { useCallback, useState } from 'react'
import type { GalleryLook, PhotoLayoutId } from '../../api/types'
import { useGuestSession } from '../../lib/session'
import { DEFAULT_LOOK } from './themes'

/** The stylesheet class of each photo layout. */
export const LAYOUT_CLASS: Record<PhotoLayoutId, string> = {
  grid: 'guest-grid',
  masonry: 'guest-masonry',
  editorial: 'guest-editorial',
  sessions: 'guest-grid', // sessions are grids under one heading per album
}

const isLayout = (v: unknown): v is PhotoLayoutId => v === 'grid' || v === 'masonry' || v === 'editorial' || v === 'sessions'

/** The look of the gallery this guest is in (the classic look when the server sent none). */
export function useGalleryLook(): GalleryLook {
  return useGuestSession().data?.design ?? DEFAULT_LOOK
}

/**
 * The photo layout to show: the guest's own choice (remembered per gallery) when the photographer
 * allows switching, else the design's. Before designs existed the choice was one global setting; it
 * is still honoured while the design asks for the default grid.
 */
export function useLayoutChoice(): { layout: PhotoLayoutId; setLayout: (l: PhotoLayoutId) => void; canSwitch: boolean } {
  const session = useGuestSession().data
  const look = session?.design ?? DEFAULT_LOOK
  const key = `guest-layout:${session?.event.id ?? ''}`
  const [stored, setStored] = useState<string | null>(() => {
    try {
      return localStorage.getItem(key) ?? (look.photo_layout === 'grid' ? localStorage.getItem('guest-layout') : null)
    } catch {
      return null
    }
  })
  const setLayout = useCallback(
    (l: PhotoLayoutId) => {
      setStored(l)
      try {
        localStorage.setItem(key, l)
      } catch {
        /* a private window may refuse storage: the choice just is not remembered */
      }
    },
    [key],
  )
  const layout = look.allow_layout_switch && isLayout(stored) ? stored : look.photo_layout
  return { layout, setLayout, canSwitch: look.allow_layout_switch }
}
