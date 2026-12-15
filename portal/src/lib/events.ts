import type { EventItem } from '../api/types'

/** Preset event types. Any other text a photographer types is kept as a custom type. */
export const EVENT_TYPES: { value: string; label: string }[] = [
  { value: 'wedding', label: 'Wedding' },
  { value: 'engagement', label: 'Engagement' },
  { value: 'birthday', label: 'Birthday' },
  { value: 'corporate', label: 'Corporate event' },
  { value: 'conference', label: 'Conference' },
  { value: 'sports', label: 'Sports' },
  { value: 'exhibition', label: 'Exhibition' },
  { value: 'graduation', label: 'Graduation' },
]
export const CUSTOM_TYPE = '__custom'

export function eventTypeLabel(t: string | null | undefined): string | null {
  if (!t) return null
  return EVENT_TYPES.find((e) => e.value === t)?.label ?? t
}

/** archived, published (a live guest link exists) or unpublished (active, no live link: private). */
export type EventStatus = 'archived' | 'published' | 'unpublished'
export function eventStatus(ev: Pick<EventItem, 'state' | 'published'>): EventStatus {
  if (ev.state === 'archived') return 'archived'
  return ev.published ? 'published' : 'unpublished'
}
export const STATUS_LABEL: Record<EventStatus, string> = {
  archived: 'Archived',
  published: 'Published',
  unpublished: 'Not published',
}
export const STATUS_HELP: Record<EventStatus, string> = {
  archived: 'Closed: guest links stopped working and uploads are off.',
  published: 'Guests can open it through at least one live link.',
  unpublished: 'Private: no guest link is live yet.',
}

/** What the server says this person may do on the event. A response without the list (older server) is not hidden: the server still enforces every rule. */
export function can(ev: Pick<EventItem, 'access'>, capability: string): boolean {
  return ev.access ? ev.access.includes(capability) : true
}

/** "10 Feb 2027" or "10 – 12 Feb 2027" style range. */
export function dateRange(ev: Pick<EventItem, 'event_date' | 'end_date'>, fmt: (d: string) => string): string | null {
  if (!ev.event_date) return null
  return ev.end_date && ev.end_date !== ev.event_date ? `${fmt(ev.event_date)} – ${fmt(ev.end_date)}` : fmt(ev.event_date)
}

export type ChecklistItem = { key: string; label: string; done: boolean; hint: string; to: string }

/** Guidance only: nothing in the portal is blocked by an unfinished item. */
export function setupChecklist(ev: EventItem, teamAssigned: boolean): ChecklistItem[] {
  return [
    {
      key: 'info',
      label: 'Event information',
      done: !!(ev.event_type && ev.event_date && ev.location),
      hint: 'Type, date and place',
      to: 'settings',
    },
    { key: 'cover', label: 'Cover photograph', done: !!ev.cover_url, hint: 'Shown on cards and the dashboard', to: 'settings' },
    {
      key: 'folders',
      label: 'Photo folders',
      done: (ev.album_count ?? 0) > 0,
      hint: 'Albums to organise the photos',
      to: 'albums',
    },
    { key: 'photos', label: 'Photographs', done: ev.asset_count > 0, hint: 'Upload the first photos', to: 'photos' },
    { key: 'team', label: 'Team assignment', done: teamAssigned, hint: 'Choose who works on this event', to: 'team' },
    { key: 'sharing', label: 'Sharing configuration', done: !!ev.published, hint: 'A guest link, when you are ready', to: 'sharing' },
  ]
}
