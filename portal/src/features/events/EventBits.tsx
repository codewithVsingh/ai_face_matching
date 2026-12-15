import { useState } from 'react'
import type { EventItem } from '../../api/types'
import { Badge, Icon } from '../../components/ui'
import { eventStatus, STATUS_HELP, STATUS_LABEL } from '../../lib/events'

export function StatusBadge({ ev }: { ev: EventItem }) {
  const st = eventStatus(ev)
  return (
    <Badge tone={st === 'archived' ? 'warn' : st === 'published' ? 'good' : 'neutral'} className="whitespace-nowrap">
      <span title={STATUS_HELP[st]}>{STATUS_LABEL[st]}</span>
    </Badge>
  )
}

export function EventCover({ ev, className }: { ev: EventItem; className?: string }) {
  const [broken, setBroken] = useState(false)
  if (ev.cover_url && !broken)
    return <img className={className ?? 'event-cover'} src={ev.cover_url} alt="" loading="lazy" onError={() => setBroken(true)} />
  return (
    <span className={className === 'event-row-cover' ? 'event-row-cover' : 'event-cover-empty'} aria-hidden="true">
      <Icon name="photo" />
    </span>
  )
}

