import { useQuery } from '@tanstack/react-query'
import { useCallback, useEffect } from 'react'
import { useParams } from 'react-router'
import { publicPortfolioApi } from '../api/portfolio'
import { ApiError } from '../api/http'
import { PageSpinner } from '../components/ui'
import { EnquiryForm } from '../features/portfolio/EnquiryForm'
import { PortfolioView } from '../features/portfolio/PortfolioView'
import { metaFor } from '../features/portfolio/meta'
import type { Meta } from '../features/portfolio/meta'
import { PublicNotice } from './crm/EnquiryPage'

function set(name: string, content: string, attr: 'name' | 'property' = 'name') {
  const el = document.createElement('meta')
  el.setAttribute(attr, name)
  el.content = content
  el.dataset.portfolioMeta = '1'
  document.head.appendChild(el)
}

/** Writes the page's own title and tags; everything is removed again when the page closes. */
function usePageMeta(m: Meta | null) {
  useEffect(() => {
    if (!m) return
    const before = document.title
    document.title = m.title
    set('description', m.description)
    // the app's own index.html already says "noindex" for every page: change that one tag for this page
    // rather than adding a second, conflicting one (search engines obey the stricter of two)
    const existing = document.head.querySelector<HTMLMetaElement>('meta[name="robots"]:not([data-portfolio-meta])')
    const previousRobots = existing?.content ?? null
    if (existing) existing.content = m.robots
    else set('robots', m.robots)
    set('og:title', m.title, 'property')
    set('og:description', m.description, 'property')
    set('og:type', 'website', 'property')
    set('og:url', m.canonical, 'property')
    if (m.image) {
      set('og:image', m.image, 'property')
      set('twitter:card', 'summary_large_image')
    }
    const link = document.createElement('link')
    link.rel = 'canonical'
    link.href = m.canonical
    link.dataset.portfolioMeta = '1'
    document.head.appendChild(link)
    const ld = document.createElement('script')
    ld.type = 'application/ld+json'
    ld.dataset.portfolioMeta = '1'
    ld.textContent = JSON.stringify(m.jsonLd)
    document.head.appendChild(ld)
    return () => {
      document.title = before
      if (existing && previousRobots !== null) existing.content = previousRobots
      document.head.querySelectorAll('[data-portfolio-meta]').forEach((n) => n.remove())
    }
  }, [m])
}

/** `/p/:slug` - a studio's public portfolio. No sign-in, no cookies, no tracking, nothing loaded from another site. */
export default function PortfolioPage({ slug: fixed }: { slug?: string }) {
  const { slug: fromRoute = '' } = useParams()
  const slug = fixed ?? fromRoute
  const page = useQuery({ queryKey: ['portfolio-public', slug], queryFn: () => publicPortfolioApi.get(slug), retry: false, staleTime: 60_000 })
  const data = page.data
  const meta = data ? metaFor(data, window.location.origin) : null
  usePageMeta(meta)
  const photoSrc = useCallback((id: string, size: 'thumb' | 'preview') => publicPortfolioApi.photo(slug, id, size), [slug])

  if (page.isPending) return <PageSpinner label="Opening the portfolio" />
  if (page.error || !data) {
    const gone = page.error instanceof ApiError && page.error.status === 404
    return gone ? <PublicNotice title="This page is not available">It may not be published yet, or it has been switched off.</PublicNotice> : <PublicNotice title="The page could not be opened">Check your connection and try again.</PublicNotice>
  }
  return (
    <PortfolioView content={data.content} studio={data.studio} logoSrc={data.studio.has_logo ? publicPortfolioApi.logo(slug) : null} photoSrc={photoSrc}>
      {data.enquiry.enabled ? <EnquiryForm slug={slug} studioName={data.studio.name} notice={data.enquiry.notice} noticeVersion={data.enquiry.notice_version} interests={data.enquiry.interests} /> : undefined}
    </PortfolioView>
  )
}
