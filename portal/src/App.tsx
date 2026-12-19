import { QueryClientProvider } from '@tanstack/react-query'
import { lazy, Suspense } from 'react'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router'
import { AppLayout } from './components/layout/AppLayout'
import { AuthLayout } from './components/layout/AuthLayout'
import { GuestLayout } from './components/layout/GuestLayout'
import { Spinner, ToastProvider } from './components/ui'
import { ownDomainSlug } from './features/portfolio/ownDomain'
import { queryClient, RequireAuth, RequireGuest } from './lib/session'
import { Login, Register } from './pages/Auth'
import AdminLayout from './pages/admin/AdminLayout'
import CrmLayout from './pages/crm/CrmLayout'
import EventLayout from './pages/app/EventLayout'

// Every page is its own chunk: the first screen loads only what it shows (P8-12).
const EmailChangeLink = lazy(() => import('./pages/AccountLinks').then((m) => ({ default: m.EmailChangeLink })))
const ForgotPassword = lazy(() => import('./pages/AccountLinks').then((m) => ({ default: m.ForgotPassword })))
const PrivacyConfirm = lazy(() => import('./pages/AccountLinks').then((m) => ({ default: m.PrivacyConfirm })))
const ResetPassword = lazy(() => import('./pages/AccountLinks').then((m) => ({ default: m.ResetPassword })))
const StopMessages = lazy(() => import('./pages/AccountLinks').then((m) => ({ default: m.StopMessages })))
const VerifyEmail = lazy(() => import('./pages/AccountLinks').then((m) => ({ default: m.VerifyEmail })))
const AdminSecurity = lazy(() => import('./pages/admin/AdminSecurity').then((m) => ({ default: m.AdminSecurity })))
const AdminInvoiceDetail = lazy(() => import('./pages/admin/AdminInvoiceDetail'))
const AdminOperations = lazy(() => import('./pages/admin/AdminOperations').then((m) => ({ default: m.AdminOperations })))
const AdminHome = lazy(() => import('./pages/admin/AdminPages').then((m) => ({ default: m.AdminHome })))
const AdminInvoices = lazy(() => import('./pages/admin/AdminPages').then((m) => ({ default: m.AdminInvoices })))
const AdminPlans = lazy(() => import('./pages/admin/AdminPages').then((m) => ({ default: m.AdminPlans })))
const AdminSettings = lazy(() => import('./pages/admin/AdminPages').then((m) => ({ default: m.AdminSettings })))
const AdminWebhooks = lazy(() => import('./pages/admin/AdminPages').then((m) => ({ default: m.AdminWebhooks })))
const AdminWorkspace = lazy(() => import('./pages/admin/AdminPages').then((m) => ({ default: m.AdminWorkspace })))
const AdminStorage = lazy(() => import('./pages/admin/AdminStorage').then((m) => ({ default: m.AdminStorage })))
const AdminUserDetail = lazy(() => import('./pages/admin/AdminUsers').then((m) => ({ default: m.AdminUserDetail })))
const AdminUsers = lazy(() => import('./pages/admin/AdminUsers').then((m) => ({ default: m.AdminUsers })))
const InvoicePage = lazy(() => import('./pages/app/InvoicePage'))
const EventAlbums = lazy(() => import('./pages/app/EventAlbums'))
const EventAnalytics = lazy(() => import('./pages/app/EventAnalytics'))
const EventAnalyticsReport = lazy(() => import('./pages/app/EventAnalyticsReport'))
const EventLeads = lazy(() => import('./pages/app/EventLeads'))
const EventSponsors = lazy(() => import('./pages/app/EventSponsors'))
const LeadMailConfirm = lazy(() => import('./pages/lead/LeadMail').then((m) => ({ default: m.LeadMailConfirm })))
const LeadMailWithdraw = lazy(() => import('./pages/lead/LeadMail').then((m) => ({ default: m.LeadMailWithdraw })))
const CrmDashboard = lazy(() => import('./pages/crm/CrmDashboard'))
const Leads = lazy(() => import('./pages/crm/Leads'))
const LeadDetail = lazy(() => import('./pages/crm/LeadDetail'))
const Contacts = lazy(() => import('./pages/crm/Contacts'))
const ContactDetail = lazy(() => import('./pages/crm/ContactDetail'))
const Jobs = lazy(() => import('./pages/crm/Jobs'))
const JobDetail = lazy(() => import('./pages/crm/JobDetail'))
const CrmCalendar = lazy(() => import('./pages/crm/CrmCalendar'))
const Documents = lazy(() => import('./pages/crm/Documents'))
const DocDetail = lazy(() => import('./pages/crm/DocDetail'))
const Expenses = lazy(() => import('./pages/crm/Finance').then((m) => ({ default: m.Expenses })))
const Payments = lazy(() => import('./pages/crm/Finance').then((m) => ({ default: m.Payments })))
const Assets = lazy(() => import('./pages/crm/Assets'))
const Templates = lazy(() => import('./pages/crm/Templates'))
const Reports = lazy(() => import('./pages/crm/Reports'))
const CrmSettings = lazy(() => import('./pages/crm/CrmSettings'))
const EnquiryPage = lazy(() => import('./pages/crm/EnquiryPage'))
const DocumentPage = lazy(() => import('./pages/crm/DocumentPage'))
const ReportPage = lazy(() => import('./pages/report/ReportPage'))
const EventCollections = lazy(() => import('./pages/app/EventCollections'))
const EventDesign = lazy(() => import('./pages/app/EventDesign'))
const Galleries = lazy(() => import('./pages/app/Galleries'))
const EventGuestPreview = lazy(() => import('./pages/app/EventGuestPreview'))
const EventHighlights = lazy(() => import('./pages/app/EventHighlights'))
const EventInvitation = lazy(() => import('./pages/app/EventInvitation'))
const EventReplies = lazy(() => import('./pages/app/EventReplies'))
const EventAIDelivery = lazy(() => import('./pages/app/EventAIDelivery'))
const EventPhotos = lazy(() => import('./pages/app/EventPhotos'))
const EventProofing = lazy(() => import('./pages/app/EventProofing'))
const ProofingDetail = lazy(() => import('./pages/app/ProofingDetail'))
const ProofingReview = lazy(() => import('./pages/app/ProofingReview'))
const EventRequests = lazy(() => import('./pages/app/EventRequests'))
const EventReview = lazy(() => import('./pages/app/EventReview'))
const EventTrash = lazy(() => import('./pages/app/EventTrash'))
const EventSettings = lazy(() => import('./pages/app/EventSettings'))
const EventSharing = lazy(() => import('./pages/app/EventSharing'))
const EventActivity = lazy(() => import('./pages/app/EventActivity'))
const EventOverview = lazy(() => import('./pages/app/EventOverview'))
const EventProcessing = lazy(() => import('./pages/app/EventProcessing'))
const EventTeamPage = lazy(() => import('./pages/app/EventTeam'))
const NewEvent = lazy(() => import('./pages/app/NewEvent'))
const Events = lazy(() => import('./pages/app/Events'))
const Activity = lazy(() => import('./pages/app/Activity'))
const NotificationSettings = lazy(() => import('./pages/app/Account').then((m) => ({ default: m.NotificationSettings })))
const PrivacySettings = lazy(() => import('./pages/app/Account').then((m) => ({ default: m.PrivacySettings })))
const Profile = lazy(() => import('./pages/app/Account').then((m) => ({ default: m.Profile })))
const Security = lazy(() => import('./pages/app/Account').then((m) => ({ default: m.Security })))
const SettingsLayout = lazy(() => import('./pages/app/Account').then((m) => ({ default: m.SettingsLayout })))
const WorkspacesTab = lazy(() => import('./pages/app/Account').then((m) => ({ default: m.WorkspacesTab })))
const Brand = lazy(() => import('./pages/app/Brand'))
const Portfolio = lazy(() => import('./pages/app/Portfolio'))
const PortfolioPage = lazy(() => import('./pages/PortfolioPage'))
const Help = lazy(() => import('./pages/app/Help'))
const Home = lazy(() => import('./pages/app/Home'))
const Notifications = lazy(() => import('./pages/app/Notifications'))
const Subscription = lazy(() => import('./pages/app/Subscription'))
const Team = lazy(() => import('./pages/app/Team'))
const InviteAccept = lazy(() => import('./pages/InviteAccept'))
const Onboarding = lazy(() => import('./pages/Onboarding'))
const Storage = lazy(() => import('./pages/app/Storage'))
const ComputersSettings = lazy(() => import('./pages/app/Computers').then((m) => ({ default: m.ComputersSettings })))
const GuestEnter = lazy(() => import('./pages/guest/GuestEnter'))
const GuestEnded = lazy(() => import('./pages/guest/GuestEnter').then((m) => ({ default: m.GuestEnded })))
const GuestAlertConfirm = lazy(() => import('./pages/guest/GuestAlerts').then((m) => ({ default: m.GuestAlertConfirm })))
const GuestAlertUnsubscribe = lazy(() => import('./pages/guest/GuestAlerts').then((m) => ({ default: m.GuestAlertUnsubscribe })))
const GuestFavorites = lazy(() => import('./pages/guest/GuestFavorites'))
const GuestFind = lazy(() => import('./pages/guest/GuestFind'))
const GuestAccess = lazy(() => import('./pages/guest/GuestAccess'))
const GuestAlbums = lazy(() => import('./pages/guest/GuestAlbums'))
const GuestCollections = lazy(() => import('./pages/guest/GuestCollections'))
const GuestDownloadsPage = lazy(() => import('./pages/guest/GuestDownloadsPage'))
const FavouriteList = lazy(() => import('./pages/guest/FavouriteList'))
const GuestUpload = lazy(() => import('./pages/guest/GuestUpload'))
const GuestHelp = lazy(() => import('./pages/guest/GuestHelp'))
const GuestHighlights = lazy(() => import('./pages/guest/GuestHighlights'))
const GuestHome = lazy(() => import('./pages/guest/GuestHome'))
const GuestProofing = lazy(() => import('./pages/guest/GuestProofing'))
const InvitationPage = lazy(() => import('./pages/invite/InvitationPage'))
const InviteMailConfirm = lazy(() => import('./pages/invite/MailConfirm').then((m) => ({ default: m.InviteMailConfirm })))
const InviteMailUnsubscribe = lazy(() => import('./pages/invite/MailConfirm').then((m) => ({ default: m.InviteMailUnsubscribe })))

function NotFound() {
  return (
    <div className="mx-auto max-w-md px-4 py-24 text-center">
      <h1 className="font-display text-3xl font-semibold">Page not found</h1>
      <p className="mt-2 text-muted">That address doesn’t exist.</p>
    </div>
  )
}

export function AppRoutes() {
  const own = ownDomainSlug()
  if (own) {
    // a studio's own domain: the portfolio is the whole site there
    return (
      <Suspense fallback={<div className="grid min-h-[50vh] place-items-center"><Spinner label="Loading" /></div>}>
        <Routes>
          <Route path="*" element={<PortfolioPage slug={own} />} />
        </Routes>
      </Suspense>
    )
  }
  return (
    <Suspense fallback={<div className="grid min-h-[50vh] place-items-center"><Spinner label="Loading" /></div>}>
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
      <Route path="f/:token" element={<FavouriteList />} />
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
        <Route path="add" element={<GuestUpload />} />
        <Route path="proofing" element={<GuestProofing />} />
      </Route>
    </Routes>
    </Suspense>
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
