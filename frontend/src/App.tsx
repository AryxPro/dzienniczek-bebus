import { Dispatch, FormEvent, SetStateAction, useCallback, useEffect, useState } from 'react'
import MealComposer from './MealComposer'
import { setHasUnsavedForm } from './serviceWorkerUpdates'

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

const MEAL_KINDS = [
  ['sniadanie', 'Śniadanie'],
  ['drugie_sniadanie', 'Drugie śniadanie'],
  ['obiad', 'Obiad'],
  ['podwieczorek', 'Podwieczorek'],
  ['kolacja', 'Kolacja'],
  ['przekaska', 'Przekąska'],
] as const

interface Ingredient {
  id: number
  name: string
  grams: string
  calories_per_100g: string
  protein_per_100g: string
  fat_per_100g: string
  carbohydrates_per_100g: string
  mass_source: 'user' | 'user_portion_split' | 'ai_estimate'
  nutrition_source: 'user' | 'label' | 'product_data' | 'ai_estimate'
  mass_confidence_percent: number
  nutrition_confidence_percent: number
  mass_uncertain: boolean
  nutrition_uncertain: boolean
  mass_uncertainty_note: string | null
  nutrition_uncertainty_note: string | null
  label_basis: string | null
  calories: string
  protein: string
  fat: string
  carbohydrates: string
  ww: string
  wbt: string
}

interface Meal {
  id: number
  name: string
  kind: (typeof MEAL_KINDS)[number][0]
  meal_date: string
  meal_time: string
  ingredients: Ingredient[]
  totals: Nutrition
}

interface Nutrition {
  calories: string
  protein: string
  fat: string
  carbohydrates: string
  ww: string
  wbt: string
}

interface DayData {
  date: string
  meals: Meal[]
  totals: Nutrition
}

interface IngredientDraft {
  name: string
  grams: string
  calories_per_100g: string
  protein_per_100g: string
  fat_per_100g: string
  carbohydrates_per_100g: string
}

interface MealDraft {
  name: string
  kind: Meal['kind']
  meal_date: string
  meal_time: string
  ingredients: IngredientDraft[]
  consumed_fraction?: number
}

const emptyIngredient = (): IngredientDraft => ({
  name: '',
  grams: '',
  calories_per_100g: '',
  protein_per_100g: '',
  fat_per_100g: '',
  carbohydrates_per_100g: '',
})

function getCookie(name: string): string | null {
  const prefix = `${name}=`
  for (const part of document.cookie.split(';')) {
    const trimmed = part.trim()
    if (trimmed.startsWith(prefix)) return decodeURIComponent(trimmed.slice(prefix.length))
  }
  return null
}

function localDate(date = new Date()): string {
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`
}

function formatDate(date: string): string {
  return new Intl.DateTimeFormat('pl-PL', {
    weekday: 'long',
    day: 'numeric',
    month: 'long',
    year: 'numeric',
  }).format(new Date(`${date}T12:00:00`))
}

function formatValue(value: string | number, maximumFractionDigits = 1): string {
  const numeric = Number(value)
  if (!Number.isFinite(numeric)) return '0'
  return new Intl.NumberFormat('pl-PL', { maximumFractionDigits }).format(numeric)
}

function mealKindLabel(kind: Meal['kind']): string {
  return MEAL_KINDS.find(([value]) => value === kind)?.[1] ?? kind
}

async function readError(response: Response): Promise<string> {
  const body = (await response.json().catch(() => null)) as { detail?: string } | null
  return body?.detail ?? 'Wystąpił błąd. Spróbuj ponownie.'
}

function nutritionLine(values: Nutrition): string {
  return `${formatValue(values.calories)} kcal · B ${formatValue(values.protein)} g · T ${formatValue(values.fat)} g · W ${formatValue(values.carbohydrates)} g · WW ${formatValue(values.ww)} · WBT ${formatValue(values.wbt)}`
}

export default function App() {
  const [view, setView] = useState<ViewState>({ kind: 'loading' })
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [setupToken, setSetupToken] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)
  const [day, setDay] = useState<DayData | null>(null)
  const [selectedDate, setSelectedDate] = useState(localDate())
  const [form, setForm] = useState<MealDraft | null>(null)
  const [editingId, setEditingId] = useState<number | null>(null)
  const [composerOpen, setComposerOpen] = useState(false)
  const [activeTab, setActiveTab] = useState<'today' | 'calendar'>('today')
  const [calendarMonth, setCalendarMonth] = useState(localDate().slice(0, 7))
  const [entryDates, setEntryDates] = useState<string[]>([])
  const [consumedPercent, setConsumedPercent] = useState(100)
  const [consumedGrams, setConsumedGrams] = useState('')
  const [originalMealGrams, setOriginalMealGrams] = useState(0)
  const [beforePhoto, setBeforePhoto] = useState<File | null>(null)
  const [afterPhoto, setAfterPhoto] = useState<File | null>(null)
  const [comparisonConfidence, setComparisonConfidence] = useState<number | null>(null)
  const [comparisonNote, setComparisonNote] = useState<string | null>(null)
  const [comparingPhotos, setComparingPhotos] = useState(false)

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

  const loadDay = useCallback(async (date?: string) => {
    setError(null)
    try {
      const query = date ? `?date=${encodeURIComponent(date)}` : ''
      const response = await fetch(`/api/meals${query}`, {
        cache: 'no-store',
      })
      if (!response.ok) throw new Error(await readError(response))
      const data = (await response.json()) as DayData
      setDay(data)
      setSelectedDate(data.date)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Nie udało się pobrać dziennika.')
    }
  }, [])

  useEffect(() => {
    void loadSession()
  }, [])

  useEffect(() => {
    if (view.kind === 'authenticated') {
      if (day === null) void loadDay()
      else void loadDay(selectedDate)
    }
  }, [view.kind, selectedDate, day === null, loadDay])

  useEffect(() => {
    setHasUnsavedForm(composerOpen || form !== null)
  }, [composerOpen, form])

  useEffect(() => {
    if (view.kind !== 'authenticated' || activeTab !== 'calendar') return
    void (async () => {
      try {
        const response = await fetch(`/api/meals/dates?month=${encodeURIComponent(calendarMonth)}`, {
          cache: 'no-store',
        })
        if (!response.ok) throw new Error(await readError(response))
        const data = (await response.json()) as { dates: string[] }
        setEntryDates(data.dates)
      } catch (cause) {
        setError(cause instanceof Error ? cause.message : 'Nie udało się pobrać kalendarza.')
      }
    })()
  }, [view.kind, activeTab, calendarMonth])

  const handleLogin = async (event: FormEvent) => {
    event.preventDefault()
    setError(null)
    setSubmitting(true)
    try {
      const response = await fetch('/api/auth/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ username, password }),
      })
      if (!response.ok) {
        setError(await readError(response))
        return
      }
      const user = (await response.json()) as UserInfo
      setPassword('')
      setView({ kind: 'authenticated', user })
    } catch {
      setError('Błąd połączenia z serwerem.')
    } finally {
      setSubmitting(false)
    }
  }

  const handleSetup = async (event: FormEvent) => {
    event.preventDefault()
    setError(null)
    setSubmitting(true)
    try {
      const response = await fetch('/api/auth/setup', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ setup_token: setupToken, password }),
      })
      if (!response.ok) {
        setError(await readError(response))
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
      const response = await fetch('/api/auth/logout', {
        method: 'POST',
        headers: { 'X-CSRF-Token': getCookie('bebus_csrf') ?? '' },
      })
      if (!response.ok) throw new Error(await readError(response))
      setDay(null)
      setForm(null)
      setComposerOpen(false)
      setView({ kind: 'login' })
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Błąd podczas wylogowywania.')
    } finally {
      setSubmitting(false)
    }
  }

  const openNewMeal = () => {
    setEditingId(null)
    setForm(null)
    setComposerOpen(true)
    setError(null)
  }

  const openEditMeal = (meal: Meal) => {
    setComposerOpen(false)
    setEditingId(meal.id)
    setConsumedPercent(100)
    setConsumedGrams('')
    setOriginalMealGrams(meal.ingredients.reduce((sum, ingredient) => sum + Number(ingredient.grams), 0))
    setBeforePhoto(null)
    setAfterPhoto(null)
    setComparisonConfidence(null)
    setComparisonNote(null)
    setForm({
      name: meal.name,
      kind: meal.kind,
      meal_date: meal.meal_date,
      meal_time: meal.meal_time,
      ingredients: meal.ingredients.map((ingredient) => ({
        name: ingredient.name,
        grams: ingredient.grams,
        calories_per_100g: ingredient.calories_per_100g,
        protein_per_100g: ingredient.protein_per_100g,
        fat_per_100g: ingredient.fat_per_100g,
        carbohydrates_per_100g: ingredient.carbohydrates_per_100g,
      })),
    })
    setError(null)
  }

  const compareConsumedPhotos = async () => {
    if (editingId === null || !beforePhoto || !afterPhoto) return
    setError(null)
    setComparingPhotos(true)
    try {
      const body = new FormData()
      body.append('privacy_confirmed', 'true')
      body.append('before_image', beforePhoto)
      body.append('after_image', afterPhoto)
      const response = await fetch(`/api/meals/${editingId}/compare-consumption`, {
        method: 'POST',
        headers: { 'X-CSRF-Token': getCookie('bebus_csrf') ?? '' },
        body,
      })
      if (!response.ok) throw new Error(await readError(response))
      const result = await response.json() as {
        consumed_fraction: string
        confidence_percent: number
        uncertainty_note: string | null
      }
      const percent = Math.max(0, Math.min(100, Number(result.consumed_fraction) * 100))
      setConsumedPercent(percent)
      setConsumedGrams(
        originalMealGrams > 0
          ? String(Math.round(originalMealGrams * percent / 100 * 10) / 10)
          : '',
      )
      setComparisonConfidence(result.confidence_percent)
      setComparisonNote(result.uncertainty_note)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Nie udało się porównać zdjęć.')
    } finally {
      setComparingPhotos(false)
    }
  }

  const saveMeal = async (event: FormEvent) => {
    event.preventDefault()
    if (!form) return
    setError(null)
    setSubmitting(true)
    try {
      const response = await fetch(editingId === null ? '/api/meals' : `/api/meals/${editingId}`, {
        method: editingId === null ? 'POST' : 'PUT',
        headers: {
          'Content-Type': 'application/json',
          'X-CSRF-Token': getCookie('bebus_csrf') ?? '',
        },
        body: JSON.stringify({
          ...form,
          ...(editingId !== null ? { consumed_fraction: consumedPercent / 100 } : {}),
        }),
      })
      if (!response.ok) throw new Error(await readError(response))
      const savedMeal = (await response.json()) as Meal
      setForm(null)
      setEditingId(null)
      await loadDay(savedMeal.meal_date)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Nie udało się zapisać posiłku.')
    } finally {
      setSubmitting(false)
    }
  }

  const deleteMeal = async (meal: Meal) => {
    if (!window.confirm(`Czy na pewno usunąć posiłek „${meal.name}”?`)) return
    setError(null)
    setSubmitting(true)
    try {
      const response = await fetch(`/api/meals/${meal.id}`, {
        method: 'DELETE',
        headers: { 'X-CSRF-Token': getCookie('bebus_csrf') ?? '' },
      })
      if (!response.ok) throw new Error(await readError(response))
      await loadDay(selectedDate)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Nie udało się usunąć posiłku.')
    } finally {
      setSubmitting(false)
    }
  }

  const heading =
    view.kind === 'setup'
      ? 'Konfiguracja administratora'
      : view.kind === 'authenticated'
        ? activeTab === 'calendar' ? 'Kalendarz' : selectedDate === localDate() ? 'Dzisiaj' : 'Dzień'
        : 'Logowanie'
  const pageTitle = form
    ? editingId === null ? 'Nowy posiłek' : 'Edytuj posiłek'
    : composerOpen
      ? 'Dodaj posiłek'
      : heading

  return (
    <main className="app-shell">
      <header className="topbar">
        <div>
          <p className="eyebrow">Dzienniczek Bebuś</p>
          <h1>{pageTitle}</h1>
        </div>
        {view.kind === 'authenticated' && !form && !composerOpen && (
          <button className="button button-quiet topbar-logout" onClick={() => void handleLogout()} disabled={submitting}>
            Wyloguj
          </button>
        )}
      </header>

      <section className="page-content">
        {view.kind === 'loading' && <p className="muted">Sprawdzanie sesji…</p>}

        {view.kind === 'authenticated' && composerOpen && !form && (
          <MealComposer
            onCancel={() => setComposerOpen(false)}
            onSaved={async (date) => {
              setComposerOpen(false)
              await loadDay(date)
            }}
          />
        )}

        {view.kind === 'authenticated' && form && (
          <form className="meal-form" onSubmit={(event) => void saveMeal(event)}>
            <button className="button button-quiet back-button" type="button" onClick={() => setForm(null)}>
              ← Wróć do dnia
            </button>
            <label className="field">
              <span>Nazwa posiłku</span>
              <input
                required
                maxLength={120}
                value={form.name}
                onChange={(event) => setForm({ ...form, name: event.target.value })}
                placeholder="np. Owsianka z owocami"
              />
            </label>
            <div className="form-row">
              <label className="field">
                <span>Rodzaj</span>
                <select
                  value={form.kind}
                  onChange={(event) => setForm({ ...form, kind: event.target.value as Meal['kind'] })}
                >
                  {MEAL_KINDS.map(([value, label]) => (
                    <option key={value} value={value}>{label}</option>
                  ))}
                </select>
              </label>
              <label className="field">
                <span>Data</span>
                <input
                  type="date"
                  required
                  value={form.meal_date}
                  onChange={(event) => setForm({ ...form, meal_date: event.target.value })}
                />
              </label>
              <label className="field">
                <span>Godzina</span>
                <input
                  type="time"
                  required
                  value={form.meal_time}
                  onChange={(event) => setForm({ ...form, meal_time: event.target.value })}
                />
              </label>
            </div>
            {editingId !== null && (
              <fieldset className="consumed-correction">
                <legend>Ile zjadłeś?</legend>
                <div className="form-row">
                  <label className="field">
                    <span>Procent całej porcji</span>
                    <input
                      type="number"
                      min="0"
                      max="100"
                      step="0.1"
                      value={consumedPercent}
                      onChange={(event) => {
                        const percent = Math.max(1, Math.min(100, Number(event.target.value) || 1))
                        setConsumedPercent(percent)
                        setConsumedGrams(
                          originalMealGrams > 0
                            ? String(Math.round(originalMealGrams * percent / 100 * 10) / 10)
                            : '',
                        )
                      }}
                    />
                  </label>
                  <label className="field">
                    <span>Albo masa zjedzona (g)</span>
                    <input
                      type="number"
                      min="0"
                      max={originalMealGrams || undefined}
                      step="0.1"
                      value={consumedGrams}
                      onChange={(event) => {
                        const grams = event.target.value
                        setConsumedGrams(grams)
                        if (originalMealGrams > 0) {
                          const percent = Math.max(1, Math.min(100, Number(grams) / originalMealGrams * 100))
                          setConsumedPercent(percent)
                        }
                      }}
                    />
                  </label>
                </div>
                <p className="muted">
                  Wartości posiłku zostaną przeliczone proporcjonalnie do zjedzonej części.
                </p>
                <div className="form-row">
                  <label className="field">
                    <span>Zdjęcie przed jedzeniem</span>
                    <input
                      type="file"
                      accept="image/*"
                      onChange={(event) => setBeforePhoto(event.target.files?.[0] ?? null)}
                    />
                  </label>
                  <label className="field">
                    <span>Zdjęcie po jedzeniu</span>
                    <input
                      type="file"
                      accept="image/*"
                      onChange={(event) => setAfterPhoto(event.target.files?.[0] ?? null)}
                    />
                  </label>
                </div>
                <button
                  type="button"
                  className="button button-secondary"
                  disabled={!beforePhoto || !afterPhoto || comparingPhotos}
                  onClick={() => void compareConsumedPhotos()}
                >
                  {comparingPhotos ? 'Porównuję zdjęcia…' : 'Porównaj zdjęcia AI'}
                </button>
                {comparisonConfidence !== null && (
                  <p className="muted">
                    Proponowana korekta: {consumedPercent.toFixed(1)}% · pewność {comparisonConfidence}%.
                    {comparisonNote ? ` ${comparisonNote}` : ''}
                  </p>
                )}
              </fieldset>
            )}

            <div className="ingredients-heading">
              <h2>Składniki</h2>
              <p className="muted">Wartości odżywcze podaj na 100 g produktu.</p>
            </div>
            {form.ingredients.map((ingredient, index) => (
              <fieldset className="ingredient-fields" key={index}>
                <legend>Składnik {index + 1}</legend>
                <label className="field">
                  <span>Produkt lub składnik</span>
                  <input
                    required
                    maxLength={120}
                    value={ingredient.name}
                    onChange={(event) => updateIngredient(setForm, form, index, 'name', event.target.value)}
                    placeholder="np. Płatki owsiane"
                  />
                </label>
                <label className="field">
                  <span>Masa (g)</span>
                  <input
                    type="number"
                    inputMode="decimal"
                    min="0.00000001"
                    step="any"
                    required
                    value={ingredient.grams}
                    onChange={(event) => updateIngredient(setForm, form, index, 'grams', event.target.value)}
                  />
                </label>
                <div className="nutrition-inputs">
                  {([
                    ['calories_per_100g', 'Kalorie (kcal)'],
                    ['protein_per_100g', 'Białko (g)'],
                    ['fat_per_100g', 'Tłuszcze (g)'],
                    ['carbohydrates_per_100g', 'Węglowodany (g)'],
                  ] as const).map(([key, label]) => (
                    <label className="field" key={key}>
                      <span>{label} / 100 g</span>
                      <input
                        type="number"
                        inputMode="decimal"
                        min="0"
                        step="any"
                        required
                        value={ingredient[key]}
                        onChange={(event) => updateIngredient(setForm, form, index, key, event.target.value)}
                      />
                    </label>
                  ))}
                </div>
                {form.ingredients.length > 1 && (
                  <button
                    className="button button-quiet remove-ingredient"
                    type="button"
                    onClick={() => setForm({
                      ...form,
                      ingredients: form.ingredients.filter((_, ingredientIndex) => ingredientIndex !== index),
                    })}
                  >
                    Usuń składnik
                  </button>
                )}
              </fieldset>
            ))}

            <button
              className="button button-secondary add-ingredient"
              type="button"
              onClick={() => setForm({ ...form, ingredients: [...form.ingredients, emptyIngredient()] })}
              disabled={form.ingredients.length >= 100}
            >
              + Dodaj składnik
            </button>
            {error && <p role="alert" className="error-message">{error}</p>}
            <button className="button button-primary save-button" type="submit" disabled={submitting}>
              {submitting ? 'Zapisywanie…' : 'Zapisz posiłek'}
            </button>
          </form>
        )}

        {view.kind === 'authenticated' && !form && !composerOpen && activeTab === 'today' && (
          <>
            <section className="day-summary" aria-label="Podsumowanie dnia">
              <p className="eyebrow">{selectedDate === localDate() ? 'Dzisiaj' : 'Wybrany dzień'}</p>
              <h2>{formatDate(selectedDate)}</h2>
              <p className="calories-total tabular-nums">
                {formatValue(day?.totals.calories ?? '0')} <span>kcal</span>
              </p>
              <div className="today-macros">
                <Macro label="Białko" value={day?.totals.protein ?? '0'} />
                <Macro label="Tłuszcze" value={day?.totals.fat ?? '0'} />
                <Macro label="Węglowodany" value={day?.totals.carbohydrates ?? '0'} />
              </div>
              <div className="today-extras">
                <span>WW <strong className="tabular-nums">{formatValue(day?.totals.ww ?? '0')}</strong></span>
                <span>WBT <strong className="tabular-nums">{formatValue(day?.totals.wbt ?? '0')}</strong></span>
              </div>
            </section>

            {error && <p role="alert" className="error-message">{error}</p>}
            {day && day.meals.length === 0 ? (
              <p className="empty-state">Brak posiłków tego dnia.</p>
            ) : (
              <div className="meal-timeline">
                {day?.meals.map((meal) => (
                  <article className="timeline-meal" key={meal.id}>
                    <time>{meal.meal_time}</time>
                    <div className="timeline-line" aria-hidden="true" />
                    <div className="timeline-content">
                      <p className="meal-kind">{mealKindLabel(meal.kind)}</p>
                      <div className="meal-entry-main">
                        <h3>{meal.name}</h3>
                        <strong className="meal-calories tabular-nums">
                          {formatValue(meal.totals.calories)} <span>kcal</span>
                        </strong>
                      </div>
                      <p className="meal-macros">
                        B {formatValue(meal.totals.protein)} · T {formatValue(meal.totals.fat)} · W {formatValue(meal.totals.carbohydrates)}
                      </p>
                      <details className="meal-details">
                        <summary>Szczegóły</summary>
                        <ul>
                          {meal.ingredients.map((ingredient) => (
                            <li key={ingredient.id}>
                              <strong>{ingredient.name} · {formatValue(ingredient.grams, 3)} g</strong>
                              <p>{nutritionLine(ingredient)}</p>
                            </li>
                          ))}
                        </ul>
                      </details>
                      <div className="meal-actions">
                        <button className="button button-quiet" onClick={() => openEditMeal(meal)}>Edytuj</button>
                        <button className="button button-quiet" onClick={() => void deleteMeal(meal)} disabled={submitting}>Usuń</button>
                      </div>
                    </div>
                  </article>
                ))}
              </div>
            )}
          </>
        )}

        {view.kind === 'authenticated' && !form && !composerOpen && activeTab === 'calendar' && (
          <CalendarView
            month={calendarMonth}
            entryDates={entryDates}
            onMonthChange={setCalendarMonth}
            onSelectDate={(date) => {
              setSelectedDate(date)
              setActiveTab('today')
              void loadDay(date)
            }}
          />
        )}

        {view.kind === 'login' && (
          <form className="auth-form" onSubmit={(event) => void handleLogin(event)}>
            <label className="field">
              <span>Login</span>
              <input
                type="text"
                autoComplete="username"
                required
                value={username}
                onChange={(event) => setUsername(event.target.value)}
              />
            </label>
            <label className="field">
              <span>Hasło</span>
              <input
                type="password"
                autoComplete="current-password"
                required
                value={password}
                onChange={(event) => setPassword(event.target.value)}
              />
            </label>
            {error && <p role="alert" className="error-message">{error}</p>}
            <button className="button button-primary" type="submit" disabled={submitting}>
              {submitting ? 'Logowanie…' : 'Zaloguj'}
            </button>
          </form>
        )}

        {view.kind === 'setup' && (
          <form className="auth-form" onSubmit={(event) => void handleSetup(event)}>
            <p className="muted">Jednorazowa konfiguracja pierwszego konta administratora (Bebus).</p>
            <label className="field">
              <span>Token konfiguracji</span>
              <input
                type="password"
                required
                value={setupToken}
                onChange={(event) => setSetupToken(event.target.value)}
              />
            </label>
            <label className="field">
              <span>Hasło administratora (min. 10 znaków)</span>
              <input
                type="password"
                autoComplete="new-password"
                minLength={10}
                required
                value={password}
                onChange={(event) => setPassword(event.target.value)}
              />
            </label>
            {error && <p role="alert" className="error-message">{error}</p>}
            <button className="button button-primary" type="submit" disabled={submitting}>
              {submitting ? 'Zapisywanie…' : 'Utwórz konto Bebus'}
            </button>
          </form>
        )}
      </section>
      {view.kind === 'authenticated' && !form && !composerOpen && (
        <nav className="bottom-nav" aria-label="Nawigacja główna">
          <button
            type="button"
            className={activeTab === 'today' && !composerOpen ? 'bottom-nav-item active' : 'bottom-nav-item'}
            onClick={() => {
              setComposerOpen(false)
              setActiveTab('today')
              setSelectedDate(localDate())
              void loadDay(localDate())
            }}
          >
            Dziś
          </button>
          <button
            type="button"
            className="bottom-nav-add"
            aria-label="Dodaj posiłek"
            onClick={() => {
              setActiveTab('today')
              openNewMeal()
            }}
          >
            +
          </button>
          <button
            type="button"
            className={activeTab === 'calendar' && !composerOpen ? 'bottom-nav-item active' : 'bottom-nav-item'}
            onClick={() => {
              setComposerOpen(false)
              setActiveTab('calendar')
            }}
          >
            Kalendarz
          </button>
        </nav>
      )}
      <footer className="app-footer">Dane dziennika są widoczne tylko na Twoim koncie.</footer>
    </main>
  )
}

function shiftMonth(month: string, offset: number): string {
  const [year, monthNumber] = month.split('-').map(Number)
  const shifted = new Date(Date.UTC(year, monthNumber - 1 + offset, 1))
  return `${shifted.getUTCFullYear()}-${String(shifted.getUTCMonth() + 1).padStart(2, '0')}`
}

function CalendarView({
  month,
  entryDates,
  onMonthChange,
  onSelectDate,
}: {
  month: string
  entryDates: string[]
  onMonthChange: (month: string) => void
  onSelectDate: (date: string) => void
}) {
  const [year, monthNumber] = month.split('-').map(Number)
  const first = new Date(Date.UTC(year, monthNumber - 1, 1))
  const mondayOffset = (first.getUTCDay() + 6) % 7
  const daysInMonth = new Date(Date.UTC(year, monthNumber, 0)).getUTCDate()
  const cells: (number | null)[] = [
    ...Array.from({ length: mondayOffset }, () => null),
    ...Array.from({ length: daysInMonth }, (_, index) => index + 1),
  ]
  while (cells.length % 7 !== 0) cells.push(null)

  const monthName = new Intl.DateTimeFormat('pl-PL', {
    month: 'long',
    year: 'numeric',
  }).format(first)

  return (
    <section className="calendar-view" aria-label="Kalendarz">
      <header className="calendar-header">
        <button
          type="button"
          className="button button-quiet date-nav"
          aria-label="Poprzedni miesiąc"
          onClick={() => onMonthChange(shiftMonth(month, -1))}
        >
          ‹
        </button>
        <h2>{monthName}</h2>
        <button
          type="button"
          className="button button-quiet date-nav"
          aria-label="Następny miesiąc"
          onClick={() => onMonthChange(shiftMonth(month, 1))}
        >
          ›
        </button>
      </header>
      <div className="calendar-weekdays" aria-hidden="true">
        {['Pn', 'Wt', 'Śr', 'Cz', 'Pt', 'So', 'Nd'].map((day) => <span key={day}>{day}</span>)}
      </div>
      <div className="calendar-grid">
        {cells.map((day, index) => {
          if (day === null) return <span className="calendar-empty" key={`empty-${index}`} />
          const date = `${month}-${String(day).padStart(2, '0')}`
          const hasEntry = entryDates.includes(date)
          const isToday = date === localDate()
          return (
            <button
              type="button"
              className={`calendar-day${hasEntry ? ' has-entry' : ''}${isToday ? ' today' : ''}`}
              key={date}
              aria-label={`${day} ${monthName}${hasEntry ? ', dzień z wpisami' : ''}`}
              onClick={() => onSelectDate(date)}
            >
              <span>{day}</span>
              {hasEntry && <i aria-hidden="true" />}
            </button>
          )
        })}
      </div>
    </section>
  )
}

function updateIngredient<K extends keyof IngredientDraft>(
  setForm: Dispatch<SetStateAction<MealDraft | null>>,
  form: MealDraft,
  index: number,
  key: K,
  value: IngredientDraft[K],
) {
  setForm({
    ...form,
    ingredients: form.ingredients.map((ingredient, ingredientIndex) =>
      ingredientIndex === index ? { ...ingredient, [key]: value } : ingredient,
    ),
  })
}

function Macro({ label, value, unit = 'g' }: { label: string; value: string | number; unit?: string }) {
  return (
    <div className="macro">
      <span>{label}</span>
      <strong className="tabular-nums">{formatValue(value)} {unit}</strong>
    </div>
  )
}
