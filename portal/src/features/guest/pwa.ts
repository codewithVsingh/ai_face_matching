import { useEffect, useState } from 'react'

/**
 * Optional installable guest app. Browsing never depends on it: if the browser has no service
 * worker or install support nothing here does anything. The worker caches only static application
 * files (never /api, never a photo), so logging out, expiry and revoked access cannot be defeated by it.
 */
type InstallEvent = Event & { prompt: () => Promise<void>; userChoice: Promise<{ outcome: 'accepted' | 'dismissed' }> }

export function registerGuestShell() {
  if (typeof navigator === 'undefined' || !('serviceWorker' in navigator)) return
  if (import.meta.env.MODE === 'test') return
  // wait until the page is idle so the first paint is never delayed
  const go = () => void navigator.serviceWorker.register('/sw.js', { scope: '/' }).catch(() => undefined)
  if (document.readyState === 'complete') go()
  else window.addEventListener('load', go, { once: true })
}

/** Adds the web-app manifest only while guest pages are open (the photographer portal has none). */
export function useGuestManifest() {
  useEffect(() => {
    const link = document.createElement('link')
    link.rel = 'manifest'
    link.href = '/manifest.webmanifest'
    link.dataset.guest = '1'
    document.head.appendChild(link)
    const theme = document.querySelector('meta[name="theme-color"]')
    const before = theme?.getAttribute('content')
    theme?.setAttribute('content', '#faf7f2')
    return () => {
      link.remove()
      if (before) theme?.setAttribute('content', before)
    }
  }, [])
}

/** `canInstall` becomes true only when the browser offers installation; nothing is ever shown unasked. */
export function useInstallPrompt() {
  const [event, setEvent] = useState<InstallEvent | null>(null)
  const [installed, setInstalled] = useState(false)
  useEffect(() => {
    const onPrompt = (e: Event) => {
      e.preventDefault()
      setEvent(e as InstallEvent)
    }
    const onInstalled = () => {
      setInstalled(true)
      setEvent(null)
    }
    window.addEventListener('beforeinstallprompt', onPrompt)
    window.addEventListener('appinstalled', onInstalled)
    return () => {
      window.removeEventListener('beforeinstallprompt', onPrompt)
      window.removeEventListener('appinstalled', onInstalled)
    }
  }, [])
  return {
    canInstall: !!event && !installed,
    install: async () => {
      if (!event) return
      await event.prompt()
      setEvent(null)
    },
  }
}
