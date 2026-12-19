import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useParams } from 'react-router'
import { favListApi } from '../../api/favlist'
import { ApiError } from '../../api/http'
import { Alert, Button, Card, PageSpinner } from '../../components/ui'
import { APP_NAME } from '../../lib/brand'

/**
 * Phase 27.2: `/f/<token>` - the page the e-mail opens. It only shows the picks (no download, same watermark as the gallery).
 * Saying yes to a share with the studio, or deleting the list and address, are buttons: mail scanners open links.
 */
export default function FavouriteList() {
  const { token = '' } = useParams()
  const qc = useQueryClient()
  const list = useQuery({ queryKey: ['favlist', token], queryFn: () => favListApi.view(token), retry: false })
  const share = useMutation({ mutationFn: () => favListApi.share(token), onSuccess: () => qc.invalidateQueries({ queryKey: ['favlist', token] }) })
  const withdraw = useMutation({ mutationFn: () => favListApi.withdraw(token) })
  const gone = list.error instanceof ApiError && list.error.status === 404
  return (
    <main className="mx-auto max-w-3xl px-4 py-12">
      <p className="text-center font-display text-lg font-semibold">{APP_NAME}</p>
      {list.isPending && <PageSpinner />}
      {(gone || (list.error && !gone)) && (
        <Card className="mt-6">
          <h1 className="font-display text-2xl font-semibold">This list isn’t available</h1>
          <p className="mt-2 text-[15px] text-muted">{gone ? 'The link may have expired (they last about 30 days), the gallery may have closed, or you already deleted the list.' : 'That didn’t work. Please try again.'}</p>
        </Card>
      )}
      {withdraw.isSuccess && (
        <Card className="mt-6">
          <h1 className="font-display text-2xl font-semibold">Deleted</h1>
          <p className="mt-2 text-[15px] text-muted">Your list{list.data?.share !== 'none' ? ' and your e-mail address' : ''} were deleted. The link no longer works.</p>
        </Card>
      )}
      {list.data && !withdraw.isSuccess && (
        <div className="mt-6 space-y-5">
          <div>
            <h1 className="font-display text-2xl font-semibold">Your favourites from {list.data.event_name}</h1>
            <p className="text-sm text-muted">Photographed by {list.data.studio_name}. This page is just for you: keep the link to yourself.</p>
          </div>
          {list.data.share === 'asked' && (
            <Card>
              <h2 className="font-display text-lg font-semibold">Share these picks with {list.data.studio_name}?</h2>
              <p className="mt-1 text-[15px] text-muted">{list.data.notice}</p>
              {share.error && <Alert className="mt-3">That didn’t work. Please try again.</Alert>}
              <div className="mt-4 flex flex-wrap gap-2">
                <Button loading={share.isPending} onClick={() => share.mutate()}>Yes, share them</Button>
                <Button variant="secondary" loading={withdraw.isPending} onClick={() => withdraw.mutate()}>No, delete my list and address</Button>
              </div>
            </Card>
          )}
          {list.data.share === 'confirmed' && (
            <Alert tone="good">
              You agreed to share these picks with {list.data.studio_name}, who may contact you at this address. You can undo it any time with “Delete my list and address” below.
            </Alert>
          )}
          {list.data.items.length === 0 ? (
            <p className="text-[15px] text-muted">None of these photos are shown any more.</p>
          ) : (
            <ul role="list" className="grid grid-cols-2 gap-3 sm:grid-cols-3">
              {list.data.items.map((p, i) => (
                <li key={p.id}>
                  <a href={p.preview_url} target="_blank" rel="noreferrer">
                    <img src={p.thumb_url} alt={`Favourite photo ${i + 1}`} loading="lazy" className="aspect-[4/3] w-full rounded-xl border border-line object-cover" />
                  </a>
                </li>
              ))}
            </ul>
          )}
          {list.data.share !== 'asked' && (
            <Button variant="ghost" loading={withdraw.isPending} onClick={() => withdraw.mutate()}>Delete my list{list.data.share === 'confirmed' ? ' and address' : ''}</Button>
          )}
        </div>
      )}
    </main>
  )
}
