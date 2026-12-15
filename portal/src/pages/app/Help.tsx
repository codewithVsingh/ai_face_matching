import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router'
import { accountSettings } from '../../api/photographer'
import { Alert, Card, PageHeader, SectionHeading, Skeleton } from '../../components/ui'

const FAQ = [
  {
    q: 'How do I share an event with guests?',
    a: 'Open the event, go to Sharing and create a share link or QR code. Guests open it on their phone; they do not need an account.',
  },
  {
    q: 'How does face matching work, and is it private?',
    a: 'It is off until you turn it on for an event. A guest takes a selfie that is used for one search and is never stored. Faces are only compared inside that event.',
  },
  {
    q: 'How do I add someone to my team?',
    a: 'Owners and admins open Team, choose Invite member and copy the invitation link. No e-mail is sent: you send the link yourself, and it works once.',
  },
  {
    q: 'What can each role do?',
    a: 'The Team page lists every role and what it may do. Collaborators and event organisers open only the events they are assigned to; owners and admins assign them on the event’s Team & Clients page.',
  },
  {
    q: 'Can I run more than one studio?',
    a: 'Yes. Use the workspace switcher at the top of the sidebar to create or switch workspaces. Each has its own events, team, storage and brand.',
  },
  {
    q: 'Where are my deleted photos?',
    a: 'Photos go to the event’s Trash first. Owners can restore them, or delete them permanently.',
  },
]

export default function Help() {
  const support = useQuery({ queryKey: ['support'], queryFn: accountSettings.support })
  return (
    <>
      <PageHeader title="Help & Support" subtitle="Short guides, and an honest account of how to reach us." />
      <div className="page-grid">
        <Card className="faq">
          <SectionHeading icon="help" title="Common questions" />
          {FAQ.map((f) => (
            <details key={f.q}>
              <summary>{f.q}</summary>
              <p>{f.a}</p>
            </details>
          ))}
        </Card>
        <div className="space-y-6">
          <Card>
            <SectionHeading icon="mail" title="Contact support" />
            {support.isPending && <Skeleton lines={2} />}
            {support.data?.configured && (
              <p className="text-[15px]">
                Write to <a className="text-brand-700 underline" href={`mailto:${support.data.email}`}>{support.data.email}</a>. Tell us which workspace and event
                you were in and what you expected.
              </p>
            )}
            {support.data && !support.data.configured && <Alert tone="neutral">{support.data.message}</Alert>}
            {support.error && <Alert>Support details could not be loaded.</Alert>}
          </Card>
          <Card>
            <SectionHeading icon="lock" title="Privacy" />
            <p className="text-[15px] text-muted">
              How personal data is handled is described under <Link to="/app/settings/privacy" className="text-brand-700 underline">Settings → Privacy</Link>.
            </p>
          </Card>
        </div>
      </div>
    </>
  )
}
