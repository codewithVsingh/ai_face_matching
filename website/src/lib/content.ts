/**
 * Marketing copy that more than one page uses. House rule for everything on this site: say only what
 * the product does today (see the project README). No accuracy figures, no legal-compliance claims,
 * no prices, no testimonials or customer counts: none of those exist yet or have been checked.
 */

export const steps = [
  {
    n: '1',
    title: 'Upload the event',
    body: 'Drop in your photos. We make web-sized previews, strip location data from them, and keep your originals untouched.',
  },
  {
    n: '2',
    title: 'Share one private link',
    body: 'Send a link or print a QR code. Protect it with a password, an expiry date, or limit it to one album. Revoke it any time.',
  },
  {
    n: '3',
    title: 'Guests find themselves',
    body: 'Guests open the link, take a selfie and see their photos. They can also just browse the whole gallery.',
  },
] as const

export const promises = [
  ['Only inside this event', 'A selfie is compared with faces from this one event. There is no global face index and no search across events or people.'],
  ['Your selfie is not kept', 'It is read into memory, turned into numbers, compared, and thrown away. We only remember which photos matched, until you leave or withdraw.'],
  ['Consent comes first', 'Nothing is processed until the guest agrees to a plain-language notice, and they can withdraw whenever they like.'],
  ['Off unless the owner turns it on', 'Face matching is disabled for every new event. Without it, guests still get a normal private gallery.'],
  ['Matching never unlocks photos', 'It only sorts what a guest could already see through their link. Hidden photos and other albums stay out of reach.'],
  ['You stay in control', 'Hide photos, revoke links, switch face matching off (which deletes the event’s face data), or delete the photos themselves.'],
] as const
