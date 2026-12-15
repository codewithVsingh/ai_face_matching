import { useEffect, useRef, useState } from 'react'
import { Alert, Button, Spinner } from '../../components/ui'

type Props = { onCapture: (blob: Blob) => void; onCancel: () => void }

function explain(e: unknown): string {
  const name = e instanceof DOMException ? e.name : ''
  if (name === 'NotAllowedError' || name === 'SecurityError')
    return 'Camera access was blocked. Allow the camera for this site in your browser, or upload a photo instead.'
  if (name === 'NotFoundError' || name === 'OverconstrainedError') return 'No camera was found on this device. You can upload a photo instead.'
  if (name === 'NotReadableError') return 'The camera is being used by another app. Close it and try again, or upload a photo.'
  return 'The camera could not be started. You can upload a photo instead.'
}

/** Live front-camera preview with a capture button. The stream is always stopped on exit. */
export function SelfieCamera({ onCapture, onCancel }: Props) {
  const video = useRef<HTMLVideoElement>(null)
  const stream = useRef<MediaStream | null>(null)
  const [state, setState] = useState<'starting' | 'live' | 'error'>('starting')
  const [error, setError] = useState('')

  useEffect(() => {
    let cancelled = false
    const stop = () => {
      stream.current?.getTracks().forEach((t) => t.stop())
      stream.current = null
    }
    ;(async () => {
      if (!navigator.mediaDevices?.getUserMedia) {
        setError('This browser can’t use the camera here (it needs a secure https:// page). You can upload a photo instead.')
        setState('error')
        return
      }
      try {
        const s = await navigator.mediaDevices.getUserMedia({ audio: false, video: { facingMode: 'user', width: { ideal: 1280 }, height: { ideal: 1280 } } })
        if (cancelled) {
          s.getTracks().forEach((t) => t.stop())
          return
        }
        stream.current = s
        if (video.current) {
          video.current.srcObject = s
          await video.current.play().catch(() => undefined)
        }
        setState('live')
      } catch (e) {
        if (!cancelled) {
          setError(explain(e))
          setState('error')
        }
      }
    })()
    return () => {
      cancelled = true
      stop()
    }
  }, [])

  const snap = () => {
    const v = video.current
    if (!v || !v.videoWidth) return
    const c = document.createElement('canvas')
    c.width = v.videoWidth
    c.height = v.videoHeight
    c.getContext('2d')?.drawImage(v, 0, 0)
    c.toBlob((b) => b && onCapture(b), 'image/jpeg', 0.92)
  }

  if (state === 'error')
    return (
      <div className="space-y-3">
        <Alert>{error}</Alert>
        <Button variant="secondary" onClick={onCancel}>
          Back
        </Button>
      </div>
    )
  return (
    <div className="space-y-3">
      <div className="relative mx-auto aspect-square w-full max-w-sm overflow-hidden rounded-2xl bg-[#1f1b16]">
        {/* mirrored like a mirror, so it feels natural; the captured photo is not mirrored */}
        <video ref={video} playsInline muted autoPlay aria-label="Camera preview" className="size-full -scale-x-100 object-cover" />
        {state === 'starting' && (
          <div className="absolute inset-0 grid place-items-center text-white">
            <Spinner className="size-8" label="Starting camera" />
          </div>
        )}
        <div className="pointer-events-none absolute inset-6 rounded-full border-2 border-dashed border-white/70" aria-hidden="true" />
      </div>
      <p className="text-center text-sm text-muted">Center your face in the circle, in good light.</p>
      <div className="flex justify-center gap-2">
        <Button variant="secondary" onClick={onCancel}>
          Cancel
        </Button>
        <Button onClick={snap} disabled={state !== 'live'}>
          Take photo
        </Button>
      </div>
    </div>
  )
}
