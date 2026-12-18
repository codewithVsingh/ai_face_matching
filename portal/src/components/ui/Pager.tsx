import { useEffect, useMemo, useState } from 'react'
import { cn } from '../../lib/format'
import { Button } from './Button'

export function Pager({
  offset,
  limit,
  total,
  onPage,
  pageSizeOptions,
  onLimitChange,
  className,
}: {
  offset: number
  limit: number
  total: number
  onPage: (nextOffset: number) => void
  pageSizeOptions?: number[]
  onLimitChange?: (nextLimit: number) => void
  className?: string
}) {
  if (total <= limit && offset === 0 && !onLimitChange) return null
  if (total === 0 && offset === 0) return null
  const from = total === 0 ? 0 : offset + 1
  const to = Math.min(offset + limit, total)
  const pageCount = Math.max(1, Math.ceil(total / limit))
  const currentPage = Math.min(pageCount, Math.floor(offset / limit) + 1)

  if (total <= limit && offset === 0 && (!pageSizeOptions || total <= Math.min(...pageSizeOptions))) {
    return null
  }

  return (
    <nav aria-label="Pagination" className={cn('admin-table-footer flex flex-wrap items-center justify-between gap-3 text-sm text-muted', className)}>
      <div className="flex flex-wrap items-center gap-3">
        <span>
          Showing <strong className="text-ink">{from.toLocaleString('en-IN')}–{to.toLocaleString('en-IN')}</strong> of{' '}
          <strong className="text-ink">{total.toLocaleString('en-IN')}</strong>
        </span>
        <span className="text-xs text-muted">
          Page {currentPage} of {pageCount}
        </span>
        {pageSizeOptions && onLimitChange && (
          <label className="inline-flex items-center gap-1.5 text-xs text-muted">
            <span>Rows</span>
            <select
              aria-label="Rows per page"
              className="rounded-md border border-line bg-surface px-2 py-1 text-xs text-ink"
              value={limit}
              onChange={(e) => {
                onLimitChange(Number(e.target.value))
                onPage(0)
              }}
            >
              {pageSizeOptions.map((n) => (
                <option key={n} value={n}>
                  {n}
                </option>
              ))}
            </select>
          </label>
        )}
      </div>
      <div className="flex gap-2">
        <Button size="sm" variant="secondary" disabled={offset === 0} onClick={() => onPage(Math.max(0, offset - limit))}>
          Previous
        </Button>
        <Button size="sm" variant="secondary" disabled={offset + limit >= total} onClick={() => onPage(offset + limit)}>
          Next
        </Button>
      </div>
    </nav>
  )
}

export function useClientPagination<T>(items: readonly T[], initialLimit = 25) {
  const [offset, setOffset] = useState(0)
  const [limit, setLimit] = useState(initialLimit)

  useEffect(() => {
    if (offset > 0 && offset >= items.length) {
      setOffset(Math.max(0, Math.floor(Math.max(0, items.length - 1) / limit) * limit))
    }
  }, [items.length, limit, offset])

  const pageItems = useMemo(() => items.slice(offset, offset + limit), [items, offset, limit])

  return {
    items: pageItems,
    offset,
    limit,
    total: items.length,
    setOffset,
    setLimit,
    reset: () => setOffset(0),
  }
}
