import { Dispatch, FormEvent, SetStateAction, useCallback, useEffect, useState } from 'react'
import MealComposer from './MealComposer'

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
  ingredients: IngredientDraft[]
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

function shiftDate(date: string, days: number): string {
  const [year, month, day] = date.split('-').map(Number)
  const shifted = new Date(Date.UTC(year, month - 1, day + days))
  return `${shifted.getUTCFullYear()}-${String(shifted.getUTCMonth() + 1).padStart(2, '0')}-${String(shifted.getUTCDate()).padStart(2, '0')}`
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

function nutritionSourceLabel(source: Ingredient['nutrition_source']): string {
  if (source === 'label') return 'Etykieta'
  if (source === 'product_data') return 'Dane produktu'
  if (source === 'ai_estimate') return 'Szacunek AI'
  return 'Wpisane przez Ciebie'
}

function massSourceLabel(source: Ingredient['mass_source']): string {
  if (source === 'user_portion_split') return 'Masa porcji / podział oszacowany'
  if (source === 'ai_estimate') return 'Masa oszacowana przez AI'
  return 'Masa podana przez Ciebie'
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
    setForm({
      name: meal.name,
      kind: meal.kind,
      meal_date: meal.meal_date,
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
        body: JSON.stringify(form),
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
        ? selectedDate === localDate() ? 'Dzisiaj' : 'Historia'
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
            selectedDate={selectedDate}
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
            </div>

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

        {view.kind === 'authenticated' && !form && (
          <>
            <section className="day-heading">
              <button
                className="button button-quiet date-nav"
                aria-label="Poprzedni dzień"
                onClick={() => setSelectedDate(shiftDate(selectedDate, -1))}
              >
                ‹
              </button>
              <div>
                <p className="eyebrow">{selectedDate === localDate() ? 'Dzisiaj' : 'Historia'}</p>
                <h2>{formatDate(selectedDate)}</h2>
              </div>
              <button
                className="button button-quiet date-nav"
                aria-label="Następny dzień"
                onClick={() => setSelectedDate(shiftDate(selectedDate, 1))}
                disabled={selectedDate >= localDate()}
              >
                ›
              </button>
            </section>

            <section className="summary" aria-label="Podsumowanie dnia">
              <p className="eyebrow">Podsumowanie dnia</p>
              <p className="calories-total tabular-nums">{formatValue(day?.totals.calories ?? '0')} <span>kcal</span></p>
              <div className="macro-list">
                <Macro label="Białko" value={day?.totals.protein ?? '0'} />
                <Macro label="Tłuszcze" value={day?.totals.fat ?? '0'} />
                <Macro label="Węglowodany" value={day?.totals.carbohydrates ?? '0'} />
                <Macro label="WW" value={day?.totals.ww ?? '0'} unit="WW" />
                <Macro label="WBT" value={day?.totals.wbt ?? '0'} unit="WBT" />
              </div>
            </section>

            <div className="meal-list-heading">
              <h2>Posiłki</h2>
              <span className="muted">{day?.meals.length ?? 0}</span>
            </div>

            {error && <p role="alert" className="error-message">{error}</p>}
            {day && day.meals.length === 0 ? (
              <p className="empty-state">Nie ma jeszcze posiłków w tym dniu.</p>
            ) : (
              <div className="meal-list">
                {day?.meals.map((meal) => (
                  <article className="meal-entry" key={meal.id}>
                    <div className="meal-entry-main">
                      <div>
                        <p className="meal-kind">{mealKindLabel(meal.kind)}</p>
                        <h3>{meal.name}</h3>
                      </div>
                      <strong className="meal-calories tabular-nums">
                        {formatValue(meal.totals.calories)} <span>kcal</span>
                      </strong>
                    </div>
                    <p className="meal-macros">{nutritionLine(meal.totals)}</p>
                    <details className="meal-details">
                      <summary>Szczegóły · {meal.ingredients.length} składniki</summary>
                      <ul>
                        {meal.ingredients.map((ingredient) => (
                          <li key={ingredient.id}>
                            <div>
                              <strong>{ingredient.name} · {formatValue(ingredient.grams, 3)} g</strong>
                              <p>{nutritionLine(ingredient)}</p>
                              <small className="source-note">
                                {massSourceLabel(ingredient.mass_source)} · {nutritionSourceLabel(ingredient.nutrition_source)}
                                {ingredient.mass_uncertain || ingredient.nutrition_uncertain
                                  ? ' · niepewny szacunek'
                                  : ''}
                              </small>
                              {ingredient.mass_uncertainty_note && (
                                <small className="source-note">{ingredient.mass_uncertainty_note}</small>
                              )}
                              {ingredient.nutrition_uncertainty_note && (
                                <small className="source-note">{ingredient.nutrition_uncertainty_note}</small>
                              )}
                            </div>
                          </li>
                        ))}
                      </ul>
                    </details>
                    <div className="meal-actions">
                      <button className="button button-quiet" onClick={() => openEditMeal(meal)}>Edytuj</button>
                      <button className="button button-quiet" onClick={() => void deleteMeal(meal)} disabled={submitting}>Usuń</button>
                    </div>
                  </article>
                ))}
              </div>
            )}

            <button className="button button-primary add-meal" onClick={openNewMeal}>
              + Dodaj posiłek
            </button>
          </>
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
      <footer className="app-footer">Dane dziennika są widoczne tylko na Twoim koncie.</footer>
    </main>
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
