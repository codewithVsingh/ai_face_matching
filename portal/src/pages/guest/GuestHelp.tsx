import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { guest } from '../../api/guest'
import { Button, ConfirmDialog, useToast } from '../../components/ui'
import { PrivacyForm } from '../../features/guest/PrivacyForm'
import { useInstallPrompt } from '../../features/guest/pwa'
import { useGuestSession } from '../../lib/session'

function Topic({ id, title, children }: { id: string; title: string; children: React.ReactNode }) {
  return (
    <section id={id} aria-labelledby={`${id}-h`} className="scroll-mt-20 border-t border-line pt-5">
      <h2 id={`${id}-h`} className="guest-serif text-xl">{title}</h2>
      <div className="mt-2 space-y-2 text-[15px] leading-relaxed text-muted">{children}</div>
    </section>
  )
}

/** Plain-language help. It says what you can do yourself and what only the photographer can do. */
export default function GuestHelp() {
  const s = useGuestSession().data
  const qc = useQueryClient()
  const toast = useToast()
  const navigate = useNavigate()
  const install = useInstallPrompt()
  const [confirm, setConfirm] = useState(false)
  const withdraw = useMutation({
    mutationFn: guest.withdraw,
    onSuccess: () => {
      qc.setQueryData(['guest', 'matches'], { count: 0, matches: [] })
      qc.invalidateQueries({ queryKey: ['guest', 'session'] })
      setConfirm(false)
      toast.show('Consent withdrawn. Your matches were deleted.', 'success')
    },
  })
  const leave = useMutation({
    mutationFn: guest.exit,
    onSettled: () => {
      qc.removeQueries({ queryKey: ['guest'] })
      navigate('/guest/ended', { replace: true, state: { left: true } })
    },
  })
  if (!s) return null
  const site = s.studio.website && /^https?:\/\//i.test(s.studio.website) ? s.studio.website : null
  return (
    <div className="guest-page max-w-2xl space-y-6">
      <div>
        <h1 className="guest-serif text-3xl">Help &amp; privacy</h1>
        <p className="mt-1 text-sm text-muted">For {s.event.name}, photographed by {s.studio.name}.</p>
      </div>

      <Topic id="access" title="Getting in">
        <p>You arrived through a private link or QR code. There is no account to make. If the link expired or was turned off, you will see a message saying so, and the photographer can send a new one.</p>
      </Topic>
      <Topic id="find" title="How finding your photos works">
        {s.face_search.available ? (
          <p>
            Choose <Link to="/guest/find" className="underline">My photos</Link>, agree to face matching and take a selfie. Your selfie is compared with the faces in this event only, then discarded: it is never stored. Matching is not perfect, so also look through the albums.
          </p>
        ) : (
          <p>Face matching is not turned on for this event, so photos are found by browsing the albums.</p>
        )}
      </Topic>
      <Topic id="camera" title="Camera permission">
        <p>The selfie camera asks your browser for permission. If you said no, allow the camera for this site in your browser settings, or choose “Upload a photo” instead.</p>
      </Topic>
      <Topic id="nomatch" title="No match, or photos still missing">
        <p>Photos may still be uploading or being prepared, you may be turned away from the camera in them, or a photo may not have been published yet. Try a clearer selfie, search again later, and browse the albums.</p>
      </Topic>
      {s.upload_allowed && (
        <Topic id="add" title="Adding your own photos">
          <p>This link lets you add photos under <Link to="/guest/add" className="underline">Add photos</Link>. The host reviews each one before anyone sees it, and may decline it. Once approved, a photo can appear in search results like any other, and anyone in it can ask for it to be removed.</p>
        </Topic>
      )}
      <Topic id="download" title="Downloading">
        <p>
          {s.can_download
            ? 'Open a photo and choose Download, or select several in an album. Larger sets are prepared as a ZIP under Downloads. Location and camera details are removed from every file.'
            : 'The photographer has not enabled downloads on this link. Ask them if you would like copies.'}
        </p>
      </Topic>
      {(s.access.kind === 'password' || s.access.album_scoped) && (
        <Topic id="private" title="Private access">
          <p>
            Your access is limited to what the photographer shared. See <Link to="/guest/access" className="underline">Private access</Link> for the details and to leave.
          </p>
        </Topic>
      )}
      <Topic id="consent" title="Withdraw consent and delete your matches">
        {s.face_search.consent_given ? (
          <>
            <p>You can stop face matching for yourself at any time. Your list of matched photos and your consent record are deleted.</p>
            <Button variant="secondary" onClick={() => setConfirm(true)}>
              Withdraw consent
            </Button>
          </>
        ) : (
          <p>You haven’t agreed to face matching in this visit, so there is nothing to withdraw.</p>
        )}
      </Topic>
      <Topic id="leave" title="Leave this event">
        <p>Leaving ends this visit on this device and clears your favourites and matches here.</p>
        <Button variant="secondary" loading={leave.isPending} onClick={() => leave.mutate()}>
          Leave this event
        </Button>
      </Topic>
      <Topic id="removal" title="Asking for a photo to be removed">
        <p>
          Only the photographer can hide or remove a photo.
          {s.removal_available
            ? ' Open the photo in the viewer and choose “Ask the studio to remove this photo”. You can add a short reason; we don’t ask for your name or e-mail, and nothing is removed automatically - the studio decides, and can hide it from every guest straight away.'
            : ' A preview cannot send requests.'}
          {site ? (
            <>
              {' '}
              You can also reach {s.studio.name} through <a href={site} target="_blank" rel="noopener noreferrer" className="underline">their website</a>.
            </>
          ) : null}
        </p>
      </Topic>
      <Topic id="your-data" title="Ask about your data">
        <PrivacyForm />
      </Topic>
      {s.alerts_available && (
        <Topic id="alerts" title="E-mail alerts for new photos">
          <p>
            On the event home page you can leave an e-mail address to be told when more photos are added. It is optional, needs a confirmation
            e-mail, is used only for this event, and is deleted when you unsubscribe (every e-mail has a link), when the link is switched off
            or when the event closes. It is not connected to your selfie, which is never stored: to find new photos of yourself, search
            again.
          </p>
        </Topic>
      )}
      <Topic id="privacy" title="Your privacy">
        <p>This event’s photos are visible only to people with the link. Your selfie is never stored, and face data from this event is never compared with other events. The wording of the consent notice is pending legal review by the photographer’s service provider.</p>
      </Topic>
      {install.canInstall && (
        <Topic id="install" title="Add to your home screen">
          <p>You can keep this gallery on your phone like an app. Photos are never saved for offline use.</p>
          <Button variant="secondary" onClick={() => void install.install()}>
            Install
          </Button>
        </Topic>
      )}
      <ConfirmDialog
        open={confirm}
        title="Withdraw consent?"
        confirmLabel="Withdraw and delete"
        danger
        busy={withdraw.isPending}
        error={withdraw.error?.message}
        onClose={() => setConfirm(false)}
        onConfirm={() => withdraw.mutate()}
      >
        <p>Your matched photos are deleted and face matching stops for you. You can still browse everything, and agree again later.</p>
      </ConfirmDialog>
    </div>
  )
}
