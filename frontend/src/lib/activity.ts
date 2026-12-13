import type { ActivityItem } from '../api/types'

const plural = (n: unknown, word: string) => {
  const count = Number(n)
  if (count === 1) return `${count} ${word}`
  return `${count} ${/(s|x|ch|sh)$/.test(word) ? `${word}es` : `${word}s`}`
}

const labels: Record<string, string | ((d: ActivityItem['details']) => string)> = {
  'user.register': 'Created the account',
  'user.login': 'Signed in',
  'event.create': 'Created the event',
  'event.archive': 'Archived the event (face data and downloads deleted)',
  'event.unarchive': 'Restored the event',
  'event.delete': (d) => `Deleted the event for good${d.assets !== undefined ? ` (${plural(d.assets, 'photo')})` : ''}`,
  'event.face_search_enabled': 'Turned face matching on',
  'event.face_search_disabled': 'Turned face matching off (face data deleted)',
  'event.watermark_set': 'Set the watermark',
  'event.watermark_cleared': 'Removed the watermark',
  'album.create': 'Created an album',
  'album.delete': 'Deleted an album',
  'folder.create': 'Created a folder',
  'folder.delete': 'Deleted a folder',
  'asset.upload': 'Uploaded a photo',
  'asset.delete': 'Deleted a photo',
  'asset.hide': 'Hid a photo from guests',
  'asset.unhide': 'Showed a photo to guests again',
  'asset.move': 'Moved a photo',
  'asset.faces_excluded': 'Stopped face matching for a photo',
  'asset.faces_included': 'Allowed face matching for a photo again',
  'grant.create': 'Created a share link',
  'grant.revoke': 'Revoked a share link',
  'guest.enter': 'A guest opened a link',
  'guest.exit': 'A guest left',
  'guest.search': (d) => `A guest searched for their photos${d.result_count !== undefined ? ` (${plural(d.result_count, 'match')})` : ''}`,
  'guest.consent_granted': 'A guest agreed to face matching',
  'guest.consent_withdrawn': 'A guest withdrew their face-matching consent',
  'guest.export.request': (d) => `A guest asked for a ZIP${d.photos !== undefined ? ` of ${plural(d.photos, 'photo')}` : ''}`,
  'guest.export.download': 'A guest downloaded a ZIP',
  'export.request': (d) => `Asked for a ZIP of the event${d.photos !== undefined ? ` (${plural(d.photos, 'photo')})` : ''}`,
  'export.download': 'Downloaded a ZIP',
  'people.remove': (d) => `Deleted the face data of ${plural(d.faces ?? 0, 'face')} (${plural(d.photos ?? 0, 'photo')})`,
  'people.hide': (d) => `Hid ${plural(d.photos ?? 0, 'photo')} of one person from guests`,
}

/** A plain-English line for an audit record; unknown actions fall back to their raw name. */
export function describeActivity(a: Pick<ActivityItem, 'action' | 'decision' | 'details'>): string {
  const l = labels[a.action]
  const base = typeof l === 'function' ? l(a.details) : (l ?? a.action)
  return a.decision === 'deny' ? `Refused: ${base.charAt(0).toLowerCase()}${base.slice(1)}` : base
}
