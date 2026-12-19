import { Link } from 'react-router'
import { Alert, EmptyState, PageSpinner } from '../../components/ui'
import { EmailFavourites } from '../../features/guest/EmailFavourites'
import { GuestDownloads } from '../../features/exports/GuestDownloads'
import { GuestPhotos } from './GuestPhotos'
import { useGuestFavorites } from './hooks'

export default function GuestFavorites() {
  const q = useGuestFavorites()
  return (
    <div className="guest-page">
      <h1 className="guest-serif text-3xl">Favourites</h1>
      <p className="mt-1 text-sm text-muted">Kept only for this visit, and only while you can still see the photo.</p>
      <div className="mt-4">
        {q.isPending && <PageSpinner />}
        {q.error && <Alert>{q.error.message}</Alert>}
        {q.data && q.data.items.length === 0 && (
          <EmptyState title="No favourites yet">
            Tap the heart on any photo to keep it here. <Link to="/guest/albums" className="underline">Browse albums</Link>.
          </EmptyState>
        )}
        {q.data && q.data.items.length > 0 && (
          <>
            <GuestDownloads scope="favorites" count={q.data.items.length} label={`Download ${q.data.items.length} favourite${q.data.items.length === 1 ? '' : 's'} as ZIP`} />
            <GuestPhotos items={q.data.items} label="Favourite photos" />
            <EmailFavourites count={q.data.items.length} />
          </>
        )}
      </div>
    </div>
  )
}
