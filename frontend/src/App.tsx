import { FormEvent, useEffect, useState } from 'react'

interface UserInfo {
  id: number
  username: string
  display_name: string | null
  is_admin: boolean
  has_health_flag: boolean
}

type ViewState =
  | { kind: 'loading' }
  | { kind: 'setup' }
  | { kind: 'login' }
  | { kind: 'authenticated'; user: UserInfo }

function getCookie(name: string): string | null {
  const prefix = `${name}=`
  const parts = document.cookie.split(';')
  for (const part of parts) {
    const trimmed = part.trim()
    if (trimmed.startsWith(prefix)) {
      return decodeURIComponent(trimmed.slice(prefix.length))
    }
  }
  return null
}

export default function App() {
  const [view, setView] = useState<ViewState>({ kind: 'loading' })
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [setupToken, setSetupToken] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)

  const loadSession = async () => {
    setView({ kind: 'loading' })
    setError(null)
    try {
      const meRes = await fetch('/api/auth/me', { cache: 'no-store' })
      if (meRes.ok) {
        const user = (await meRes.json()) as UserInfo
        setView({ kind: 'authenticated', user })
        return
      }
      const setupRes = await fetch('/api/auth/setup-status', { cache: 'no-store' })
      if (setupRes.ok) {
        const data = (await setupRes.json()) as { needs_setup: boolean }
        setView(data.needs_setup ? { kind: 'setup' } : { kind: 'login' })
        return
      }
      setView({ kind: 'login' })
    } catch {
      setError('Brak połączenia z serwerem.')
      setView({ kind: 'login' })
    }
  }

  useEffect(() => {
    void loadSession()
  }, [])

  const handleLogin = async (e: FormEvent) => {
    e.preventDefault()
    setError(null)
    setSubmitting(true)
    try {
      const res = await fetch('/api/auth/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ username, password }),
      })
      if (!res.ok) {
        const body = (await res.json().catch(() => null)) as { detail?: string } | null
        setError(body?.detail ?? 'Nie udało się zalogować.')
        return
      }
      const user = (await res.json()) as UserInfo
      setPassword('')
      setView({ kind: 'authenticated', user })
    } catch {
      setError('Błąd połączenia z serwerem.')
    } finally {
      setSubmitting(false)
    }
  }

  const handleSetup = async (e: FormEvent) => {
    e.preventDefault()
    setError(null)
    setSubmitting(true)
    try {
      const res = await fetch('/api/auth/setup', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ setup_token: setupToken, password }),
      })
      if (!res.ok) {
        const body = (await res.json().catch(() => null)) as { detail?: string } | null
        setError(body?.detail ?? 'Nie udało się skonfigurować konta.')
        return
      }
      setSetupToken('')
      setPassword('')
      setUsername('Bebus')
      setView({ kind: 'login' })
    } catch {
      setError('Błąd połączenia z serwerem.')
    } finally {
      setSubmitting(false)
    }
  }

  const handleLogout = async () => {
    setError(null)
    setSubmitting(true)
    try {
      const csrf = getCookie('bebus_csrf') ?? ''
      await fetch('/api/auth/logout', {
        method: 'POST',
        headers: { 'X-CSRF-Token': csrf },
      })
      setView({ kind: 'login' })
    } catch {
      setError('Błąd podczas wylogowywania.')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <main
      className="min-h-dvh flex flex-col justify-between px-5 py-8 max-w-md mx-auto"
      style={{ backgroundColor: 'var(--color-bg)', color: 'var(--color-text)' }}
    >
      <header className="pt-2 pb-6 border-b" style={{ borderColor: 'var(--color-border)' }}>
        <p
          className="text-xs font-medium uppercase tracking-[0.08em]"
          style={{ color: 'var(--color-text-muted)' }}
        >
          Dzienniczek Bebuś
        </p>
        <h1 className="mt-2 text-[28px] leading-tight font-semibold tracking-tight">
          {view.kind === 'setup'
            ? 'Konfiguracja administratora'
            : view.kind === 'authenticated'
              ? 'Sesja aktywna'
              : 'Logowanie'}
        </h1>
      </header>

      <section className="my-8 flex-1 flex flex-col justify-center">
        {view.kind === 'loading' && (
          <p className="text-base" style={{ color: 'var(--color-text-muted)' }}>
            Sprawdzanie sesji…
          </p>
        )}

        {view.kind === 'authenticated' && (
          <div
            className="py-5 px-4 border-y"
            style={{
              backgroundColor: 'var(--color-surface)',
              borderColor: 'var(--color-border)',
            }}
          >
            <p className="text-xs uppercase tracking-[0.06em]" style={{ color: 'var(--color-text-muted)' }}>
              Zalogowano jako
            </p>
            <p className="mt-2 text-xl font-semibold">
              {view.user.display_name ?? view.user.username}
            </p>
            <p className="mt-1 text-sm" style={{ color: 'var(--color-text-muted)' }}>
              {view.user.is_admin ? 'Administrator' : 'Użytkownik'}
            </p>

            <button
              type="button"
              onClick={() => void handleLogout()}
              disabled={submitting}
              className="mt-6 w-full min-h-12 px-5 rounded-lg text-[15px] font-medium disabled:opacity-50"
              style={{
                backgroundColor: 'var(--color-action-bg)',
                color: 'var(--color-action-text)',
              }}
            >
              Wyloguj
            </button>
          </div>
        )}

        {view.kind === 'login' && (
          <form onSubmit={(e) => void handleLogin(e)} className="space-y-4">
            <div>
              <label
                htmlFor="login-username"
                className="block text-sm font-medium mb-1.5"
                style={{ color: 'var(--color-text-muted)' }}
              >
                Login
              </label>
              <input
                id="login-username"
                type="text"
                autoComplete="username"
                required
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                className="w-full min-h-12 px-3.5 rounded-lg border text-base"
                style={{
                  backgroundColor: 'var(--color-surface)',
                  borderColor: 'var(--color-border)',
                  color: 'var(--color-text)',
                }}
              />
            </div>

            <div>
              <label
                htmlFor="login-password"
                className="block text-sm font-medium mb-1.5"
                style={{ color: 'var(--color-text-muted)' }}
              >
                Hasło
              </label>
              <input
                id="login-password"
                type="password"
                autoComplete="current-password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="w-full min-h-12 px-3.5 rounded-lg border text-base"
                style={{
                  backgroundColor: 'var(--color-surface)',
                  borderColor: 'var(--color-border)',
                  color: 'var(--color-text)',
                }}
              />
            </div>

            {error && (
              <p role="alert" className="text-sm font-medium" style={{ color: 'var(--color-low)' }}>
                {error}
              </p>
            )}

            <button
              type="submit"
              disabled={submitting}
              className="w-full min-h-12 px-5 rounded-lg text-[15px] font-medium disabled:opacity-50"
              style={{
                backgroundColor: 'var(--color-action-bg)',
                color: 'var(--color-action-text)',
              }}
            >
              {submitting ? 'Logowanie…' : 'Zaloguj'}
            </button>
          </form>
        )}

        {view.kind === 'setup' && (
          <form onSubmit={(e) => void handleSetup(e)} className="space-y-4">
            <p className="text-sm leading-relaxed" style={{ color: 'var(--color-text-muted)' }}>
              Jednorazowa konfiguracja pierwszego konta administratora (Bebus).
            </p>

            <div>
              <label
                htmlFor="setup-token"
                className="block text-sm font-medium mb-1.5"
                style={{ color: 'var(--color-text-muted)' }}
              >
                Token konfiguracji (SETUP_TOKEN)
              </label>
              <input
                id="setup-token"
                type="password"
                required
                value={setupToken}
                onChange={(e) => setSetupToken(e.target.value)}
                className="w-full min-h-12 px-3.5 rounded-lg border text-base"
                style={{
                  backgroundColor: 'var(--color-surface)',
                  borderColor: 'var(--color-border)',
                  color: 'var(--color-text)',
                }}
              />
            </div>

            <div>
              <label
                htmlFor="setup-password"
                className="block text-sm font-medium mb-1.5"
                style={{ color: 'var(--color-text-muted)' }}
              >
                Hasło administratora (min. 10 znaków)
              </label>
              <input
                id="setup-password"
                type="password"
                autoComplete="new-password"
                minLength={10}
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="w-full min-h-12 px-3.5 rounded-lg border text-base"
                style={{
                  backgroundColor: 'var(--color-surface)',
                  borderColor: 'var(--color-border)',
                  color: 'var(--color-text)',
                }}
              />
            </div>

            {error && (
              <p role="alert" className="text-sm font-medium" style={{ color: 'var(--color-low)' }}>
                {error}
              </p>
            )}

            <button
              type="submit"
              disabled={submitting}
              className="w-full min-h-12 px-5 rounded-lg text-[15px] font-medium disabled:opacity-50"
              style={{
                backgroundColor: 'var(--color-action-bg)',
                color: 'var(--color-action-text)',
              }}
            >
              {submitting ? 'Zapisywanie…' : 'Utwórz konto Bebus'}
            </button>
          </form>
        )}
      </section>

      <footer className="pt-4 border-t text-xs" style={{ borderColor: 'var(--color-border)', color: 'var(--color-text-muted)' }}>
        Sesja zabezpieczona ciasteczkiem HttpOnly
      </footer>
    </main>
  )
}
