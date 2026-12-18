import { useWindowVirtualizer } from '@tanstack/react-virtual'
import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import type { Asset } from '../../api/types'
import { PhotoGrid } from '../../components/PhotoGrid'
import type { Layout } from './driveModel'

type Props = {
  layout: Layout
  items: Asset[]
  minTile: number
  onNearEnd: () => void
  renderTile: (a: Asset, i: number, aspect?: number) => ReactNode
  renderRow: (a: Asset, i: number) => ReactNode
}

/** The three layouts. Grid and list are virtualised (only rows near the screen exist); masonry lays out what is loaded. */
export function DriveGrid({ layout, items, minTile, onNearEnd, renderTile, renderRow }: Props) {
  if (layout === 'grid')
    return <PhotoGrid<Asset> label="Event photos" items={items} getKey={(a) => a.id} onNearEnd={onNearEnd} minTile={minTile} renderTile={(a, i) => renderTile(a, i)} />
  if (layout === 'list') return <PhotoRows items={items} onNearEnd={onNearEnd} renderRow={renderRow} />
  return <Masonry items={items} minTile={minTile} onNearEnd={onNearEnd} renderTile={renderTile} />
}

const ROW = 56
function PhotoRows({ items, onNearEnd, renderRow }: Pick<Props, 'items' | 'onNearEnd' | 'renderRow'>) {
  const ref = useRef<HTMLDivElement>(null)
  const [margin, setMargin] = useState(0)
  useLayoutEffect(() => {
    if (ref.current) setMargin(ref.current.getBoundingClientRect().top + window.scrollY)
  }, [])
  const v = useWindowVirtualizer({ count: items.length, estimateSize: () => ROW, overscan: 8, scrollMargin: margin })
  const rows = v.getVirtualItems()
  const last = rows.at(-1)?.index ?? 0
  useEffect(() => {
    if (items.length > 0 && last >= items.length - 10) onNearEnd()
  }, [last, items.length, onNearEnd])
  return (
    <div ref={ref} role="list" aria-label="Event photos" style={{ height: v.getTotalSize(), position: 'relative' }}>
      {rows.map((r) => (
        <div key={r.key} role="listitem" style={{ position: 'absolute', top: 0, left: 0, width: '100%', height: ROW, transform: `translateY(${r.start - v.options.scrollMargin}px)` }}>
          {renderRow(items[r.index], r.index)}
        </div>
      ))}
    </div>
  )
}

function Masonry({ items, minTile, onNearEnd, renderTile }: Pick<Props, 'items' | 'minTile' | 'onNearEnd' | 'renderTile'>) {
  const end = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const el = end.current
    if (!el || typeof IntersectionObserver === 'undefined') return
    const io = new IntersectionObserver((e) => e[0]?.isIntersecting && onNearEnd(), { rootMargin: '600px' })
    io.observe(el)
    return () => io.disconnect()
  }, [onNearEnd, items.length])
  return (
    <div>
      <div role="list" aria-label="Event photos" style={{ columnWidth: minTile, columnGap: 8 }}>
        {items.map((a, i) => (
          <div
            key={a.id}
            role="listitem"
            className="mb-2 break-inside-avoid"
            // Phase 23 (P10-2): the browser skips painting and layout for tiles far from the screen, which
            // keeps scrolling smooth with thousands of photos loaded. The size hint is the tile's own shape.
            style={{ contentVisibility: 'auto', containIntrinsicSize: `auto ${Math.round(minTile / (a.width && a.height ? a.width / a.height : 1))}px` }}
          >
            {renderTile(a, i, a.width && a.height ? a.width / a.height : 1)}
          </div>
        ))}
      </div>
      <div ref={end} aria-hidden="true" className="h-px" />
    </div>
  )
}
