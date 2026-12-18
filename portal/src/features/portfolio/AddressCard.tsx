import { useMutation } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { portfolioApi } from '../../api/portfolio'
import type { PortfolioState } from '../../api/portfolio'
import { Alert, Badge, Button, Switch, TextField, useToast } from '../../components/ui'
import { slugify } from './model'

const DOMAIN_TITLE = { not_set_up: 'Not available here', plan: 'Not part of your plan', waiting: 'Waiting for your DNS record', live: 'Live' } as const

function DomainBadge({ state }: { state: keyof typeof DOMAIN_TITLE }) {
  if (state === 'live') return <Badge tone="good">Live</Badge>
  return <Badge tone="warn">{state === 'waiting' ? 'Waiting for DNS' : state === 'plan' ? 'Not in your plan' : 'Not available'}</Badge>
}

type Props = { org: string; state: PortfolioState; canManage: boolean; onState: (s: PortfolioState) => void }

/**
 * The address, search-engine choice, enquiry switch and custom domain. These take effect straight away (they are
 * not part of the draft), exactly like the reply rules on an invitation.
 */
export function AddressCard({ org, state, canManage, onState }: Props) {
  const toast = useToast()
  const origin = typeof window === 'undefined' ? '' : window.location.origin
  const [slug, setSlug] = useState(state.slug)
  const [domain, setDomain] = useState(state.custom_domain?.name ?? '')
  const [result, setCheck] = useState<{ slug: string; available: boolean; problem: string | null } | null>(null)

  const wanted = slugify(slug)
  const check = result && result.slug === wanted ? result : null
  useEffect(() => {
    if (!wanted || wanted === state.slug) return
    const t = window.setTimeout(() => {
      portfolioApi
        .slugCheck(org, wanted)
        .then((r) => setCheck({ slug: wanted, available: r.available, problem: r.problem }))
        .catch(() => setCheck(null))
    }, 350)
    return () => window.clearTimeout(t)
  }, [wanted, state.slug, org])

  const change = useMutation({
    mutationFn: (s: Parameters<typeof portfolioApi.settings>[1]) => portfolioApi.settings(org, s),
    onSuccess: (s) => {
      onState(s)
      toast.show('Saved.', 'success')
    },
  })
  const url = `${origin}/p/${state.slug}`

  return (
    <div className="space-y-5">
      <div>
        <p className="text-sm font-medium">Your address</p>
        <div className="mt-1.5 flex flex-wrap items-end gap-2">
          <div className="min-w-0 flex-1 basis-64">
            <TextField label="Web address" value={slug} maxLength={40} disabled={!canManage} onChange={(e) => setSlug(e.target.value)} hint={`${origin}/p/${wanted || '…'}`} />
          </div>
          <Button variant="secondary" disabled={!canManage || !wanted || wanted === state.slug || check?.available === false} loading={change.isPending && change.variables?.slug !== undefined} onClick={() => change.mutate({ slug: wanted })}>
            Use this address
          </Button>
        </div>
        <p className="mt-1 text-sm" role="status" aria-live="polite">
          {wanted === state.slug ? (
            <span className="text-muted">This is your current address.</span>
          ) : check === null ? null : check.available ? (
            <span className="text-sage-700">“{wanted}” is available.</span>
          ) : (
            <span className="text-rose-700">{check.problem}</span>
          )}
        </p>
        <p className="mt-1 text-xs text-muted">Changing the address stops the old one working straight away: anyone who saved it will see “not available”.</p>
        {state.live && (
          <p className="mt-2 text-sm">
            Live at{' '}
            <a className="font-medium text-brand-700 underline" href={url} target="_blank" rel="noopener noreferrer">
              {url}
            </a>
          </p>
        )}
      </div>

      <div className="rounded-lg border border-line p-4">
        <Switch checked={state.indexable} disabled={!canManage || change.isPending} label="Let search engines list this page" statusText={state.indexable ? 'Listed' : 'Not listed'} onChange={(v) => change.mutate({ indexable: v })} />
        <p className="mt-2 text-sm text-muted">
          Off by default. While it is off the page asks search engines not to list it and it stays out of the sitemap, but anyone with the address can still open it. Turn it on only when you are happy for the page to be found.
        </p>
        <p className="mt-2 text-xs text-muted">
          Search engines and link previews (WhatsApp, Facebook) read the page’s title, description, share picture and “listed or not” choice from HTML the server writes for each page, so they work without running the app. That needs EventLens to be served from its own web address; on a test copy of EventLens they are saved but not read by anyone. If you change the address, the old one keeps sending visitors to the new one.
        </p>
      </div>

      <div className="rounded-lg border border-line p-4">
        <Switch checked={state.enquiry_enabled} disabled={!canManage || change.isPending} label="Show the enquiry form" statusText={state.enquiry_enabled ? 'On' : 'Off'} onChange={(v) => change.mutate({ enquiry_enabled: v })} />
        <p className="mt-2 text-sm text-muted">Visitors ask about prices or a date. Each enquiry becomes a lead in your Studio CRM marked “Portfolio”, with the same consent tick as your own enquiry form.</p>
      </div>

      <div className="rounded-lg border border-line p-4">
        <div className="flex flex-wrap items-center gap-2">
          <p className="text-sm font-medium">Your own domain (optional)</p>
          {state.custom_domain && <DomainBadge state={state.custom_domain.state} />}
        </div>
        <div className="mt-2 flex flex-wrap items-end gap-2">
          <div className="min-w-0 flex-1 basis-64">
            <TextField label="Domain name" placeholder="photos.yourstudio.com" value={domain} maxLength={253} disabled={!canManage} onChange={(e) => setDomain(e.target.value)} />
          </div>
          <Button variant="secondary" disabled={!canManage || domain.trim().toLowerCase() === (state.custom_domain?.name ?? '')} loading={change.isPending && change.variables?.custom_domain !== undefined} onClick={() => change.mutate({ custom_domain: domain.trim() })}>
            {domain.trim() ? 'Save domain' : 'Remove domain'}
          </Button>
        </div>
        <div className="mt-3 rounded-lg bg-paper p-3 text-sm" aria-live="polite">
          {state.custom_domain ? (
            <>
              <p className="font-medium">{DOMAIN_TITLE[state.custom_domain.state]}</p>
              <p className="mt-1 text-muted">{state.custom_domain.note}</p>
              {state.custom_domain.state === 'waiting' && state.custom_domain.target && (
                <p className="mt-2">
                  Record to add: <span className="font-mono">CNAME</span> <span className="font-mono">{state.custom_domain.name}</span> → <span className="font-mono">{state.custom_domain.target}</span>
                </p>
              )}
            </>
          ) : (
            <p className="text-muted">Your page is always at its EventLens address above. Add a domain you own, then add the DNS record we show here; the page starts working on it once the record is found, and the secure certificate is made automatically.</p>
          )}
        </div>
      </div>
      {change.error && <Alert>{change.error.message}</Alert>}
    </div>
  )
}
