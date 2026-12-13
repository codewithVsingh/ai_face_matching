import { useWindowVirtualizer } from '@tanstack/react-virtual'
import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import type { ReactNode } from 'react'

/** Columns and square-tile size for a container width. Pure so it can be unit-tested. */
export function gridLayout(width: number, minTile: number, gap: number) {
  const cols = Math.max(2, Math.floor((width + gap) / (minTile + gap)))
  const tile = Math.max(0, (width - gap * (cols - 1)) / cols)
  return { cols, tile }
}

type Props<T> = {
  items: T[]
  getKey: (item: T) => string
  renderTile: (item: T, index: number, tileSize: number) => ReactNode
  /** called when the user scrolls near the end of the loaded items (load the next page) */
  onNearEnd?: () => void
  minTile?: number
  gap?: number
  label: string
}

/**
 * Window-scrolled, row-virtualised grid: only the rows near the viewport are in the DOM, so an
 * event with thousands of photos stays fast. Tiles are square; the image inside covers the tile.
 */
export function PhotoGrid<T>({ items, getKey, renderTile, onNearEnd, minTile = 168, gap = 8, label }: Props<T>) {
  const ref = useRef<HTMLDivElement>(null)
  const [layout, setLayout] = useState({ cols: 3, tile: 120 })
  const [margin, setMargin] = useState(0)

  useLayoutEffect(() => {
    const el = ref.current
    if (!el) return
    const measure = () => {
      setLayout(gridLayout(el.clientWidth, minTile, gap))
      setMargin(el.getBoundingClientRect().top + window.scrollY)
    }
    measure()
    const ro = new ResizeObserver(measure)
    ro.observe(el)
    return () => ro.disconnect()
  }, [minTile, gap])

  const rows = Math.ceil(items.length / layout.cols)
  const virtualizer = useWindowVirtualizer({
    count: rows,
    estimateSize: () => layout.tile + gap,
    overscan: 4,
    scrollMargin: margin,
  })
  const virtualRows = virtualizer.getVirtualItems()
  const lastVisible = virtualRows.at(-1)?.index ?? 0

  useEffect(() => {
    if (onNearEnd && rows > 0 && lastVisible >= rows - 3) onNearEnd()
  }, [lastVisible, rows, onNearEnd])

  return (
    <div ref={ref} role="list" aria-label={label} style={{ height: virtualizer.getTotalSize(), position: 'relative' }}>
      {virtualRows.map((row) => (
        <div
          key={row.key}
          role="presentation"
          style={{
            position: 'absolute',
            top: 0,
            left: 0,
            width: '100%',
            height: layout.tile,
            transform: `translateY(${row.start - virtualizer.options.scrollMargin}px)`,
            display: 'grid',
            gridTemplateColumns: `repeat(${layout.cols}, 1fr)`,
            gap,
          }}
        >
          {items.slice(row.index * layout.cols, (row.index + 1) * layout.cols).map((item, i) => (
            <div key={getKey(item)} role="listitem" className="min-w-0">
              {renderTile(item, row.index * layout.cols + i, layout.tile)}
            </div>
          ))}
        </div>
      ))}
    </div>
  )
}
