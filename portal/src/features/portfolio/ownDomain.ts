/**
 * Phase 23: on a studio's own domain the server's page for `/` carries `<meta name="afm-portfolio" content="slug">`.
 * When it is there the app shows that portfolio at every address of the host and nothing else (no sign-in,
 * no dashboard), because that host only exists for the portfolio.
 */
export function ownDomainSlug(doc: Document = document): string | null {
  const v = doc.head.querySelector<HTMLMetaElement>('meta[name="afm-portfolio"]')?.content?.trim()
  return v ? v : null
}
