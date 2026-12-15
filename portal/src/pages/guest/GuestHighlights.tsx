import { Link } from 'react-router'
import { Alert, EmptyState, PageSpinner } from '../../components/ui'
import { useGalleryLook } from '../../features/gallery/layouts'
import { GuestPhotos } from './GuestPhotos'
import { useGuestHighlights } from './hooks'

export default function GuestHighlights() {
  const q = useGuestHighlights()
  const look = useGalleryLook()
  return (
    <div className="guest-page">
      <h1 className="guest-serif text-3xl">Highlights</h1>
      <p className="mt-1 text-sm text-muted">Chosen by the photographer.</p>
      <div className="mt-4">
        {q.isPending && <PageSpinner label="Loading highlights" />}
        {q.error && <Alert>{q.error.message}</Alert>}
        {q.data && q.data.items.length === 0 && (
          <EmptyState title="No highlights right now" action={<Link to="/guest/albums" className="underline">Browse albums</Link>}>
            The photographer hasn’t picked any, or they aren’t available on your link.
          </EmptyState>
        )}
        {q.data && q.data.items.length > 0 && <GuestPhotos items={q.data.items} label="Highlight photos" layout={look.photo_layout === 'editorial' ? 'editorial' : 'masonry'} />}
      </div>
    </div>
  )
}
