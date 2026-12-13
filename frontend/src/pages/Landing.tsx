import { Link } from 'react-router'
import { APP_NAME } from '../lib/brand'
import { buttonClass } from '../components/ui'

const tiles = [
  'from-amber-200 to-orange-300',
  'from-rose-200 to-pink-300',
  'from-sky-200 to-indigo-300',
  'from-emerald-200 to-teal-300',
  'from-violet-200 to-fuchsia-300',
  'from-yellow-100 to-amber-300',
  'from-cyan-200 to-sky-300',
  'from-lime-200 to-green-300',
  'from-orange-200 to-rose-300',
]

function HeroVisual() {
  return (
    <div className="relative mx-auto w-full max-w-sm" aria-hidden="true">
      <div className="rotate-2 rounded-[2rem] border border-line-strong bg-surface p-3 shadow-2xl">
        <div className="mb-3 flex items-center justify-between px-2 pt-1">
          <span className="font-display text-sm font-semibold">Priya &amp; Arjun · Wedding</span>
          <span className="rounded-full bg-sage-50 px-2 py-0.5 text-[11px] font-medium text-sage-700">Your photos · 14</span>
        </div>
        <div className="grid grid-cols-3 gap-1.5">
          {tiles.map((t, i) => (
            <div key={t} className={`aspect-square rounded-lg bg-gradient-to-br ${t} ${i % 4 === 0 ? 'ring-2 ring-ember-600' : 'opacity-70'}`} />
          ))}
        </div>
        <div className="mt-3 flex items-center gap-3 rounded-xl bg-paper px-3 py-2.5">
          <div className="grid size-10 place-items-center rounded-full bg-gradient-to-br from-orange-200 to-rose-300 text-lg">🙂</div>
          <div className="text-xs">
            <p className="font-medium">Find my photos</p>
            <p className="text-muted">Selfie stays on this event only</p>
          </div>
        </div>
      </div>
    </div>
  )
}

const steps = [
  { n: '1', title: 'Upload the event', body: 'Drop in your photos. We make web-sized previews, strip location data from them, and keep your originals untouched.' },
  { n: '2', title: 'Share one private link', body: 'Send a link or print a QR code. Protect it with a password, an expiry date, or limit it to one album. Revoke it any time.' },
  { n: '3', title: 'Guests find themselves', body: 'Guests open the link, take a selfie and see their photos. They can also just browse the whole gallery.' },
]

const promises = [
  ['Only inside this event', 'A selfie is compared with faces from this one event. There is no global face index and no search across events or people.'],
  ['Your selfie is not kept', 'It is read into memory, turned into numbers, compared, and thrown away. We only remember which photos matched, until you leave or withdraw.'],
  ['Consent comes first', 'Nothing is processed until the guest agrees to a plain-language notice, and they can withdraw whenever they like.'],
  ['Off unless the owner turns it on', 'Face matching is disabled for every new event. Without it, guests still get a normal private gallery.'],
  ['Matching never unlocks photos', 'It only sorts what a guest could already see through their link. Hidden photos and other albums stay out of reach.'],
  ['You stay in control', 'Hide photos, revoke links, switch face matching off (which deletes the event’s face data), or delete the photos themselves.'],
]

export default function Landing() {
  return (
    <>
      <section className="mx-auto grid max-w-6xl items-center gap-12 px-4 py-14 md:grid-cols-[1.15fr_1fr] md:py-24">
        <div>
          <p className="mb-4 inline-block rounded-full bg-ember-50 px-3 py-1 text-sm font-medium text-ember-700">
            Event photos, found by selfie
          </p>
          <h1 className="font-display text-4xl font-semibold leading-[1.08] tracking-tight sm:text-6xl">
            Every guest finds their photos in seconds.
          </h1>
          <p className="mt-5 max-w-xl text-lg text-muted">
            Upload an event once. Guests open a private link, take a selfie, and see their own photos — matched inside that single
            event and nowhere else.
          </p>
          <div className="mt-8 flex flex-wrap gap-3">
            <Link to="/register" className={buttonClass('primary', 'lg')}>
              Start an event
            </Link>
            <a href="#how" className={buttonClass('secondary', 'lg')}>
              See how it works
            </a>
          </div>
          <p className="mt-4 text-sm text-muted">Are you a guest? Open the link or scan the QR code your photographer gave you.</p>
        </div>
        <HeroVisual />
      </section>

      <section id="how" className="border-y border-line bg-surface py-16">
        <div className="mx-auto max-w-6xl px-4">
          <h2 className="font-display text-3xl font-semibold tracking-tight">How {APP_NAME} works</h2>
          <ol className="mt-8 grid gap-6 md:grid-cols-3">
            {steps.map((s) => (
              <li key={s.n} className="rounded-2xl border border-line bg-paper p-6">
                <span className="grid size-9 place-items-center rounded-full bg-ember-600 font-display font-semibold text-white">{s.n}</span>
                <h3 className="mt-4 font-display text-xl font-semibold">{s.title}</h3>
                <p className="mt-2 text-[15px] text-muted">{s.body}</p>
              </li>
            ))}
          </ol>
        </div>
      </section>

      <section id="privacy" className="py-16">
        <div className="mx-auto max-w-6xl px-4">
          <h2 className="font-display text-3xl font-semibold tracking-tight">Private by design</h2>
          <p className="mt-2 max-w-2xl text-muted">Faces are sensitive. These rules are built into how the product works, not added later.</p>
          <dl className="mt-8 grid gap-x-8 gap-y-6 sm:grid-cols-2 lg:grid-cols-3">
            {promises.map(([t, b]) => (
              <div key={t} className="border-t-2 border-ink pt-3">
                <dt className="font-semibold">{t}</dt>
                <dd className="mt-1 text-[15px] text-muted">{b}</dd>
              </div>
            ))}
          </dl>
        </div>
      </section>

      <section className="bg-ink py-16 text-white">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-6 px-4">
          <h2 className="max-w-xl font-display text-3xl font-semibold tracking-tight">Ready to share your next event?</h2>
          <Link to="/register" className={buttonClass('primary', 'lg', 'bg-white !text-ink hover:!bg-white/90')}>
            Create an account
          </Link>
        </div>
      </section>
    </>
  )
}
