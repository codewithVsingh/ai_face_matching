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
  'event.update': (d) => `Edited the event details${Array.isArray(d.fields) ? ` (${(d.fields as string[]).join(', ').replace(/_/g, ' ')})` : ''}`,
  'event.assign': 'Assigned a team member to the event',
  'event.unassign': 'Removed a team member from the event',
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
  'grant.create': (d) => `Created a share link${typeof d.label === 'string' ? ` (“${d.label}”)` : ''}`,
  'grant.reveal': (d) => `Viewed link & QR code${typeof d.label === 'string' ? ` (“${d.label}”)` : ''}`,
  'grant.update': (d) => `Updated share link settings${Array.isArray(d.fields) && d.fields.length ? ` (${(d.fields as string[]).join(', ').replace(/_/g, ' ')})` : ''}`,
  'grant.revoke': (d) => {
    const parts = [typeof d.label === 'string' ? `“${d.label}”` : '']
    if (typeof d.sessions_ended === 'number' && d.sessions_ended > 0) parts.push(plural(d.sessions_ended, 'active guest') + ' signed out')
    if (typeof d.reason === 'string' && d.reason) parts.push(`reason: ${d.reason}`)
    const extra = parts.filter(Boolean).join(' · ')
    return `Revoked a share link${extra ? ` (${extra})` : ''}`
  },
  'grant.replace': (d) => {
    const parts = [typeof d.label === 'string' ? `“${d.label}”` : '']
    if (typeof d.sessions_ended === 'number' && d.sessions_ended > 0) parts.push(plural(d.sessions_ended, 'active guest') + ' signed out')
    if (typeof d.reason === 'string' && d.reason) parts.push(`reason: ${d.reason}`)
    const extra = parts.filter(Boolean).join(' · ')
    return `Replaced a share link${extra ? ` (${extra})` : ''}`
  },
  'proofing.create': 'Created a proofing',
  'proofing.update': 'Changed a proofing’s settings',
  'proofing.delete': 'Deleted a proofing',
  'proofing.client_add': 'Invited a client to a proofing',
  'proofing.client_remove': 'Removed a client from a proofing',
  'proofing.submit': (d) => `A client submitted their selection${d.selected !== undefined ? ` (${plural(d.selected, 'photo')})` : ''}`,
  'proofing.approve': 'Approved a client’s selection',
  'proofing.reopen': 'Reopened a client’s selection',
  'proofing.export': 'Exported a client’s selection',
  'invitation.save': 'Saved the invitation draft',
  'invitation.publish': 'Published the invitation',
  'invitation.unpublish': 'Switched the invitation link off',
  'invitation.settings': (d) => `Changed the invitation’s reply rules${Array.isArray(d.changed) && d.changed.length ? ` (${(d.changed as string[]).join(', ').replace(/_/g, ' ')})` : ''}`,
  'invitation.replace_link': 'Replaced the invitation link',
  'invitation.reply': (d) => `A guest replied to the invitation${typeof d.answer === 'string' ? ` (${d.answer})` : ''}`,
  'invitation.reply_delete': (d) => (d.all ? `Deleted every reply to the invitation${d.replies !== undefined ? ` (${Number(d.replies)} ${Number(d.replies) === 1 ? 'reply' : 'replies'})` : ''}` : 'Deleted a reply to the invitation'),
  'invitation.export': (d) => `Exported the invitation replies${d.rows !== undefined ? ` (${plural(d.rows, 'row')})` : ''}`,
  'invitation.remind': (d) => `Sent an invitation reminder${d.recipients !== undefined ? ` to ${plural(d.recipients, 'guest')}` : ''}`,
  'guest.enter': 'A guest opened a link',
  'guest.download': 'A guest downloaded a photo',
  'guest.share': 'A guest shared a photo',
  'guest.lead': 'A guest left their details for the host (consent given)',
  'analytics.export': (d) => `Exported the analytics${d.rows !== undefined ? ` (${plural(d.rows, 'row')})` : ''}`,
  'event.guest_pause': 'Paused guest access',
  'event.guest_resume': 'Let guests back in',
  'report_link.enable': 'Turned on the read-only report link',
  'report_link.replace': 'Made a new report link (the old one stopped working)',
  'report_link.disable': 'Turned off the report link',
  'sponsor.add': 'Added a sponsor',
  'sponsor.edit': 'Changed a sponsor',
  'sponsor.delete': 'Removed a sponsor',
  'sponsor.logo_set': 'Set a sponsor logo',
  'sponsor.logo_removed': 'Removed a sponsor logo',
  'overlay.save': 'Changed the photo overlay',
  'leads.config': 'Changed the lead card',
  'leads.delete': 'Deleted a lead',
  'leads.export': (d) => `Exported the leads${d.rows !== undefined ? ` (${plural(d.rows, 'row')})` : ''}`,
  'guest.exit': 'A guest left',
  'guest.search': (d) => `A guest searched for their photos${d.result_count !== undefined ? ` (${plural(d.result_count, 'match')})` : ''}`,
  'guest.consent_granted': 'A guest agreed to face matching',
  'guest.consent_withdrawn': 'A guest withdrew their face-matching consent',
  'guest.export.request': (d) => `A guest asked for a ZIP${d.photos !== undefined ? ` of ${plural(d.photos, 'photo')}` : ''}`,
  'guest.export.download': 'A guest downloaded a ZIP',
  'export.request': (d) => `Asked for a ZIP of the event${d.photos !== undefined ? ` (${plural(d.photos, 'photo')})` : ''}`,
  'export.download': 'Downloaded a ZIP',
  'people.remove': (d) => `Deleted the face data of ${plural(d.faces ?? 0, 'face')} (${plural(d.photos ?? 0, 'photo')})`,
  'team.invite': 'Invited someone to the team',
  'team.invite_revoked': 'Cancelled a team invitation',
  'team.joined': 'Joined the team',
  'team.left': 'Left the team',
  'team.removed': 'Removed a team member',
  'team.role_changed': 'Changed a team member’s role',
  'workspace.create': 'Created the workspace',
  'workspace.onboarding_completed': 'Finished the studio set-up',
  'workspace.onboarding_skipped': 'Skipped the studio set-up',
  'user.password_changed': 'Changed the password',
  'user.profile_updated': 'Updated the profile',
  'workspace.update': 'Updated the studio profile',
  'workspace.logo_set': 'Changed the studio logo',
  'workspace.logo_removed': 'Removed the studio logo',
  'user.session_revoked': 'Signed out a browser session',
  'people.hide': (d) => `Hid ${plural(d.photos ?? 0, 'photo')} of one person from guests`,
}

/** A plain-English line for an audit record; unknown actions fall back to their raw name. */
export function describeActivity(a: Pick<ActivityItem, 'action' | 'decision' | 'details'>): string {
  const l = labels[a.action]
  const base = typeof l === 'function' ? l(a.details) : (l ?? a.action)
  return a.decision === 'deny' ? `Refused: ${base.charAt(0).toLowerCase()}${base.slice(1)}` : base
}
