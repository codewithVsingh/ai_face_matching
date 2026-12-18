import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { events } from '../../api/photographer'
import { Alert, Badge, Button, Card, EmptyState, Icon, PageHeader, PageSpinner, PermissionDenied, TextAreaField, TextField } from '../../components/ui'
import { EventCover, StatusBadge } from '../../features/events/EventBits'
import { AccessChips } from '../../features/events/AccessChips'
import { useActiveWorkspace } from '../../lib/workspace'

/**
 * Standalone galleries: portfolios, deliveries and showcases that are not tied to a live event.
 * A gallery is the same record as an event (photos, albums, collections, links, design), without
 * face matching. Everything else works the same way, so the control centre is shared.
 */
export default function Galleries() {
  const { active, can } = useActiveWorkspace()
  const canWrite = can('galleries.create')
  const list = useQuery({ queryKey: ['events', 'gallery'], queryFn: () => events.listKind('gallery') })
  const [creating, setCreating] = useState(false)
  const rows = list.data ?? []

  return (
    <>
      <PageHeader
        title="Galleries"
        subtitle="Portfolios, deliveries and showcases that are not tied to a live event. They use the same photos, albums, collections, links and design tools as events, without face matching."
        actions={
          canWrite &&
          !creating && (
            <Button onClick={() => setCreating(true)}>
              <Icon name="plus" /> New gallery
            </Button>
          )
        }
      />
      {creating && <NewGallery onCancel={() => setCreating(false)} />}
      {list.isPending && <PageSpinner />}
      {list.error && <Alert>{list.error.message}</Alert>}
      {active && !canWrite && rows.length === 0 && list.data && (
        <PermissionDenied title="No galleries are assigned to you yet">
          As a {active.role_label ?? active.role} in {active.org_name} you only see the galleries an owner or admin assigns to you.
        </PermissionDenied>
      )}
      {canWrite && list.data && rows.length === 0 && !creating && (
        <EmptyState title="No galleries yet" action={<Button onClick={() => setCreating(true)}>Create your first gallery</Button>}>
          A gallery is a place to present finished work. Add photographs, group them in collections, pick a look and share a link.
        </EmptyState>
      )}
      {rows.length > 0 && (
        <ul className="event-grid grid gap-5 sm:grid-cols-2 xl:grid-cols-3">
          {rows.map((g) => (
            <li key={g.id} className="event-card-wrap">
              <Link to={`/app/events/${g.id}`} className="block h-full rounded-2xl focus-visible:outline-offset-4">
                <Card className="event-card h-full transition-shadow hover:shadow-md">
                  <EventCover ev={g} />
                  <h2 className="font-display text-xl font-semibold leading-snug">{g.name}</h2>
                  {g.description && <p className="event-meta">{g.description}</p>}
                  <div className="mt-4 flex flex-wrap items-center gap-2 text-sm">
                    <StatusBadge ev={g} />
                    <Badge>
                      {g.asset_count} photo{g.asset_count === 1 ? '' : 's'}
                    </Badge>
                    <Badge>
                      {g.album_count ?? 0} album{g.album_count === 1 ? '' : 's'}
                    </Badge>
                  </div>
                  <div className="event-card-footer">
                    <span>Open gallery</span>
                    <Icon name="arrow" />
                  </div>
                </Card>
              </Link>
              <AccessChips ev={g} />
            </li>
          ))}
        </ul>
      )}
      {!canWrite && rows.length > 0 && <p className="mt-6 text-sm text-muted">Only owners, admins and photographers can create galleries.</p>}
      {canWrite && rows.length > 0 && (
        <p className="mt-6 text-sm text-muted">
          Looking for a wedding or party where guests find themselves by face? Those are <Link className="text-brand-700 underline" to="/app/events">events</Link>.
        </p>
      )}
    </>
  )
}

function NewGallery({ onCancel }: { onCancel: () => void }) {
  const navigate = useNavigate()
  const qc = useQueryClient()
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [client, setClient] = useState('')
  const create = useMutation({
    mutationFn: () =>
      events.create({
        name: name.trim(),
        kind: 'gallery',
        description: description.trim() || undefined,
        client_name: client.trim() || undefined,
      }),
    onSuccess: (g) => {
      qc.invalidateQueries({ queryKey: ['events'] })
      qc.invalidateQueries({ queryKey: ['dashboard'] })
      navigate(`/app/events/${g.id}`)
    },
  })
  return (
    <Card className="mb-6">
      <form
        className="grid gap-4"
        aria-label="New gallery"
        onSubmit={(e) => {
          e.preventDefault()
          if (name.trim()) create.mutate()
        }}
      >
        <h2 className="font-display text-xl font-semibold">New gallery</h2>
        <TextField label="Gallery name" value={name} onChange={(e) => setName(e.target.value)} required maxLength={200} autoFocus placeholder="Portfolio 2026" />
        <TextAreaField label="Description (optional)" value={description} onChange={(e) => setDescription(e.target.value)} maxLength={1500} rows={3} hint="Shown to your team. Guests see the description you write in Gallery design." />
        <TextField label="Client (optional)" value={client} onChange={(e) => setClient(e.target.value)} maxLength={160} />
        {create.error && <Alert>{create.error.message}</Alert>}
        <div className="flex flex-wrap gap-2">
          <Button type="submit" disabled={!name.trim() || create.isPending}>
            {create.isPending ? 'Creating…' : 'Create gallery'}
          </Button>
          <Button type="button" variant="ghost" onClick={onCancel}>
            Cancel
          </Button>
        </div>
      </form>
    </Card>
  )
}
