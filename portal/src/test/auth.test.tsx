import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { Route, Routes } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { Login, Register } from '../pages/Auth'
import { mockFetch, renderApp } from './utils'

afterEach(() => vi.unstubAllGlobals())

const me = { id: 'u', email: 'a@b.co', display_name: 'A', memberships: [] }
const routes = (
  <Routes>
    <Route path="/login" element={<Login />} />
    <Route path="/register" element={<Register />} />
    <Route path="/app" element={<p>DASHBOARD</p>} />
  </Routes>
)

describe('Login', () => {
  it('shows the server message for bad credentials and stays on the page', async () => {
    mockFetch({
      'GET /api/auth/me': { status: 401, body: { detail: 'Not authenticated' } },
      'POST /api/auth/login': { status: 401, body: { detail: 'Invalid e-mail or password' } },
    })
    renderApp(routes, '/login')
    await userEvent.type(await screen.findByLabelText('Email'), 'a@b.co')
    await userEvent.type(screen.getByLabelText('Password'), 'wrong-password')
    await userEvent.click(screen.getByRole('button', { name: /sign in/i }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Invalid e-mail or password')
  })

  it('goes to the dashboard after a successful sign in', async () => {
    mockFetch({
      'GET /api/auth/me': { status: 401, body: { detail: 'Not authenticated' } },
      'POST /api/auth/login': { body: me },
    })
    renderApp(routes, '/login')
    await userEvent.type(await screen.findByLabelText('Email'), 'a@b.co')
    await userEvent.type(screen.getByLabelText('Password'), 'correct horse battery')
    await userEvent.click(screen.getByRole('button', { name: /sign in/i }))
    expect(await screen.findByText('DASHBOARD')).toBeInTheDocument()
  })

  it('explains throttling', async () => {
    mockFetch({
      'GET /api/auth/me': { status: 401, body: { detail: 'Not authenticated' } },
      'POST /api/auth/login': { status: 429, body: { detail: 'Too many attempts. Try again later.' } },
    })
    renderApp(routes, '/login')
    await userEvent.type(await screen.findByLabelText('Email'), 'a@b.co')
    await userEvent.type(screen.getByLabelText('Password'), 'whatever-password')
    await userEvent.click(screen.getByRole('button', { name: /sign in/i }))
    expect(await screen.findByRole('alert')).toHaveTextContent(/wait a few minutes/i)
  })
})

describe('Register', () => {
  it('blocks passwords shorter than 10 characters before calling the server', async () => {
    const m = mockFetch({ 'GET /api/auth/me': { status: 401, body: { detail: 'x' } } })
    renderApp(routes, '/register')
    await userEvent.type(await screen.findByLabelText('Your name'), 'Asha')
    await userEvent.type(screen.getByLabelText('Email'), 'asha@example.com')
    await userEvent.type(screen.getByLabelText('Password'), 'short')
    expect(screen.getByRole('button', { name: /create account/i })).toBeDisabled()
    expect(screen.getByText('Use at least 10 characters.')).toBeInTheDocument()
    expect(m.calls.some((c) => c.key === 'POST /api/auth/register')).toBe(false)
  })
})
