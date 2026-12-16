import type { EventAnalytics } from '../../api/types'
import { Badge, Card } from '../../components/ui'
import { fmtBytes, fmtInt, fmtPct, fmtSeconds } from './model'

const LINK_STATE: Record<string, 'good' | 'neutral' | 'warn'> = { active: 'good', revoked: 'neutral', expired: 'warn' }

/** The staff-only sections: per-link numbers, processing, storage, e-mail and who uploaded how much. Not in the public report. */
export function StaffDetails({ a }: { a: EventAnalytics }) {
  const p = a.processing
  const s = a.storage
  const m = a.mail
  return (
    <div className="space-y-5">
      <Card>
        <h2 className="font-display text-lg font-semibold">Links and QR codes</h2>
        <p className="mb-3 mt-1 text-sm text-muted">Each link is counted on its own, so give every poster or place its own link to compare them. The numbers are kept after the guest sessions are gone.</p>
        {a.links.length === 0 ? (
          <p className="text-sm text-muted">No guest links yet.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <caption className="sr-only">Per link</caption>
              <thead className="text-left">
                <tr>
                  <th scope="col" className="py-2 pr-3 font-medium">Link</th>
                  <th scope="col" className="hidden px-3 py-2 font-medium sm:table-cell">State</th>
                  <th scope="col" className="px-3 py-2 text-right font-medium">Visits</th>
                  <th scope="col" className="px-3 py-2 text-right font-medium">Searches</th>
                  <th scope="col" className="py-2 pl-3 text-right font-medium">Downloads</th>
                </tr>
              </thead>
              <tbody>
                {a.links.map((l) => (
                  <tr key={l.id} className="border-t border-line tabular-nums">
                    <th scope="row" className="py-2 pr-3 text-left font-normal">
                      <span className="break-words">{l.label || (l.kind === 'password' ? 'Password link' : 'Link')}</span>
                      <span className="mt-1 block sm:hidden"><Badge tone={LINK_STATE[l.state] ?? 'neutral'}>{l.state}</Badge></span>
                    </th>
                    <td className="hidden px-3 py-2 sm:table-cell"><Badge tone={LINK_STATE[l.state] ?? 'neutral'}>{l.state}</Badge></td>
                    <td className="px-3 py-2 text-right">{fmtInt(l.visits)}</td>
                    <td className="px-3 py-2 text-right">{fmtInt(l.searches)}</td>
                    <td className="py-2 pl-3 text-right">{fmtInt(l.downloads)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <div className="grid gap-5 lg:grid-cols-2">
        <Card>
          <h2 className="font-display text-lg font-semibold">Photo processing</h2>
          <dl className="mt-3 grid grid-cols-[1fr_auto] gap-y-2 text-sm">
            <dt>Ready</dt><dd className="text-right tabular-nums">{fmtInt(p.photos_ready)}</dd>
            <dt>Still processing</dt><dd className="text-right tabular-nums">{fmtInt(p.photos_processing)}</dd>
            <dt>Failed</dt><dd className="text-right tabular-nums">{fmtInt(p.photos_failed)}</dd>
            <dt>Held back by the scanner</dt><dd className="text-right tabular-nums">{fmtInt(p.photos_quarantined)}</dd>
            <dt>Jobs done / failed (in range)</dt><dd className="text-right tabular-nums">{fmtInt(p.jobs_succeeded)} / {fmtInt(p.jobs_failed)}</dd>
            <dt>Failure rate</dt><dd className="text-right tabular-nums">{fmtPct(p.failure_rate, 1)}</dd>
            <dt>Average time per photo</dt><dd className="text-right tabular-nums">{fmtSeconds(p.avg_seconds)}</dd>
          </dl>
          {Object.keys(p.failures).length > 0 && (
            <p className="mt-3 text-sm text-muted">
              Why photos failed:{' '}
              {Object.entries(p.failures)
                .map(([k, v]) => `${k.replaceAll('_', ' ')} (${v})`)
                .join(', ')}
            </p>
          )}
        </Card>
        <Card>
          <h2 className="font-display text-lg font-semibold">Storage</h2>
          <dl className="mt-3 grid grid-cols-[1fr_auto] gap-y-2 text-sm">
            <dt>Originals</dt><dd className="text-right tabular-nums">{fmtBytes(s.original_bytes)}</dd>
            <dt>Previews</dt><dd className="text-right tabular-nums">{fmtBytes(s.preview_bytes)}</dd>
            <dt>Thumbnails</dt><dd className="text-right tabular-nums">{fmtBytes(s.thumbnail_bytes)}</dd>
            <dt>Whole workspace</dt>
            <dd className="text-right tabular-nums">
              {fmtBytes(s.workspace_used_bytes)}
              {s.workspace_quota_bytes != null ? ` of ${fmtBytes(s.workspace_quota_bytes)}` : ''}
            </dd>
          </dl>
          {s.share_of_quota != null && <p className="mt-3 text-sm text-muted">This event uses {fmtPct(s.share_of_quota, 1)} of the workspace allowance.</p>}
        </Card>
      </div>

      <div className="grid gap-5 lg:grid-cols-2">
        <Card>
          <h2 className="font-display text-lg font-semibold">E-mail delivery</h2>
          <p className="mb-3 mt-1 text-sm text-muted">Counted when each message is finished, so the totals stay after the messages themselves are deleted. Verified only against the local mail catcher.</p>
          <dl className="grid grid-cols-[1fr_auto] gap-y-2 text-sm">
            <dt>Sent</dt><dd className="text-right tabular-nums">{fmtInt(m.sent)}</dd>
            <dt>Failed</dt><dd className="text-right tabular-nums">{fmtInt(m.failed)}</dd>
            <dt>Gave up (too old)</dt><dd className="text-right tabular-nums">{fmtInt(m.expired)}</dd>
            <dt>Waiting now</dt><dd className="text-right tabular-nums">{fmtInt(m.waiting)}</dd>
          </dl>
        </Card>
        <Card>
          <h2 className="font-display text-lg font-semibold">Who uploaded</h2>
          <p className="mb-3 mt-1 text-sm text-muted">Team members only, so photographers working together can see their share.</p>
          {a.photographers.length === 0 ? (
            <p className="text-sm text-muted">No uploads yet.</p>
          ) : (
            <table className="w-full text-sm">
              <caption className="sr-only">Uploads per team member</caption>
              <thead className="text-left">
                <tr>
                  <th scope="col" className="py-1 pr-3 font-medium">Name</th>
                  <th scope="col" className="px-2 py-1 text-right font-medium">Photos</th>
                  <th scope="col" className="px-2 py-1 text-right font-medium">Failed</th>
                  <th scope="col" className="py-1 pl-2 text-right font-medium">Size</th>
                </tr>
              </thead>
              <tbody>
                {a.photographers.map((r) => (
                  <tr key={r.name} className="border-t border-line tabular-nums">
                    <th scope="row" className="py-1.5 pr-3 text-left font-normal">{r.name}</th>
                    <td className="px-2 py-1.5 text-right">{fmtInt(r.photos)}</td>
                    <td className="px-2 py-1.5 text-right">{fmtInt(r.failed)}</td>
                    <td className="py-1.5 pl-2 text-right">{fmtBytes(r.bytes)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </Card>
      </div>
    </div>
  )
}
