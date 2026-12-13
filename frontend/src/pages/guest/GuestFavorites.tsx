import { Link } from 'react-router'
import { Alert, EmptyState, PageSpinner } from '../../components/ui'
import { GuestDownloads } from '../../features/exports/GuestDownloads'
import { GuestPhotos } from './GuestPhotos'
import { useGuestFavorites } from './hooks'

export default function GuestFavorites() {
  const q = useGuestFavorites()
  return (
    <div>
      {q.isPending && <PageSpinner />}
      {q.error && <Alert>{q.error.message}</Alert>}
      {q.data && q.data.items.length === 0 && (
        <EmptyState title="No favourites yet">
          Tap the heart on any photo to keep it here. <Link to="/guest" className="underline">Browse all photos</Link>.
        </EmptyState>
      )}
      {q.data && q.data.items.length > 0 && (
        <>
          <p className="mb-3 text-sm text-muted">Favourites are kept only for this visit.</p>
          <GuestDownloads scope="favorites" count={q.data.items.length} label={`Download ${q.data.items.length} favourite${q.data.items.length === 1 ? '' : 's'} as ZIP`} />
          <GuestPhotos items={q.data.items} label="Favourite photos" />
        </>
      )}
    </div>
  )
}
