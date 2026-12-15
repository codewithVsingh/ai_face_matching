import { Link } from 'react-router'
import { Alert, Button, Card, Icon, PageHeader, PageSpinner } from '../../components/ui'
import { useAccountUsage } from '../../lib/account'
import { formatBytes } from '../../lib/format'

export default function Storage() {
  const usage = useAccountUsage()
  const totals = usage.data?.organizations.reduce(
    (a, w) => ({
      original: a.original + w.original_bytes,
      preview: a.preview + w.preview_bytes,
      thumb: a.thumb + w.thumbnail_bytes,
      zip: a.zip + w.export_bytes,
      pending: a.pending + w.pending_deletions,
    }),
    { original: 0, preview: 0, thumb: 0, zip: 0, pending: 0 },
  )
  return (
    <>
      <PageHeader
        title="Storage usage"
        subtitle="A clear picture of the files in this workspace."
        actions={
          <Button variant="secondary" onClick={() => usage.refetch()} loading={usage.isFetching}>
            Refresh usage
          </Button>
        }
      />
      {usage.isPending && <PageSpinner />}
      {usage.error && <Alert>{usage.error.message}</Alert>}
      {usage.data && totals && (
        <>
          <section className="storage-overview">
            <div className="storage-total">
              <span className="metric-icon">
                <Icon name="storage" />
              </span>
              <p>Tracked storage used</p>
              <h2>{formatBytes(usage.data.total_bytes)}</h2>
              <span>
                Across {usage.data.organizations.length} workspace
                {usage.data.organizations.length === 1 ? '' : 's'}
              </span>
            </div>
            <div className="storage-breakdown">
              {[
                ['Original photographs', totals.original],
                ['Web previews', totals.preview],
                ['Thumbnails', totals.thumb],
                ['Prepared ZIPs', totals.zip],
              ].map(([label, value], i) => (
                <div key={label}>
                  <span className={`storage-dot dot-${i}`} />
                  <span>{label}</span>
                  <strong>{formatBytes(Number(value))}</strong>
                </div>
              ))}
            </div>
          </section>
          <div className="usage-workspaces">
            <h2 className="text-xl font-semibold">Workspace breakdown</h2>
            {usage.data.organizations.map((w) => (
              <Card key={w.org_id}>
                <div className="usage-workspace-heading">
                  <div>
                    <h3>{w.org_name}</h3>
                    <span>
                      {w.event_count} events · {w.photo_count} photos
                    </span>
                  </div>
                  <strong>{formatBytes(w.total_bytes)}</strong>
                </div>
                <div className="usage-mini-stats">
                  <span>
                    Originals <strong>{formatBytes(w.original_bytes)}</strong>
                  </span>
                  <span>
                    Previews & thumbnails <strong>{formatBytes(w.preview_bytes + w.thumbnail_bytes)}</strong>
                  </span>
                  <span>
                    ZIPs <strong>{formatBytes(w.export_bytes)}</strong>
                  </span>
                  {w.quota_bytes != null && (
                    <span>
                      Space left <strong>{formatBytes(w.available_bytes ?? 0)}</strong> of{' '}
                      {formatBytes(w.quota_bytes)}
                    </span>
                  )}
                  {(w.pending_uploads ?? 0) > 0 && (
                    <span>
                      Uploading <strong>{w.pending_uploads}</strong> ({formatBytes(w.reserved_bytes ?? 0)} held)
                    </span>
                  )}
                  {(w.trashed_photo_count ?? 0) > 0 && (
                    <span>
                      In trash <strong>{w.trashed_photo_count}</strong>
                    </span>
                  )}
                </div>
              </Card>
            ))}
          </div>
          <div className="storage-footnote">
            <Icon name="storage" />
            <div>
              <h2>What this number includes</h2>
              <p>
                Recorded original files, previews, thumbnails and ZIP files still tracked by the product. This
                is workspace usage, not the server’s free disk space.{' '}
                {usage.data.organizations.some((w) => w.quota_bytes != null)
                  ? 'A storage limit counts original photos plus uploads in progress.'
                  : 'No account storage quota has been configured.'}
              </p>
              <p>
                Database data, temporary files and files awaiting physical deletion are excluded.{' '}
                {totals.pending > 0
                  ? `${totals.pending} deletion cleanup job(s) are still pending.`
                  : 'Storage totals refresh periodically and can change while processing finishes.'}
              </p>
              <Link to="/app/events">Manage your events →</Link>
            </div>
          </div>
        </>
      )}
    </>
  )
}
