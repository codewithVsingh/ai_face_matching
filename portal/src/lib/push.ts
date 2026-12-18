/** Asking this browser for notifications (web push). The worker that shows them is public/sw.js. */
import type { BrowserKeys } from '../api/messaging'

export const pushSupported = () =>
  typeof window !== 'undefined' && 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window

const toBytes = (base64url: string) => {
  const text = atob(base64url.replace(/-/g, '+').replace(/_/g, '/').padEnd(Math.ceil(base64url.length / 4) * 4, '='))
  return Uint8Array.from(text, (c) => c.charCodeAt(0))
}
const toText = (buffer: ArrayBuffer | null) =>
  btoa(String.fromCharCode(...new Uint8Array(buffer ?? new ArrayBuffer(0)))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '')

async function registration() {
  await navigator.serviceWorker.register('/sw.js', { scope: '/' })
  return navigator.serviceWorker.ready
}

/** Some browsers never answer when their push service cannot be reached; say so instead of spinning. */
function within<T>(promise: Promise<T>, ms = 20000): Promise<T> {
  return new Promise((resolve, reject) => {
    const timer = window.setTimeout(() => reject(new Error('This browser’s notification service did not answer. Try again, or use another browser.')), ms)
    promise.then(resolve, reject).finally(() => window.clearTimeout(timer))
  })
}

/** This browser's current subscription, if it has one. */
export async function currentEndpoint(): Promise<string | null> {
  if (!pushSupported()) return null
  const reg = await navigator.serviceWorker.getRegistration('/')
  return (await reg?.pushManager.getSubscription())?.endpoint ?? null
}

export async function subscribeBrowser(serverKey: string): Promise<BrowserKeys> {
  if (!pushSupported()) throw new Error('This browser cannot show notifications.')
  if ((await Notification.requestPermission()) !== 'granted') {
    throw new Error('Notifications are blocked for this site. Allow them in your browser settings and try again.')
  }
  const reg = await within(registration())
  const sub =
    (await reg.pushManager.getSubscription()) ??
    (await within(reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: toBytes(serverKey) })))
  return { endpoint: sub.endpoint, p256dh: toText(sub.getKey('p256dh')), auth: toText(sub.getKey('auth')) }
}

export async function unsubscribeBrowser(): Promise<string | null> {
  if (!pushSupported()) return null
  const sub = await (await navigator.serviceWorker.getRegistration('/'))?.pushManager.getSubscription()
  if (!sub) return null
  await sub.unsubscribe()
  return sub.endpoint
}
