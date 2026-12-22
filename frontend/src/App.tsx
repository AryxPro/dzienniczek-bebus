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
    <main className="min-h-dvh flex items-center justify-center px-4 py-8">
      <section className="w-full max-w-sm rounded-2xl bg-white p-6 shadow-sm ring-1 ring-slate-200">
        <header className="mb-6">
          <p className="text-xs font-medium uppercase tracking-wide text-teal-700">
            PWA · Android
          </p>
          <h1 className="mt-1 text-2xl font-bold tracking-tight text-slate-900">
            Dzienniczek Bebuś
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Kalorie, makroskładniki, WW/WBT i pomiary glikemii.
          </p>
        </header>

        <div
          role="status"
          aria-live="polite"
          className="rounded-xl bg-slate-50 p-4 ring-1 ring-slate-200"
        >
          <p className="text-xs font-medium text-slate-500">Stan backendu</p>

          {health.kind === 'loading' && (
            <p className="mt-2 flex items-center gap-2 text-base font-semibold text-slate-700">
              <span className="inline-block h-2.5 w-2.5 animate-pulse rounded-full bg-amber-400" />
              Sprawdzanie połączenia…
            </p>
          )}

          {health.kind === 'ok' && (
            <p className="mt-2 flex items-center gap-2 text-base font-semibold text-emerald-700">
              <span className="inline-block h-2.5 w-2.5 rounded-full bg-emerald-500" />
              Backend działa
            </p>
          )}

          {health.kind === 'error' && (
            <div className="mt-2">
              <p className="flex items-center gap-2 text-base font-semibold text-rose-700">
                <span className="inline-block h-2.5 w-2.5 rounded-full bg-rose-500" />
                Brak połączenia
              </p>
              <p className="mt-1 text-xs text-slate-600">{health.message}</p>
            </div>
          )}
        </div>

        <button
          type="button"
          onClick={() => void checkHealth()}
          className="mt-5 w-full rounded-xl bg-teal-700 px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-teal-800 active:scale-[0.99] disabled:opacity-60"
          disabled={health.kind === 'loading'}
        >
          Sprawdź ponownie
        </button>
      </section>
    </main>
  )
}
