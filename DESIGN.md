# DESIGN.md — Dzienniczek Bebuś

Zasady wizualne i projektowe interfejsu (spokojny, ciepły monochrom).

## 1. Paleta i tokeny CSS

Motyw automatycznie dostosowuje się do preferencji systemu (`prefers-color-scheme`). Wszystkie kolory w kodzie definiujemy wyłącznie jako tokeny CSS (`src/index.css`), bez twardo zakodowanych wartości hex w komponentach.

### Tryb ciemny (`prefers-color-scheme: dark`)

| Token | Wartość | Przeznaczenie |
|---|---|---|
| `--color-bg` | `#1C1C1A` | Tło główne |
| `--color-surface` | `#262623` | Panele i powierzchnie wtórne |
| `--color-border` | `#3A3A35` | Cienkie linie podziału |
| `--color-text` | `#E6E4DD` | Tekst główny |
| `--color-text-muted` | `#98968E` | Tekst drugorzędny i etykiety |
| `--color-low` | `#C4766A` | Niska glikemia (zawsze z opisem tekstowym) |
| `--color-high` | `#C9A266` | Wysoka glikemia (zawsze z opisem tekstowym) |
| `--color-action-bg` | `#E6E4DD` | Tło głównego przycisku |
| `--color-action-text` | `#1C1C1A` | Tekst głównego przycisku |

### Tryb jasny (`prefers-color-scheme: light`)

| Token | Wartość | Przeznaczenie |
|---|---|---|
| `--color-bg` | `#F4F2EC` | Tło główne |
| `--color-surface` | `#E9E6DE` | Panele i powierzchnie wtórne |
| `--color-border` | `#D4D0C5` | Cienkie linie podziału |
| `--color-text` | `#1C1C1A` | Tekst główny |
| `--color-text-muted` | `#5E5C55` | Tekst drugorzędny i etykiety |
| `--color-low` | `#9A4A3E` | Niska glikemia (przyciemniony dla kontrastu) |
| `--color-high` | `#8A6321` | Wysoka glikemia (przyciemniony dla kontrastu) |
| `--color-action-bg` | `#1C1C1A` | Tło głównego przycisku |
| `--color-action-text` | `#F4F2EC` | Tekst głównego przycisku |

## 2. Kolor wyłącznie ze znaczeniem

- Kolory semantyczne (`--color-low`, `--color-high`) pojawiają się **tylko** wtedy, gdy niosą konkretną informację (np. niski lub wysoki poziom glukozy, błąd połączenia).
- Każdy stan oznaczony kolorem **zawsze** zawiera czytelny opis tekstowy (nigdy samą kropkę ani sam kolor).

## 3. Typografia

- Krój: **Instrument Sans** ładowany lokalnie przez `@fontsource/instrument-sans` (zestawy `latin` i `latin-ext` dla polskich znaków, bez zależności od zewnętrznego CDN).
- Duże wartości liczbowe (kalorie, makro, WW/WBT, glikemia) zawsze z `font-variant-numeric: tabular-nums`.
- Czytelna hierarchia: wyraźny kontrast między etykietą (`--color-text-muted`) a wartością (`--color-text`).

## 4. Dotyk i ergonomia (mobile-first)

- Minimalna wysokość przycisków i elementów klikalnych: **48 px** (`min-height: 48px`).
- Interfejs projektowany pod jedną rękę na telefonie (Android PWA), z prostą, pionową strukturą i wyraźnymi odstępami.

## 5. Czego unikamy (zakazy)

- Brak gradientów, neonów, poświat (`box-shadow` glow) i efektu glassmorphism.
- Brak emoji używanych jako ikony interfejsu.
- Brak siatek identycznych zaokrąglonych kart.
- Brak ozdobnych animacji (np. pulsowania, odbijania, płynnych przejść dekoracyjnych).

## 6. Układ mobilny

- Główny ekran może mieć tylko dolny pasek: „Dziś”, duży centralny przycisk „+” i „Kalendarz”.
- Ekran dodawania ma być zwięzły i przewidywalny na telefonach 360×800. Jedno główne pole tekstowe opisuje posiłek; wybór zdjęć to dwa wiersze (Posiłek i Etykieta), każdy z osobnymi akcjami Aparat i Galeria oraz miniaturami.
- Datę, godzinę i rodzaj posiłku pokazujemy jako klikalne chipy. Chip ma co najmniej 48 px wysokości i nadpisuje dane wywnioskowane przez AI.
- Każda akcja dotykowa, w tym Aparat/Galeria, ma co najmniej 48 px wysokości. Wejście galerii nie może mieć atrybutu `capture`.
- Z EXIF zdjęcia posiłku odczytujemy wyłącznie czas wykonania; pozostałe metadane są usuwane przed wysłaniem.
- Dzień pokazujemy jako dużą liczbę kalorii, czytelne B/T/W oraz mniejsze WW/WBT. Posiłki ustawiamy na osi czasu z widoczną godziną.
- Kalendarz miesięczny ma tydzień zaczynający się od poniedziałku i polskie nazwy miesięcy. Dni z wpisami mają pojedynczą kropkę.
