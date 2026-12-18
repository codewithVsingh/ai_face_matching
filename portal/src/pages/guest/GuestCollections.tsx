import { useCallback, useMemo } from 'react'
import { Link, useParams } from 'react-router'
import { Alert, EmptyState, PageSpinner } from '../../components/ui'
import { GuestDownloads } from '../../features/exports/GuestDownloads'
import { CollectionCard } from '../../features/gallery/FeaturedCollections'
import { LayoutToggle } from '../../features/gallery/LayoutToggle'
import { useLayoutChoice } from '../../features/gallery/layouts'
import { BackLink, GuestPhotos } from './GuestPhotos'
import { useGuestAssets, useGuestCollections } from './hooks'

const plural = (n: number) => `${n} photo${n === 1 ? '' : 's'}`

/** Collections: sets of photos the photographer grouped (they can cut across albums). */
export default function GuestCollections() {
  const { collectionId } = useParams()
  return collectionId ? <CollectionView collectionId={collectionId} /> : <CollectionList />
}

function CollectionList() {
  const q = useGuestCollections()
  if (q.isPending) return <PageSpinner label="Loading collections" />
  if (q.error) return <div className="guest-page"><Alert>{q.error.message}</Alert></div>
  return (
    <div className="guest-page">
      <h1 className="guest-serif text-3xl">Collections</h1>
      <p className="mt-1 text-sm text-muted">Sets of photos chosen by the photographer. A photo can be in several.</p>
      {q.data.length === 0 ? (
        <div className="mt-6">
          <EmptyState title="No collections here">The photographer hasn’t shared any collections on this link.</EmptyState>
        </div>
      ) : (
        <ul className="mt-5 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {q.data.map((c) => (
            <li key={c.id}>
              <CollectionCard item={c} to={`/guest/collections/${c.id}`} />
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

function CollectionView({ collectionId }: { collectionId: string }) {
  const sets = useGuestCollections()
  const { layout, setLayout, canSwitch } = useLayoutChoice()
  const q = useGuestAssets(undefined, undefined, true, collectionId)
  const items = useMemo(() => q.data?.pages.flatMap((p) => p.items) ?? [], [q.data])
  const total = q.data?.pages[0]?.total ?? 0
  const onNearEnd = useCallback(() => {
    if (q.hasNextPage && !q.isFetchingNextPage) void q.fetchNextPage()
  }, [q])
  const set = sets.data?.find((c) => c.id === collectionId)

  if (sets.isPending) return <PageSpinner label="Loading collection" />
  // a collection this link cannot open looks exactly like one that does not exist
  if (!set)
    return (
      <div className="guest-page">
        <EmptyState title="This collection isn’t available" action={<Link to="/guest/collections" className="underline">Back to collections</Link>}>
          It may have been removed or isn’t part of your link.
        </EmptyState>
      </div>
    )
  return (
    <div className="guest-page">
      <BackLink to="/guest/collections">All collections</BackLink>
      <div className="mt-1 flex flex-wrap items-end justify-between gap-3">
        <h1 className="guest-serif text-3xl">{set.title}</h1>
        {canSwitch && <LayoutToggle layout={layout} onChange={setLayout} />}
      </div>
      {set.description && <p className="mt-2 max-w-2xl whitespace-pre-line text-[15px] leading-relaxed text-muted">{set.description}</p>}
      <p className="mt-1 text-sm text-muted" role="status" aria-live="polite">
        {q.isSuccess && plural(total)}
      </p>
      <div className="mt-4">
        {q.isSuccess && total > 0 && <GuestDownloads scope="all" collectionId={collectionId} count={total} label={`Download this collection (${total}) as ZIP`} list={false} />}
        {q.isPending && <PageSpinner label="Loading photos" />}
        {q.error && <Alert>{q.error.message}</Alert>}
        {q.isSuccess && items.length === 0 && <EmptyState title="No photos here yet">Nothing in this collection is visible right now.</EmptyState>}
        {items.length > 0 && <GuestPhotos items={items} label={set.title} onNearEnd={onNearEnd} layout={layout} />}
        {q.isFetchingNextPage && <PageSpinner label="Loading more photos" />}
      </div>
    </div>
  )
}
