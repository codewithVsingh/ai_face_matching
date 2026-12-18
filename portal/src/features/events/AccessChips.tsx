import { Badge, useToast } from '../../components/ui'
import { formatDate } from '../../lib/format'
import type { EventItem } from '../../api/types'

/**
 * Phase 25: the gallery's access settings at a glance under its card: closing date, view only, and the
 * PINs (shown, with a copy button, only to members who may switch downloads: the server leaves them out
 * for everybody else). Lives outside the card's link so the copy buttons are real buttons.
 */
export function AccessChips({ ev }: { ev: EventItem }) {
  const toast = useToast()
  const closed = ev.gallery_expires_at && new Date(ev.gallery_expires_at).getTime() <= Date.now()
  const nothing = !ev.gallery_expires_at && !ev.view_only && !ev.has_view_pin && !ev.has_download_pin
  if (nothing) return null
  const pin = (label: string, value: string | null | undefined) =>
    value ? (
      <button
        type="button"
        className="inline-flex items-center gap-1 rounded-full border border-line px-2.5 py-0.5 text-xs font-medium hover:bg-paper"
        aria-label={`Copy ${label} PIN ${value}`}
        onClick={() => {
          void navigator.clipboard?.writeText(value)
          toast.show('PIN copied.', 'success')
        }}
      >
        {label} PIN <span className="font-mono tabular-nums">{value}</span>
      </button>
    ) : null
  return (
    <div className="mt-2 flex flex-wrap items-center gap-1.5 px-1" aria-label="Access settings">
      {ev.gallery_expires_at && (
        <Badge>{closed ? 'Expired' : 'Closes'} {formatDate(ev.gallery_expires_at)}</Badge>
      )}
      {ev.view_only && <Badge>View only</Badge>}
      {ev.has_view_pin && (pin('Open', ev.view_pin) ?? <Badge>Open PIN set</Badge>)}
      {ev.has_download_pin && (pin('Download', ev.download_pin) ?? <Badge>Download PIN set</Badge>)}
    </div>
  )
}
