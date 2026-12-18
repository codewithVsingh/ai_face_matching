import { useEffect, useState } from 'react'
import type { ReactNode } from 'react'
import { useLocation, useNavigate } from 'react-router'
import { Button, Dialog } from '../components/ui'

/**
 * Stops a click on a link inside the portal from throwing away unsaved work, and asks first (P15-3).
 * Closing or reloading the tab is still the browser's own warning (the caller adds `beforeunload`).
 * The browser's back button is not caught: that needs a data router, which the portal does not use.
 * Render the returned element anywhere in the page.
 */
export function useUnsavedGuard(dirty: boolean): ReactNode {
  const navigate = useNavigate()
  const here = useLocation()
  const [pending, setPending] = useState<string | null>(null)

  useEffect(() => {
    if (!dirty) return
    const onClick = (e: MouseEvent) => {
      if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return
      const a = (e.target as Element | null)?.closest?.('a[href]') as HTMLAnchorElement | null
      if (!a || a.target === '_blank' || a.hasAttribute('download')) return
      const url = new URL(a.href, window.location.href)
      if (url.origin !== window.location.origin) return
      if (url.pathname === here.pathname && url.search === here.search) return
      e.preventDefault()
      e.stopPropagation()
      setPending(url.pathname + url.search + url.hash)
    }
    document.addEventListener('click', onClick, true)
    return () => document.removeEventListener('click', onClick, true)
  }, [dirty, here.pathname, here.search])

  return (
    <Dialog
      open={pending !== null}
      onClose={() => setPending(null)}
      title="Leave without saving?"
      size="sm"
      footer={
        <>
          <Button variant="secondary" onClick={() => setPending(null)}>
            Stay here
          </Button>
          <Button
            variant="danger"
            onClick={() => {
              const to = pending
              setPending(null)
              if (to) navigate(to)
            }}
          >
            Leave and lose changes
          </Button>
        </>
      }
    >
      <p className="text-sm">You changed something that is not saved yet. If you leave this page now, those changes are lost.</p>
    </Dialog>
  )
}
