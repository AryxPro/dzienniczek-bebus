import { useEffect, useState } from 'react'

type HealthState =
  | { kind: 'loading' }
  | { kind: 'ok' }
  | { kind: 'error'; message: string }

export default function App() {
  const [health, setHealth] = useState<HealthState>({ kind: 'loading' })

  const checkHealth = async () => {
    setHealth({ kind: 'loading' })
    try {
      const response = await fetch('/api/health', { cache: 'no-store' })
      if (!response.ok) {
        throw new Error(`HTTP ${response.status}`)
      }
      const data: unknown = await response.json()
      if (
        typeof data === 'object' &&
        data !== null &&
        'status' in data &&
        (data as { status: unknown }).status === 'ok'
      ) {
        setHealth({ kind: 'ok' })
      } else {
        setHealth({ kind: 'error', message: 'Nieoczekiwana odpowiedź z API' })
      }
    } catch (err) {
      const message =
        err instanceof Error ? err.message : 'Brak połączenia z backendem'
      setHealth({ kind: 'error', message })
    }
  }

  useEffect(() => {
    void checkHealth()
  }, [])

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
          PWA · Android
        </p>
        <h1 className="mt-2 text-[28px] leading-tight font-semibold tracking-tight">
          Dzienniczek Bebuś
        </h1>
        <p className="mt-2 text-sm leading-relaxed" style={{ color: 'var(--color-text-muted)' }}>
          Kalorie, makroskładniki, WW/WBT i pomiary glikemii.
        </p>
      </header>

      <section
        role="status"
        aria-live="polite"
        className="my-8 py-5 px-4 border-y"
        style={{
          backgroundColor: 'var(--color-surface)',
          borderColor: 'var(--color-border)',
        }}
      >
        <p
          className="text-xs font-medium uppercase tracking-[0.06em]"
          style={{ color: 'var(--color-text-muted)' }}
        >
          Stan połączenia z API
        </p>

        {health.kind === 'loading' && (
          <p className="mt-3 text-lg font-medium" style={{ color: 'var(--color-text-muted)' }}>
            Sprawdzanie połączenia…
          </p>
        )}

        {health.kind === 'ok' && (
          <div className="mt-3">
            <p className="text-xl font-semibold" style={{ color: 'var(--color-text)' }}>
              Backend działa
            </p>
            <p className="mt-1 text-sm tabular-nums" style={{ color: 'var(--color-text-muted)' }}>
              Odpowiedź z /api/health: ok
            </p>
          </div>
        )}

        {health.kind === 'error' && (
          <div className="mt-3">
            <p className="text-xl font-semibold" style={{ color: 'var(--color-low)' }}>
              Brak połączenia
            </p>
            <p className="mt-1 text-sm tabular-nums" style={{ color: 'var(--color-text-muted)' }}>
              {health.message}
            </p>
          </div>
        )}
      </section>

      <footer className="pb-2">
        <button
          type="button"
          onClick={() => void checkHealth()}
          disabled={health.kind === 'loading'}
          className="w-full min-h-12 px-5 rounded-lg text-[15px] font-medium disabled:opacity-50"
          style={{
            backgroundColor: 'var(--color-action-bg)',
            color: 'var(--color-action-text)',
          }}
        >
          Sprawdź ponownie
        </button>
      </footer>
    </main>
  )
}
