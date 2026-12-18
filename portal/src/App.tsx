import { QueryClientProvider } from '@tanstack/react-query'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router'
import { AppLayout } from './components/layout/AppLayout'
import { AuthLayout } from './components/layout/AuthLayout'
import { GuestLayout } from './components/layout/GuestLayout'
import { ToastProvider } from './components/ui'
import { queryClient, RequireAuth, RequireGuest } from './lib/session'
import { Login, Register } from './pages/Auth'
import { EmailChangeLink, ForgotPassword, PrivacyConfirm, ResetPassword, StopMessages, VerifyEmail } from './pages/AccountLinks'
import { AdminSecurity } from './pages/admin/AdminSecurity'
import AdminInvoiceDetail from './pages/admin/AdminInvoiceDetail'
import AdminLayout from './pages/admin/AdminLayout'
import { AdminOperations } from './pages/admin/AdminOperations'
import { AdminHome, AdminInvoices, AdminPlans, AdminSettings, AdminWebhooks, AdminWorkspace } from './pages/admin/AdminPages'
import { AdminStorage } from './pages/admin/AdminStorage'
import { AdminUserDetail, AdminUsers } from './pages/admin/AdminUsers'
import InvoicePage from './pages/app/InvoicePage'
import EventAlbums from './pages/app/EventAlbums'
import EventAnalytics from './pages/app/EventAnalytics'
import EventAnalyticsReport from './pages/app/EventAnalyticsReport'
import EventLeads from './pages/app/EventLeads'
import EventSponsors from './pages/app/EventSponsors'
import { LeadMailConfirm, LeadMailWithdraw } from './pages/lead/LeadMail'
import CrmLayout from './pages/crm/CrmLayout'
import CrmDashboard from './pages/crm/CrmDashboard'
import Leads from './pages/crm/Leads'
import LeadDetail from './pages/crm/LeadDetail'
import Contacts from './pages/crm/Contacts'
import ContactDetail from './pages/crm/ContactDetail'
import Jobs from './pages/crm/Jobs'
import JobDetail from './pages/crm/JobDetail'
import CrmCalendar from './pages/crm/CrmCalendar'
import Documents from './pages/crm/Documents'
import DocDetail from './pages/crm/DocDetail'
import { Expenses, Payments } from './pages/crm/Finance'
import Assets from './pages/crm/Assets'
import Templates from './pages/crm/Templates'
import Reports from './pages/crm/Reports'
import CrmSettings from './pages/crm/CrmSettings'
import EnquiryPage from './pages/crm/EnquiryPage'
import DocumentPage from './pages/crm/DocumentPage'
import ReportPage from './pages/report/ReportPage'
import EventCollections from './pages/app/EventCollections'
import EventDesign from './pages/app/EventDesign'
import Galleries from './pages/app/Galleries'
import EventGuestPreview from './pages/app/EventGuestPreview'
import EventHighlights from './pages/app/EventHighlights'
import EventInvitation from './pages/app/EventInvitation'
import EventReplies from './pages/app/EventReplies'
import EventLayout from './pages/app/EventLayout'
import EventAIDelivery from './pages/app/EventAIDelivery'
import EventPhotos from './pages/app/EventPhotos'
import EventProofing from './pages/app/EventProofing'
import ProofingDetail from './pages/app/ProofingDetail'
import ProofingReview from './pages/app/ProofingReview'
import EventRequests from './pages/app/EventRequests'
import EventReview from './pages/app/EventReview'
import EventTrash from './pages/app/EventTrash'
import EventSettings from './pages/app/EventSettings'
import EventSharing from './pages/app/EventSharing'
import EventActivity from './pages/app/EventActivity'
import EventOverview from './pages/app/EventOverview'
import EventProcessing from './pages/app/EventProcessing'
import EventTeamPage from './pages/app/EventTeam'
import NewEvent from './pages/app/NewEvent'
import Events from './pages/app/Events'
import Activity from './pages/app/Activity'
import { NotificationSettings, PrivacySettings, Profile, Security, SettingsLayout, WorkspacesTab } from './pages/app/Account'
import Brand from './pages/app/Brand'
import Portfolio from './pages/app/Portfolio'
import PortfolioPage from './pages/PortfolioPage'
import Help from './pages/app/Help'
import Home from './pages/app/Home'
import Notifications from './pages/app/Notifications'
import Subscription from './pages/app/Subscription'
import Team from './pages/app/Team'
import InviteAccept from './pages/InviteAccept'
import Onboarding from './pages/Onboarding'
import Storage from './pages/app/Storage'
import { ComputersSettings } from './pages/app/Computers'
import GuestEnter, { GuestEnded } from './pages/guest/GuestEnter'
import { GuestAlertConfirm, GuestAlertUnsubscribe } from './pages/guest/GuestAlerts'
import GuestFavorites from './pages/guest/GuestFavorites'
import GuestFind from './pages/guest/GuestFind'
import GuestAccess from './pages/guest/GuestAccess'
import GuestAlbums from './pages/guest/GuestAlbums'
import GuestCollections from './pages/guest/GuestCollections'
import GuestDownloadsPage from './pages/guest/GuestDownloadsPage'
import GuestHelp from './pages/guest/GuestHelp'
import GuestHighlights from './pages/guest/GuestHighlights'
import GuestHome from './pages/guest/GuestHome'
import GuestProofing from './pages/guest/GuestProofing'
import InvitationPage from './pages/invite/InvitationPage'
import { InviteMailConfirm, InviteMailUnsubscribe } from './pages/invite/MailConfirm'

function NotFound() {
  return (
    <div className="mx-auto max-w-md px-4 py-24 text-center">
      <h1 className="font-display text-3xl font-semibold">Page not found</h1>
      <p className="mt-2 text-muted">That address doesn’t exist.</p>
    </div>
  )
}

export function AppRoutes() {
  return (
    <Routes>
      {/* the portal has no marketing page: the bare address goes to the dashboard, and RequireAuth sends signed-out visitors to /login */}
      <Route index element={<Navigate to="/app" replace />} />
      <Route element={<AuthLayout />}>
        <Route path="login" element={<Login />} />
        <Route path="register" element={<Register />} />
        <Route path="forgot-password" element={<ForgotPassword />} />
        <Route path="reset-password" element={<ResetPassword />} />
        <Route path="verify-email" element={<VerifyEmail />} />
        <Route path="confirm-email" element={<EmailChangeLink action="confirm" />} />
        <Route path="cancel-email-change" element={<EmailChangeLink action="cancel" />} />
        <Route path="undo-email-change" element={<EmailChangeLink action="undo" />} />
        <Route path="invite/:token" element={<InviteAccept />} />
        <Route path="*" element={<NotFound />} />
      </Route>
      <Route
        path="welcome"
        element={
          <RequireAuth>
            <Onboarding />
          </RequireAuth>
        }
      />

      {/* the platform operator's console: its own layout, and the same 'not found' page for everyone who is not an administrator */}
      <Route
        path="admin"
        element={
          <RequireAuth>
            <AdminLayout />
          </RequireAuth>
        }
      >
        <Route index element={<AdminHome />} />
        <Route path="workspaces" element={<Navigate to="/admin" replace />} />
        <Route path="workspaces/:orgId" element={<AdminWorkspace />} />
        <Route path="users" element={<AdminUsers />} />
        <Route path="users/:userId" element={<AdminUserDetail />} />
        <Route path="storage" element={<AdminStorage />} />
        <Route path="operations" element={<AdminOperations />} />
        <Route path="plans" element={<AdminPlans />} />
        <Route path="invoices" element={<AdminInvoices />} />
        <Route path="invoices/:invoiceId" element={<AdminInvoiceDetail />} />
        <Route path="settings" element={<AdminSettings />} />
        <Route path="security" element={<AdminSecurity />} />
        <Route path="webhooks" element={<AdminWebhooks />} />
      </Route>

      <Route
        path="app"
        element={
          <RequireAuth>
            <AppLayout />
          </RequireAuth>
        }
      >
        <Route index element={<Home />} />
        <Route path="events" element={<Events />} />
        <Route path="galleries" element={<Galleries />} />
        <Route path="events/new" element={<NewEvent />} />
        <Route path="team" element={<Team />} />
        <Route path="brand" element={<Brand />} />
        <Route path="portfolio" element={<Portfolio />} />
        <Route path="subscription" element={<Subscription />} />
        <Route path="subscription/invoices/:invoiceId" element={<InvoicePage />} />
        <Route path="help" element={<Help />} />
        <Route path="notifications" element={<Notifications />} />
        <Route path="activity" element={<Activity />} />
        <Route path="settings" element={<SettingsLayout />}>
          <Route index element={<Profile />} />
          <Route path="security" element={<Security />} />
          <Route path="notifications" element={<NotificationSettings />} />
          <Route path="workspaces" element={<WorkspacesTab />} />
          <Route path="computers" element={<ComputersSettings />} />
          <Route path="privacy" element={<PrivacySettings />} />
        </Route>
        <Route path="account/*" element={<Navigate to="/app/settings" replace />} />
        <Route path="storage" element={<Storage />} />
        <Route path="events/:eventId" element={<EventLayout />}>
          <Route index element={<EventOverview />} />
          <Route path="photos" element={<EventPhotos />} />
          <Route path="processing" element={<EventProcessing />} />
          <Route path="team" element={<EventTeamPage />} />
          <Route path="activity" element={<EventActivity />} />
          <Route path="albums" element={<EventAlbums />} />
          <Route path="collections" element={<EventCollections />} />
          <Route path="design" element={<EventDesign />} />
          <Route path="people" element={<EventAIDelivery />} />
          <Route path="invitation" element={<EventInvitation />} />
          <Route path="invitation/replies" element={<EventReplies />} />
          <Route path="sharing" element={<EventSharing />} />
          <Route path="analytics" element={<EventAnalytics />} />
          <Route path="analytics/report" element={<EventAnalyticsReport />} />
          <Route path="sponsors" element={<EventSponsors />} />
          <Route path="leads" element={<EventLeads />} />
          <Route path="proofing" element={<EventProofing />} />
          <Route path="proofing/:proofingId" element={<ProofingDetail />} />
          <Route path="proofing/:proofingId/review" element={<ProofingReview />} />
          <Route path="highlights" element={<EventHighlights />} />
          <Route path="preview" element={<EventGuestPreview />} />
          <Route path="requests" element={<EventRequests />} />
          <Route path="review" element={<EventReview />} />
          <Route path="trash" element={<EventTrash />} />
          <Route path="settings" element={<EventSettings />} />
        </Route>
        <Route path="crm" element={<CrmLayout />}>
          <Route index element={<CrmDashboard />} />
          <Route path="leads" element={<Leads />} />
          <Route path="leads/:id" element={<LeadDetail />} />
          <Route path="contacts" element={<Contacts />} />
          <Route path="contacts/:id" element={<ContactDetail />} />
          <Route path="jobs" element={<Jobs />} />
          <Route path="jobs/:id" element={<JobDetail />} />
          <Route path="calendar" element={<CrmCalendar />} />
          <Route path="quotes" element={<Documents kind="quote" />} />
          <Route path="contracts" element={<Documents kind="contract" />} />
          <Route path="invoices" element={<Documents kind="invoice" />} />
          <Route path="docs/:id" element={<DocDetail />} />
          <Route path="payments" element={<Payments />} />
          <Route path="expenses" element={<Expenses />} />
          <Route path="assets" element={<Assets />} />
          <Route path="templates" element={<Templates />} />
          <Route path="reports" element={<Reports />} />
          <Route path="settings" element={<CrmSettings />} />
        </Route>
        <Route path="*" element={<Navigate to="/app" replace />} />
      </Route>

      {/* a studio's enquiry form and the private link to a quotation, contract or invoice (the link is the credential) */}
      <Route path="enquire/:token" element={<EnquiryPage />} />
      {/* a studio's public portfolio: the address is the page, nothing else is needed to open it */}
      <Route path="p/:slug" element={<PortfolioPage />} />
      <Route path="d/:token" element={<DocumentPage />} />

      {/* a host's read-only engagement report, and the links in lead-consent e-mails (buttons, never automatic) */}
      <Route path="r/:token" element={<ReportPage />} />
      <Route path="l/mail/confirm" element={<LeadMailConfirm />} />
      <Route path="l/mail/withdraw" element={<LeadMailWithdraw />} />

      {/* invitations: /i/<secret> is the invitation link; the mail links are fixed paths that outrank it */}
      <Route path="i/mail/confirm" element={<InviteMailConfirm />} />
      <Route path="i/mail/unsubscribe" element={<InviteMailUnsubscribe />} />
      <Route path="i/:token" element={<InvitationPage />} />

      {/* guests: /g/<secret> is what QR codes and shared links open */}
      <Route path="g/:token" element={<GuestEnter />} />
      <Route path="g/r/:token" element={<GuestEnter mode="return" />} />
      <Route path="g/alerts/confirm" element={<GuestAlertConfirm />} />
      <Route path="g/alerts/unsubscribe" element={<GuestAlertUnsubscribe />} />
      <Route path="guest/ended" element={<GuestEnded />} />
      <Route path="privacy-request" element={<PrivacyConfirm />} />
      <Route path="stop-messages" element={<StopMessages />} />
      <Route
        path="guest"
        element={
          <RequireGuest>
            <GuestLayout />
          </RequireGuest>
        }
      >
        <Route index element={<GuestHome />} />
        <Route path="albums" element={<GuestAlbums />} />
        <Route path="albums/:albumId" element={<GuestAlbums />} />
        <Route path="highlights" element={<GuestHighlights />} />
        <Route path="collections" element={<GuestCollections />} />
        <Route path="collections/:collectionId" element={<GuestCollections />} />
        <Route path="downloads" element={<GuestDownloadsPage />} />
        <Route path="access" element={<GuestAccess />} />
        <Route path="help" element={<GuestHelp />} />
        <Route path="find" element={<GuestFind />} />
        <Route path="favorites" element={<GuestFavorites />} />
        <Route path="proofing" element={<GuestProofing />} />
      </Route>
    </Routes>
  )
}

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <ToastProvider>
        <BrowserRouter>
          <AppRoutes />
        </BrowserRouter>
      </ToastProvider>
    </QueryClientProvider>
  )
}
