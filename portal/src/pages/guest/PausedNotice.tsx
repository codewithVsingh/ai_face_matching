import { useEffect } from 'react'
import { Button, Card } from '../../components/ui'
import { APP_NAME } from '../../lib/brand'

/**
 * Shown to a guest while the host has paused the gallery (a busy moment, or something to fix). It is
 * not an error and nothing is lost: the page asks again on its own and says what the host wrote.
 */
export function PausedNotice({ note, onRetry }: { note?: string | null; onRetry: () => void }) {
  useEffect(() => {
    const id = window.setInterval(onRetry, 30_000)
    return () => window.clearInterval(id)
  }, [onRetry])
  return (
    <div className="mx-auto max-w-md px-4 py-16" role="status">
      <p className="text-center font-display text-lg font-semibold">{APP_NAME}</p>
      <Card className="mt-6">
        <h1 className="font-display text-2xl font-semibold">The gallery is paused for a moment</h1>
        <p className="mt-2 text-[15px] text-muted">The hosts have paused access for now. Your photos are safe, and nothing has been lost.</p>
        {note && <p className="mt-3 rounded-lg bg-brand-50 px-3 py-2 text-[15px]">{note}</p>}
        <p className="mt-3 text-sm text-muted">This page checks again by itself every half minute.</p>
        <Button className="mt-4" variant="secondary" onClick={onRetry}>
          Check now
        </Button>
      </Card>
    </div>
  )
}
