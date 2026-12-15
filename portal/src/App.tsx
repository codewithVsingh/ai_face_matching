import { QueryClientProvider } from '@tanstack/react-query'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router'
import { AppLayout } from './components/layout/AppLayout'
import { AuthLayout } from './components/layout/AuthLayout'
import { GuestLayout } from './components/layout/GuestLayout'
import { ToastProvider } from './components/ui'
import { queryClient, RequireAuth, RequireGuest } from './lib/session'
import { Login, Register } from './pages/Auth'
import EventAlbums from './pages/app/EventAlbums'
import EventLayout from './pages/app/EventLayout'
import EventPeople from './pages/app/EventPeople'
import EventPhotos from './pages/app/EventPhotos'
import EventTrash from './pages/app/EventTrash'
import EventSettings from './pages/app/EventSettings'
import EventSharing from './pages/app/EventSharing'
import Events from './pages/app/Events'
import Activity from './pages/app/Activity'
import { AccountLayout, Profile, Security } from './pages/app/Account'
import Storage from './pages/app/Storage'
import GuestEnter, { GuestEnded } from './pages/guest/GuestEnter'
import GuestFavorites from './pages/guest/GuestFavorites'
import GuestFind from './pages/guest/GuestFind'
import GuestGallery from './pages/guest/GuestGallery'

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
        <Route path="*" element={<NotFound />} />
      </Route>

      <Route
        path="app"
        element={
          <RequireAuth>
            <AppLayout />
          </RequireAuth>
        }
      >
        <Route index element={<Events />} />
        <Route path="activity" element={<Activity />} />
        <Route path="account" element={<AccountLayout />}>
          <Route index element={<Profile />} />
          <Route path="security" element={<Security />} />
        </Route>
        <Route path="storage" element={<Storage />} />
        <Route path="events/:eventId" element={<EventLayout />}>
          <Route index element={<EventPhotos />} />
          <Route path="albums" element={<EventAlbums />} />
          <Route path="people" element={<EventPeople />} />
          <Route path="sharing" element={<EventSharing />} />
          <Route path="trash" element={<EventTrash />} />
          <Route path="settings" element={<EventSettings />} />
        </Route>
        <Route path="*" element={<Navigate to="/app" replace />} />
      </Route>

      {/* guests: /g/<secret> is what QR codes and shared links open */}
      <Route path="g/:token" element={<GuestEnter />} />
      <Route path="guest/ended" element={<GuestEnded />} />
      <Route
        path="guest"
        element={
          <RequireGuest>
            <GuestLayout />
          </RequireGuest>
        }
      >
        <Route index element={<GuestGallery />} />
        <Route path="find" element={<GuestFind />} />
        <Route path="favorites" element={<GuestFavorites />} />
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
