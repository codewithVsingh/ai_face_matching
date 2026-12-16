import { useGuestCorporate } from '../../pages/guest/hooks'

const safeHref = (u: string | null) => (u && /^https:\/\//i.test(u) ? u : null)

/** "Presented by": the sponsors the host chose to show. A logo is an image; a sponsor without one shows its name. */
export function SponsorBand() {
  const items = useGuestCorporate().data?.sponsors ?? []
  if (items.length === 0) return null
  return (
    <section aria-label="Sponsors" className="guest-sponsors px-4 py-4">
      <p className="text-center text-xs uppercase tracking-wide text-muted">Presented by</p>
      <ul className="mt-2 flex flex-wrap items-center justify-center gap-x-6 gap-y-3">
        {items.map((s) => {
          const href = safeHref(s.url)
          const face = s.logo_url ? <img src={s.logo_url} alt={s.name} className="max-h-10 max-w-32 object-contain" /> : <span className="text-sm font-medium">{s.name}</span>
          return (
            <li key={s.id}>
              {href ? (
                <a href={href} target="_blank" rel="noopener noreferrer sponsored" aria-label={`${s.name} (opens their website)`}>
                  {face}
                </a>
              ) : (
                face
              )}
            </li>
          )
        })}
      </ul>
    </section>
  )
}
