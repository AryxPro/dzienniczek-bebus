import { ChangeEvent, FormEvent, useEffect, useRef, useState } from 'react'

const MEAL_KINDS = [
  ['sniadanie', 'Śniadanie'],
  ['drugie_sniadanie', 'Drugie śniadanie'],
  ['obiad', 'Obiad'],
  ['podwieczorek', 'Podwieczorek'],
  ['kolacja', 'Kolacja'],
  ['przekaska', 'Przekąska'],
] as const

type MealKind = (typeof MEAL_KINDS)[number][0]
type NutritionSource = 'user' | 'label' | 'product_data' | 'ai_estimate'
type MassSource = 'user' | 'user_portion_split' | 'ai_estimate'

interface Nutrition {
  calories: string
  protein: string
  fat: string
  carbohydrates: string
  ww: string
  wbt: string
}

interface RawLabelValues {
  basis: 'per_100g' | 'per_100ml' | 'per_serving' | 'unknown'
  calories: string | null
  protein: string | null
  fat: string | null
  carbohydrates: string | null
  serving_grams: string | null
  density_g_per_ml: string | null
}

interface NutritionProvenance {
  source_type: string
  source_name: string
  market: string
  variant: string
  portion_grams: string
  source_date: string | null
  reference_url: string | null
  verified: boolean
  calories_min_per_100g: string | null
  calories_max_per_100g: string | null
}

interface ReviewIngredient {
  name: string
  grams: string
  calories_per_100g: string
  protein_per_100g: string
  fat_per_100g: string
  carbohydrates_per_100g: string
  mass_source: MassSource
  nutrition_source: NutritionSource
  mass_confidence_percent: number
  nutrition_confidence_percent: number
  mass_uncertain: boolean
  nutrition_uncertain: boolean
  mass_uncertainty_note: string | null
  nutrition_uncertainty_note: string | null
  label_basis: string | null
  raw_label_values: RawLabelValues | null
  provenance: NutritionProvenance | null
}

interface RecognitionResponse {
  meal_name: string
  meal_date: string
  meal_time: string
  meal_kind: MealKind
  ingredients: ReviewIngredient[]
  label_warning: string | null
  portion_weight_warning: string | null
}

interface CalculateResponse {
  ingredients: Nutrition[]
  totals: Nutrition
}

interface PhotoDraft {
  id: number
  file: File
  previewUrl: string
  mealDateTime: string | null
}

interface Props {
  onCancel: () => void
  onSaved: (date: string) => Promise<void>
}

const MAX_PHOTOS = 3
const MAX_ORIGINAL_FILE_SIZE = 20 * 1024 * 1024
const MAX_COMPRESSED_FILE_SIZE = 3 * 1024 * 1024

function localDateTimeInWarsaw(date: Date): string {
  const parts = new Intl.DateTimeFormat('sv-SE', {
    timeZone: 'Europe/Warsaw',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  }).format(date)
  return parts.replace(' ', 'T')
}

function mealDateLabel(value: string): string {
  if (value === localDateTimeInWarsaw(new Date()).slice(0, 10)) return 'Dziś'
  return new Intl.DateTimeFormat('pl-PL', {
    day: 'numeric',
    month: 'short',
  }).format(new Date(`${value}T12:00:00`))
}

function isNotFutureDateTime(value: string): boolean {
  return value <= localDateTimeInWarsaw(new Date())
}

function readExifDateTime(bytes: Uint8Array): string | null {
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength)
  if (view.byteLength < 4 || view.getUint16(0) !== 0xffd8) return null

  let offset = 2
  while (offset + 4 <= view.byteLength) {
    if (view.getUint8(offset) !== 0xff) return null
    const marker = view.getUint8(offset + 1)
    const segmentLength = view.getUint16(offset + 2)
    if (segmentLength < 2 || offset + 2 + segmentLength > view.byteLength) return null

    const payload = offset + 4
    if (
      marker === 0xe1 &&
      segmentLength >= 8 &&
      view.getUint32(payload) === 0x45786966 &&
      view.getUint16(payload + 4) === 0
    ) {
      return readExifTiffDateTime(view, payload + 6)
    }
    if (marker === 0xda || marker === 0xd9) return null
    offset += 2 + segmentLength
  }
  return null
}

function readExifTiffDateTime(view: DataView, tiffOffset: number): string | null {
  if (tiffOffset + 8 > view.byteLength) return null
  const byteOrder = view.getUint16(tiffOffset)
  const littleEndian = byteOrder === 0x4949
  if (!littleEndian && byteOrder !== 0x4d4d) return null
  if (view.getUint16(tiffOffset + 2, littleEndian) !== 42) return null

  const ifdOffset = tiffOffset + view.getUint32(tiffOffset + 4, littleEndian)
  const exifIfdOffset = findExifTagOffset(view, tiffOffset, ifdOffset, 0x8769, littleEndian)
  if (exifIfdOffset === null) return null
  const dateValueOffset = findExifTagOffset(view, tiffOffset, exifIfdOffset, 0x9003, littleEndian)
  if (dateValueOffset === null || dateValueOffset + 19 > view.byteLength) return null

  const value = String.fromCharCode(...new Uint8Array(view.buffer, view.byteOffset + dateValueOffset, 19))
  const match = /^(\d{4}):(\d{2}):(\d{2}) (\d{2}):(\d{2}):(\d{2})$/.exec(value)
  if (!match) return null
  const [, year, month, day, hour, minute, second] = match
  const date = `${year}-${month}-${day}`
  const dateTime = `${date}T${hour}:${minute}`
  const parsed = new Date(Date.UTC(Number(year), Number(month) - 1, Number(day), Number(hour), Number(minute), Number(second)))
  if (
    parsed.getUTCFullYear() !== Number(year) ||
    parsed.getUTCMonth() !== Number(month) - 1 ||
    parsed.getUTCDate() !== Number(day) ||
    Number(hour) > 23 ||
    Number(minute) > 59 ||
    Number(second) > 59
  ) return null
  return isNotFutureDateTime(dateTime) ? dateTime : null
}

function findExifTagOffset(
  view: DataView,
  tiffOffset: number,
  ifdOffset: number,
  wantedTag: number,
  littleEndian: boolean,
): number | null {
  if (ifdOffset + 2 > view.byteLength) return null
  const entryCount = view.getUint16(ifdOffset, littleEndian)
  for (let index = 0; index < entryCount; index += 1) {
    const entryOffset = ifdOffset + 2 + index * 12
    if (entryOffset + 12 > view.byteLength) return null
    if (view.getUint16(entryOffset, littleEndian) !== wantedTag) continue
    const valueType = view.getUint16(entryOffset + 2, littleEndian)
    const valueCount = view.getUint32(entryOffset + 4, littleEndian)
    if (wantedTag === 0x8769 && valueType === 4 && valueCount === 1) {
      return tiffOffset + view.getUint32(entryOffset + 8, littleEndian)
    }
    if (wantedTag === 0x9003 && valueType === 2 && valueCount >= 19) {
      const valueOffset = valueCount <= 4
        ? entryOffset + 8
        : tiffOffset + view.getUint32(entryOffset + 8, littleEndian)
      return valueOffset
    }
  }
  return null
}

async function mealPhotoDateTime(file: File, fromGallery: boolean): Promise<string | null> {
  try {
    const exifDateTime = readExifDateTime(new Uint8Array(await file.arrayBuffer()))
    if (exifDateTime) return exifDateTime
  } catch {
    // A damaged or unsupported EXIF block must not block adding the photo.
  }
  if (!fromGallery) return null
  const modified = localDateTimeInWarsaw(new Date(file.lastModified))
  return isNotFutureDateTime(modified) ? modified : null
}

const nutritionSourceLabels: Record<NutritionSource, string> = {
  label: 'Z etykiety',
  product_data: 'Dane producenta/bazy',
  ai_estimate: 'Szacunek AI',
  user: 'Wpisane przez Ciebie',
}

const massSourceLabels: Record<MassSource, string> = {
  user: 'Masa podana przez Ciebie',
  user_portion_split: 'Masa porcji podana przez Ciebie; podział oszacowany',
  ai_estimate: 'Masa oszacowana przez AI',
}

function getCookie(name: string): string | null {
  const prefix = `${name}=`
  for (const part of document.cookie.split(';')) {
    const trimmed = part.trim()
    if (trimmed.startsWith(prefix)) return decodeURIComponent(trimmed.slice(prefix.length))
  }
  return null
}

async function readError(response: Response): Promise<string> {
  const body = (await response.json().catch(() => null)) as { detail?: string } | null
  return body?.detail ?? 'Wystąpił błąd. Spróbuj ponownie.'
}

function createJpeg(file: File): Promise<Blob> {
  return new Promise((resolve, reject) => {
    const image = new Image()
    const sourceUrl = URL.createObjectURL(file)
    image.onload = () => {
      URL.revokeObjectURL(sourceUrl)
      const scale = Math.min(1, 1600 / Math.max(image.naturalWidth, image.naturalHeight))
      const canvas = document.createElement('canvas')
      canvas.width = Math.max(1, Math.round(image.naturalWidth * scale))
      canvas.height = Math.max(1, Math.round(image.naturalHeight * scale))
      const context = canvas.getContext('2d')
      if (!context) {
        reject(new Error('Nie udało się przygotować zdjęcia.'))
        return
      }
      context.drawImage(image, 0, 0, canvas.width, canvas.height)
      const encode = (quality: number) => {
        canvas.toBlob((blob) => {
          if (!blob) {
            reject(new Error('Nie udało się przygotować zdjęcia.'))
          } else if (blob.size <= MAX_COMPRESSED_FILE_SIZE) {
            resolve(blob)
          } else if (quality > 0.68) {
            encode(quality - 0.1)
          } else {
            reject(new Error('Zdjęcie jest za duże po kompresji. Wybierz mniejszy obraz.'))
          }
        }, 'image/jpeg', quality)
      }
      encode(0.88)
    }
    image.onerror = () => {
      URL.revokeObjectURL(sourceUrl)
      reject(new Error('Nie udało się odczytać wybranego zdjęcia.'))
    }
    image.src = sourceUrl
  })
}

async function preparePhoto(file: File): Promise<File> {
  if (!file.type.startsWith('image/')) {
    throw new Error('Wybierz plik obrazu.')
  }
  if (file.size > MAX_ORIGINAL_FILE_SIZE) {
    throw new Error('Oryginalne zdjęcie przekracza limit 20 MB.')
  }
  const blob = await createJpeg(file)
  return new File([blob], 'zdjecie.jpg', { type: 'image/jpeg' })
}

function emptyIngredient(): ReviewIngredient {
  return {
    name: '',
    grams: '',
    calories_per_100g: '',
    protein_per_100g: '',
    fat_per_100g: '',
    carbohydrates_per_100g: '',
    mass_source: 'user',
    nutrition_source: 'user',
    mass_confidence_percent: 100,
    nutrition_confidence_percent: 100,
    mass_uncertain: false,
    nutrition_uncertain: false,
    mass_uncertainty_note: null,
    nutrition_uncertainty_note: null,
    label_basis: null,
    raw_label_values: null,
    provenance: null,
  }
}

function basisLabel(basis: RawLabelValues['basis']): string {
  if (basis === 'per_100g') return 'na 100 g'
  if (basis === 'per_100ml') return 'na 100 ml'
  if (basis === 'per_serving') return 'na porcję'
  return 'jednostka nieustalona'
}

function formatNumber(value: string | null): string {
  if (value === null || value === '') return 'brak odczytu'
  return new Intl.NumberFormat('pl-PL', { maximumFractionDigits: 2 }).format(Number(value))
}

function isNumericInput(value: string, positive: boolean): boolean {
  if (!value.trim()) return false
  const number = Number(value)
  return Number.isFinite(number) && (positive ? number > 0 : number >= 0)
}

export default function MealComposer({ onCancel, onSaved }: Props) {
  const [step, setStep] = useState<'describe' | 'manual' | 'review'>('describe')
  const [mealName, setMealName] = useState('')
  const [kind, setKind] = useState<MealKind>('sniadanie')
  const [mealDate, setMealDate] = useState(() => localDateTimeInWarsaw(new Date()).slice(0, 10))
  const [mealTime, setMealTime] = useState(() => {
    const now = new Date()
    const parts = new Intl.DateTimeFormat('en-GB', {
      timeZone: 'Europe/Warsaw',
      hour: '2-digit',
      minute: '2-digit',
      hour12: false,
    }).formatToParts(now)
    const hour = parts.find((part) => part.type === 'hour')?.value ?? '12'
    const minute = parts.find((part) => part.type === 'minute')?.value ?? '00'
    return `${hour}:${minute}`
  })
  const [description, setDescription] = useState('')
  const [partialPhoto, setPartialPhoto] = useState(false)
  const [privacyConfirmed, setPrivacyConfirmed] = useState(false)
  const [mealPhotos, setMealPhotos] = useState<PhotoDraft[]>([])
  const [labelPhotos, setLabelPhotos] = useState<PhotoDraft[]>([])
  const [ingredients, setIngredients] = useState<ReviewIngredient[]>([])
  const [labelWarning, setLabelWarning] = useState<string | null>(null)
  const [portionWeightWarning, setPortionWeightWarning] = useState<string | null>(null)
  const [calculations, setCalculations] = useState<{
    ingredients: (Nutrition | null)[]
    totals: Nutrition | null
  }>({ ingredients: [], totals: null })
  const [preparingPhotos, setPreparingPhotos] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [calculationError, setCalculationError] = useState<string | null>(null)
  const nextPhotoId = useRef(0)
  const previewUrls = useRef(new Set<string>())
  const [manualDate, setManualDate] = useState(false)
  const [manualTime, setManualTime] = useState(false)
  const [manualKind, setManualKind] = useState(false)

  useEffect(
    () => () => {
      previewUrls.current.forEach((url) => URL.revokeObjectURL(url))
      previewUrls.current.clear()
    },
    [],
  )

  const photoCount = mealPhotos.length + labelPhotos.length
  const hasInput = Boolean(description.trim()) || photoCount > 0
  const mayRecognize = hasInput && (!photoCount || privacyConfirmed)

  const addPhotos = async (
    event: ChangeEvent<HTMLInputElement>,
    purpose: 'meal' | 'label',
    fromGallery: boolean,
  ) => {
    const selected = Array.from(event.target.files ?? [])
    event.target.value = ''
    if (selected.length === 0) return
    if (photoCount + selected.length > MAX_PHOTOS) {
      setError(`Możesz dodać maksymalnie ${MAX_PHOTOS} zdjęcia łącznie.`)
      return
    }
    setError(null)
    setPreparingPhotos(true)
    try {
      const prepared: PhotoDraft[] = []
      for (const original of selected) {
        const capturedAt = purpose === 'meal'
          ? await mealPhotoDateTime(original, fromGallery)
          : null
        const file = await preparePhoto(original)
        const previewUrl = URL.createObjectURL(file)
        previewUrls.current.add(previewUrl)
        prepared.push({
          id: nextPhotoId.current++,
          file,
          previewUrl,
          mealDateTime: capturedAt,
        })
      }
      if (purpose === 'meal') {
        const photoDateTime = [...mealPhotos, ...prepared]
          .find((photo) => photo.mealDateTime)?.mealDateTime
        setMealPhotos((current) => [...current, ...prepared])
        if (photoDateTime) {
          const [date, time] = photoDateTime.split('T')
          if (!manualDate) setMealDate(date)
          if (!manualTime) setMealTime(time)
        }
      }
      else setLabelPhotos((current) => [...current, ...prepared])
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Nie udało się przygotować zdjęcia.')
    } finally {
      setPreparingPhotos(false)
    }
  }

  const removePhoto = (photo: PhotoDraft, purpose: 'meal' | 'label') => {
    URL.revokeObjectURL(photo.previewUrl)
    previewUrls.current.delete(photo.previewUrl)
    if (purpose === 'meal') {
      const remaining = mealPhotos.filter(({ id }) => id !== photo.id)
      setMealPhotos(remaining)
      const photoDateTime = remaining.find((item) => item.mealDateTime)?.mealDateTime
      if (photoDateTime) {
        const [date, time] = photoDateTime.split('T')
        if (!manualDate) setMealDate(date)
        if (!manualTime) setMealTime(time)
      } else {
        const now = localDateTimeInWarsaw(new Date())
        if (!manualDate) setMealDate(now.slice(0, 10))
        if (!manualTime) setMealTime(now.slice(11, 16))
      }
    } else setLabelPhotos((current) => current.filter(({ id }) => id !== photo.id))
    setPrivacyConfirmed(false)
  }

  const recognize = async (event: FormEvent) => {
    event.preventDefault()
    if (!mayRecognize) return
    setError(null)
    setSubmitting(true)
    try {
      const body = new FormData()
      body.append('description', description)
      body.append('photo_shows_partial', String(partialPhoto))
      body.append('privacy_confirmed', String(privacyConfirmed))
      const photoDateTime = mealPhotos.find((photo) => photo.mealDateTime)?.mealDateTime
      if (photoDateTime) body.append('photo_datetime', photoDateTime)
      if (manualDate) body.append('manual_meal_date', mealDate)
      if (manualTime) body.append('manual_meal_time', mealTime)
      if (manualKind) body.append('manual_meal_kind', kind)
      for (const photo of mealPhotos) body.append('meal_images', photo.file)
      for (const photo of labelPhotos) body.append('label_images', photo.file)

      const response = await fetch('/api/meals/recognize', {
        method: 'POST',
        headers: { 'X-CSRF-Token': getCookie('bebus_csrf') ?? '' },
        body,
      })
      if (!response.ok) throw new Error(await readError(response))
      const proposal = (await response.json()) as RecognitionResponse
      setMealName((current) => current.trim() || proposal.meal_name)
      setMealDate(proposal.meal_date)
      setMealTime(proposal.meal_time)
      setKind(proposal.meal_kind)
      setIngredients(proposal.ingredients.map((ingredient) => ({ ...ingredient })))
      setLabelWarning(proposal.label_warning)
      setPortionWeightWarning(proposal.portion_weight_warning)
      setStep('review')
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Nie udało się rozpoznać posiłku.')
    } finally {
      setSubmitting(false)
    }
  }

  useEffect(() => {
    if (step !== 'review') return
    const positions = ingredients
      .map((ingredient, index) => ({ ingredient, index }))
      .filter(({ ingredient }) =>
        isNumericInput(ingredient.grams, true) &&
        isNumericInput(ingredient.calories_per_100g, false) &&
        isNumericInput(ingredient.protein_per_100g, false) &&
        isNumericInput(ingredient.fat_per_100g, false) &&
        isNumericInput(ingredient.carbohydrates_per_100g, false),
      )
    if (positions.length === 0) {
      setCalculations({ ingredients: ingredients.map(() => null), totals: null })
      return
    }

    const controller = new AbortController()
    const timeout = window.setTimeout(async () => {
      try {
        const response = await fetch('/api/meals/calculate', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          signal: controller.signal,
          body: JSON.stringify({
            ingredients: positions.map(({ ingredient }) => ({
              grams: ingredient.grams,
              calories_per_100g: ingredient.calories_per_100g,
              protein_per_100g: ingredient.protein_per_100g,
              fat_per_100g: ingredient.fat_per_100g,
              carbohydrates_per_100g: ingredient.carbohydrates_per_100g,
            })),
          }),
        })
        if (!response.ok) throw new Error(await readError(response))
        const result = (await response.json()) as CalculateResponse
        const perIngredient: (Nutrition | null)[] = ingredients.map(() => null)
        positions.forEach(({ index }, resultIndex) => {
          perIngredient[index] = result.ingredients[resultIndex]
        })
        setCalculations({ ingredients: perIngredient, totals: result.totals })
        setCalculationError(null)
      } catch (cause) {
        if (cause instanceof DOMException && cause.name === 'AbortError') return
        setCalculationError(
          cause instanceof Error ? cause.message : 'Nie udało się przeliczyć wartości.',
        )
      }
    }, 250)

    return () => {
      window.clearTimeout(timeout)
      controller.abort()
    }
  }, [ingredients, step])

  const updateIngredient = (index: number, key: keyof ReviewIngredient, value: string) => {
    setIngredients((current) =>
      current.map((ingredient, ingredientIndex) => {
        if (ingredientIndex !== index) return ingredient
        if (key === 'grams') {
          return {
            ...ingredient,
            grams: value,
            mass_source: 'user',
            mass_confidence_percent: 100,
            mass_uncertain: false,
            mass_uncertainty_note: null,
          }
        }
        if (
          key === 'calories_per_100g' ||
          key === 'protein_per_100g' ||
          key === 'fat_per_100g' ||
          key === 'carbohydrates_per_100g'
        ) {
          return {
            ...ingredient,
            [key]: value,
            nutrition_source: 'user',
            nutrition_confidence_percent: 100,
            nutrition_uncertain: false,
            nutrition_uncertainty_note: null,
          }
        }
        return { ...ingredient, [key]: value }
      }),
    )
  }

  const saveMeal = async (event: FormEvent) => {
    event.preventDefault()
    setError(null)
    setSubmitting(true)
    try {
      const response = await fetch('/api/meals', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-CSRF-Token': getCookie('bebus_csrf') ?? '',
        },
        body: JSON.stringify({
          name: mealName.trim() || (step === 'manual' ? description.trim().slice(0, 120) : 'Posiłek'),
          kind,
          meal_date: mealDate,
          meal_time: mealTime,
          ingredients: ingredients.map((ingredient) => ({
            name: ingredient.name.trim(),
            grams: ingredient.grams,
            calories_per_100g: ingredient.calories_per_100g,
            protein_per_100g: ingredient.protein_per_100g,
            fat_per_100g: ingredient.fat_per_100g,
            carbohydrates_per_100g: ingredient.carbohydrates_per_100g,
            mass_source: ingredient.mass_source,
            nutrition_source: ingredient.nutrition_source,
            mass_confidence_percent: ingredient.mass_confidence_percent,
            nutrition_confidence_percent: ingredient.nutrition_confidence_percent,
            mass_uncertain: ingredient.mass_uncertain,
            nutrition_uncertain: ingredient.nutrition_uncertain,
            mass_uncertainty_note: ingredient.mass_uncertainty_note,
            nutrition_uncertainty_note: ingredient.nutrition_uncertainty_note,
            label_basis: ingredient.label_basis,
          })),
        }),
      })
      if (!response.ok) throw new Error(await readError(response))
      const saved = (await response.json()) as { meal_date: string }
      await onSaved(saved.meal_date)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Nie udało się zapisać posiłku.')
    } finally {
      setSubmitting(false)
    }
  }

  const complete = ingredients.length > 0 && ingredients.every((ingredient) =>
    ingredient.name.trim().length > 0 &&
    isNumericInput(ingredient.grams, true) &&
    isNumericInput(ingredient.calories_per_100g, false) &&
    isNumericInput(ingredient.protein_per_100g, false) &&
    isNumericInput(ingredient.fat_per_100g, false) &&
    isNumericInput(ingredient.carbohydrates_per_100g, false),
  )

  return (
    <div className="meal-composer">
      <button className="button button-quiet back-button" type="button" onClick={onCancel}>
        ← Wróć do dnia
      </button>

      {step === 'describe' ? (
        <form className="composer-form" onSubmit={(event) => void recognize(event)}>
          <label className="field meal-description-field">
            <span>Co jesz?</span>
            <textarea
              maxLength={1500}
              rows={3}
              value={description}
              onChange={(event) => setDescription(event.target.value)}
              placeholder="Napisz choćby mniej więcej"
            />
          </label>
          <div className="meal-chips">
            <label className="chip">
              <span>{mealDateLabel(mealDate)}, {mealTime}</span>
              <input type="datetime-local" value={`${mealDate}T${mealTime}`} onChange={(event) => {
                if (!event.target.value) return
                const [date, time] = event.target.value.split('T')
                setMealDate(date)
                setMealTime(time.slice(0, 5))
                setManualDate(true)
                setManualTime(true)
              }} />
            </label>
            <label className="chip">
              <span>{MEAL_KINDS.find(([value]) => value === kind)?.[1]}</span>
              <select value={kind} onChange={(event) => {
                setKind(event.target.value as MealKind)
                setManualKind(true)
              }}>
                {MEAL_KINDS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
              </select>
            </label>
          </div>

          <div className="photo-pickers">
            <div className="photo-picker-row">
              <span className="photo-row-title">Posiłek</span>
              <PhotoPicker purpose="meal" source="camera" disabled={preparingPhotos || photoCount >= MAX_PHOTOS} onPick={addPhotos} />
              <PhotoPicker purpose="meal" source="gallery" disabled={preparingPhotos || photoCount >= MAX_PHOTOS} onPick={addPhotos} />
            </div>
            <div className="photo-picker-row">
              <span className="photo-row-title">Etykieta</span>
              <PhotoPicker purpose="label" source="camera" disabled={preparingPhotos || photoCount >= MAX_PHOTOS} onPick={addPhotos} />
              <PhotoPicker purpose="label" source="gallery" disabled={preparingPhotos || photoCount >= MAX_PHOTOS} onPick={addPhotos} />
            </div>
          </div>
          <PhotoList photos={[...mealPhotos, ...labelPhotos]} onRemove={(photo) => {
            if (mealPhotos.includes(photo)) removePhoto(photo, 'meal')
            else removePhoto(photo, 'label')
          }} />

          {mealPhotos.length > 0 && (
            <label className="checkbox-field">
              <input
                type="checkbox"
                checked={partialPhoto}
                onChange={(event) => setPartialPhoto(event.target.checked)}
              />
              <span>Zdjęcie posiłku pokazuje tylko jego część</span>
            </label>
          )}

          {photoCount > 0 && (
            <label className="checkbox-field privacy-confirmation">
              <input
                type="checkbox"
                checked={privacyConfirmed}
                onChange={(event) => setPrivacyConfirmed(event.target.checked)}
              />
              <span>
                Potwierdzam, że zdjęcia nie zawierają danych osobowych ani medycznych.
                Zdjęcia są pozbawiane EXIF; czas wykonania może ustawić posiłek.
              </span>
            </label>
          )}

          <p className="muted privacy-note">
            Do Groq trafia opis jedzenia, aktualny czas i wybrane zdjęcia bez EXIF.
          </p>
          {error && <p role="alert" className="error-message">{error}</p>}
          {preparingPhotos && <p className="muted">Zmniejszanie zdjęć i usuwanie metadanych…</p>}
          <button
            className="button button-primary"
            type="submit"
            disabled={!mayRecognize || submitting || preparingPhotos}
          >
            {submitting ? 'Rozpoznawanie…' : 'Rozpoznaj posiłek'}
          </button>
          <button
            type="button"
            className="button button-secondary"
            onClick={() => {
              setIngredients((current) => current.length ? current : [emptyIngredient()])
              setStep('manual')
            }}
          >
            Dodaj ręcznie
          </button>
        </form>
      ) : step === 'manual' ? (
        <form className="composer-form manual-form" onSubmit={(event) => void saveMeal(event)}>
          <label className="field meal-description-field">
            <span>Co jadłeś?</span>
            <textarea
              required
              maxLength={120}
              rows={2}
              value={description}
              onChange={(event) => setDescription(event.target.value)}
              placeholder="np. Owsianka z owocami"
            />
          </label>
          <div className="meal-chips">
            <label className="chip">
              <span>{mealDateLabel(mealDate)}, {mealTime}</span>
              <input type="datetime-local" value={`${mealDate}T${mealTime}`} onChange={(event) => {
                if (!event.target.value) return
                const [date, time] = event.target.value.split('T')
                setMealDate(date)
                setMealTime(time.slice(0, 5))
              }} />
            </label>
            <label className="chip">
              <span>{MEAL_KINDS.find(([value]) => value === kind)?.[1]}</span>
              <select value={kind} onChange={(event) => setKind(event.target.value as MealKind)}>
                {MEAL_KINDS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
              </select>
            </label>
          </div>
          {ingredients.map((ingredient, index) => (
            <fieldset className="review-ingredient" key={index}>
              <legend>Składnik {index + 1}</legend>
              <label className="field">
                <span>Produkt</span>
                <input required value={ingredient.name} onChange={(event) => updateIngredient(index, 'name', event.target.value)} />
              </label>
              <div className="form-row">
                <label className="field">
                  <span>Masa (g)</span>
                  <input required type="number" min="0.00000001" step="any" value={ingredient.grams} onChange={(event) => updateIngredient(index, 'grams', event.target.value)} />
                </label>
                <label className="field">
                  <span>Kcal / 100 g</span>
                  <input required type="number" min="0" step="any" value={ingredient.calories_per_100g} onChange={(event) => updateIngredient(index, 'calories_per_100g', event.target.value)} />
                </label>
              </div>
              <div className="nutrition-inputs">
                {([
                  ['protein_per_100g', 'Białko'],
                  ['fat_per_100g', 'Tłuszcze'],
                  ['carbohydrates_per_100g', 'Węglowodany'],
                ] as const).map(([key, label]) => (
                  <label className="field" key={key}>
                    <span>{label} / 100 g</span>
                    <input required type="number" min="0" step="any" value={ingredient[key]} onChange={(event) => updateIngredient(index, key, event.target.value)} />
                  </label>
                ))}
              </div>
            </fieldset>
          ))}
          <button type="button" className="button button-secondary" onClick={() => setIngredients((current) => [...current, emptyIngredient()])}>
            + Dodaj składnik
          </button>
          {error && <p role="alert" className="error-message">{error}</p>}
          <button type="submit" className="button button-primary" disabled={!complete || submitting}>
            Zapisz posiłek
          </button>
        </form>
      ) : (
        <form className="composer-form review-form" onSubmit={(event) => void saveMeal(event)}>
          <p className="eyebrow">Sprawdź propozycję. Nic nie zapisze się bez zatwierdzenia.</p>
          <div className="meal-chips">
            <label className="chip">
              <span>{mealDateLabel(mealDate)}, {mealTime}</span>
              <input type="datetime-local" value={`${mealDate}T${mealTime}`} onChange={(event) => {
                if (!event.target.value) return
                const [date, time] = event.target.value.split('T')
                setMealDate(date)
                setMealTime(time.slice(0, 5))
              }} />
            </label>
            <label className="chip">
              <span>{MEAL_KINDS.find(([value]) => value === kind)?.[1]}</span>
              <select value={kind} onChange={(event) => setKind(event.target.value as MealKind)}>
                {MEAL_KINDS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
              </select>
            </label>
          </div>

          {labelWarning && <p role="status" className="notice-message">{labelWarning}</p>}
          {portionWeightWarning && <p role="status" className="notice-message">{portionWeightWarning}</p>}

          <section className="review-summary" aria-label="Przeliczone wartości posiłku">
            <p className="eyebrow">Suma zatwierdzanej propozycji</p>
            {calculations.totals ? (
              <p className="review-total tabular-nums">
                {formatNumber(calculations.totals.calories)} kcal · B {formatNumber(calculations.totals.protein)} g ·
                {' '}T {formatNumber(calculations.totals.fat)} g · W {formatNumber(calculations.totals.carbohydrates)} g ·
                {' '}WW {formatNumber(calculations.totals.ww)} · WBT {formatNumber(calculations.totals.wbt)}
              </p>
            ) : (
              <p className="muted">Uzupełnij masę i wartości na 100 g, aby zobaczyć sumę.</p>
            )}
          </section>

          {ingredients.map((ingredient, index) => (
            <fieldset className="review-ingredient" key={index}>
              <legend>Składnik {index + 1}</legend>
              <label className="field">
                <span>Nazwa</span>
                <input
                  required
                  maxLength={120}
                  value={ingredient.name}
                  onChange={(event) => updateIngredient(index, 'name', event.target.value)}
                />
              </label>
              <div className="form-row">
                <label className="field">
                  <span>Masa (g)</span>
                  <input
                    required
                    type="number"
                    inputMode="decimal"
                    min="0.00000001"
                    step="any"
                    value={ingredient.grams}
                    onChange={(event) => updateIngredient(index, 'grams', event.target.value)}
                  />
                </label>
                <label className="field">
                  <span>Kalorie / 100 g</span>
                  <input
                    required
                    type="number"
                    inputMode="decimal"
                    min="0"
                    step="any"
                    value={ingredient.calories_per_100g}
                    onChange={(event) => updateIngredient(index, 'calories_per_100g', event.target.value)}
                  />
                </label>
              </div>
              <div className="nutrition-inputs">
                {([
                  ['protein_per_100g', 'Białko (g)'],
                  ['fat_per_100g', 'Tłuszcze (g)'],
                  ['carbohydrates_per_100g', 'Węglowodany (g)'],
                ] as const).map(([key, label]) => (
                  <label className="field" key={key}>
                    <span>{label} / 100 g</span>
                    <input
                      required
                      type="number"
                      inputMode="decimal"
                      min="0"
                      step="any"
                      value={ingredient[key]}
                      onChange={(event) => updateIngredient(index, key, event.target.value)}
                    />
                  </label>
                ))}
              </div>

              <div className="source-list">
                <span className={`source-tag source-${ingredient.mass_source}`}>
                  {massSourceLabels[ingredient.mass_source]} · {ingredient.mass_confidence_percent}%
                </span>
                <span className={`source-tag source-${ingredient.nutrition_source}`}>
                  {nutritionSourceLabels[ingredient.nutrition_source]} · {ingredient.nutrition_confidence_percent}%
                </span>
              </div>
              {ingredient.label_basis && (
                <p className="source-note">Podstawa z etykiety: {ingredient.label_basis}</p>
              )}
              {ingredient.provenance && (
                <p className="source-note">
                  {ingredient.provenance.market} · {ingredient.provenance.variant} · masa porcji {ingredient.provenance.portion_grams} g
                  {' · źródło: '}{ingredient.provenance.source_name}
                  {!ingredient.provenance.verified && ' (niezweryfikowane)'}
                  {ingredient.provenance.calories_min_per_100g && ingredient.provenance.calories_max_per_100g
                    ? ` · zakres kalorii na 100 g: ${ingredient.provenance.calories_min_per_100g}–${ingredient.provenance.calories_max_per_100g} kcal`
                    : ''}
                </p>
              )}
              {ingredient.raw_label_values && (
                <p className="source-note">
                  Odczyt etykiety ({basisLabel(ingredient.raw_label_values.basis)}):{' '}
                  {formatNumber(ingredient.raw_label_values.calories)} kcal · B{' '}
                  {formatNumber(ingredient.raw_label_values.protein)} g · T{' '}
                  {formatNumber(ingredient.raw_label_values.fat)} g · W{' '}
                  {formatNumber(ingredient.raw_label_values.carbohydrates)} g
                </p>
              )}
              {ingredient.mass_uncertain && (
                <p className="uncertainty-note">
                  Niepewna masa{ingredient.mass_uncertainty_note ? `: ${ingredient.mass_uncertainty_note}` : '.'}
                </p>
              )}
              {ingredient.nutrition_uncertain && (
                <p className="uncertainty-note">
                  Niepewne wartości{ingredient.nutrition_uncertainty_note ? `: ${ingredient.nutrition_uncertainty_note}` : '.'}
                </p>
              )}
              {calculations.ingredients[index] && (
                <p className="ingredient-calculation tabular-nums">
                  {formatNumber(calculations.ingredients[index]?.calories ?? null)} kcal · B{' '}
                  {formatNumber(calculations.ingredients[index]?.protein ?? null)} g · T{' '}
                  {formatNumber(calculations.ingredients[index]?.fat ?? null)} g · W{' '}
                  {formatNumber(calculations.ingredients[index]?.carbohydrates ?? null)} g · WW{' '}
                  {formatNumber(calculations.ingredients[index]?.ww ?? null)} · WBT{' '}
                  {formatNumber(calculations.ingredients[index]?.wbt ?? null)}
                </p>
              )}
              {ingredients.length > 1 && (
                <button
                  className="button button-quiet remove-ingredient"
                  type="button"
                  onClick={() => setIngredients((current) => current.filter((_, itemIndex) => itemIndex !== index))}
                >
                  Usuń składnik
                </button>
              )}
            </fieldset>
          ))}

          <button
            className="button button-secondary add-ingredient"
            type="button"
            onClick={() => setIngredients((current) => [...current, emptyIngredient()])}
            disabled={ingredients.length >= 100}
          >
            + Dodaj składnik
          </button>
          {calculationError && <p role="alert" className="error-message">{calculationError}</p>}
          {error && <p role="alert" className="error-message">{error}</p>}
          <div className="review-actions">
            <button className="button button-secondary" type="button" onClick={() => setStep('describe')}>
              Wróć do opisu
            </button>
            <button className="button button-primary" type="submit" disabled={!complete || submitting}>
              {submitting ? 'Zapisywanie…' : 'Zatwierdź i zapisz posiłek'}
            </button>
          </div>
          {!complete && (
            <p className="muted">Uzupełnij brakującą nazwę, masę i wartości odżywcze każdego składnika.</p>
          )}
        </form>
      )}
    </div>
  )
}

function PhotoPicker({
  purpose,
  source,
  disabled,
  onPick,
}: {
  purpose: 'meal' | 'label'
  source: 'camera' | 'gallery'
  disabled: boolean
  onPick: (
    event: ChangeEvent<HTMLInputElement>,
    purpose: 'meal' | 'label',
    fromGallery: boolean,
  ) => Promise<void>
}) {
  const label = source === 'camera' ? 'Aparat' : 'Galeria'
  return (
    <label className="photo-picker-button">
      {source === 'camera' ? (
        <svg viewBox="0 0 24 24" aria-hidden="true">
          <path d="M4 7h3l1.5-2h7L17 7h3v12H4z" />
          <circle cx="12" cy="13" r="3.5" />
        </svg>
      ) : (
        <svg viewBox="0 0 24 24" aria-hidden="true">
          <rect x="3" y="4" width="18" height="16" rx="2" />
          <circle cx="9" cy="10" r="1.5" />
          <path d="m4 18 5-5 3 3 3-4 5 6" />
        </svg>
      )}
      <span>{label}</span>
      <input
        type="file"
        accept="image/*"
        {...(source === 'camera' ? { capture: 'environment' as const } : {})}
        multiple
        disabled={disabled}
        onChange={(event) => void onPick(event, purpose, source === 'gallery')}
      />
    </label>
  )
}

function PhotoList({
  photos,
  onRemove,
}: {
  photos: PhotoDraft[]
  onRemove: (photo: PhotoDraft) => void
}) {
  if (photos.length === 0) return null
  return (
    <ul className="photo-list">
      {photos.map((photo) => (
        <li key={photo.id}>
          <img src={photo.previewUrl} alt="Podgląd wybranego zdjęcia" />
          <span>{photo.file.name}</span>
          <button className="button button-quiet" type="button" onClick={() => onRemove(photo)}>
            Usuń
          </button>
        </li>
      ))}
    </ul>
  )
}
