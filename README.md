# Dzienniczek Bebuś

Polska aplikacja PWA na Androida do śledzenia kalorii, makroskładników, WW/WBT oraz pomiarów glikemii.

- **Backend:** Python 3.13, FastAPI, Pydantic Settings, pytest (SQLAlchemy i Alembic w zależnościach)
- **Frontend:** React, TypeScript, Vite, Tailwind CSS, `vite-plugin-pwa`
- **Produkcja (docelowo):** Debian, Docker, nginx z HTTPS, dostęp przez LAN/WireGuard

## Wymagania lokalne (Windows + PowerShell)

- Python 3.13
- Node.js 20+ oraz npm

## Konfiguracja środowiska

Skopiuj przykładowy plik konfiguracyjny:

```powershell
Copy-Item .env.example .env
```

## Uruchomienie backendu

```powershell
cd backend
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Endpoint sprawdzający stan: `GET http://127.0.0.1:8000/api/health` -> `{"status":"ok"}`.

### Testy backendu

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
pytest
```

## Uruchomienie frontendu

W drugim oknie PowerShell:

```powershell
cd frontend
npm install
npm run dev
```

Vite przekierowuje zapytania `/api` na `http://127.0.0.1:8000` (bez wildcard CORS `*`).

### Build produkcyjny frontendu

```powershell
cd frontend
npm run build
```

## Baza danych i migracje (SQLAlchemy 2.x + SQLite + Alembic)

- **Lokalizacja produkcyjna:** `/app/data/app.db` wewnątrz kontenera (bind mount `./data:/app/data` na serwerze Debian).
- **Konfiguracja:** `DATABASE_URL=sqlite:////app/data/app.db` (bezwzględna ścieżka SQLite; włączone `PRAGMA foreign_keys=ON`, `PRAGMA busy_timeout=5000`, `PRAGMA journal_mode=WAL` oraz `PRAGMA synchronous=NORMAL` dla plików baz danych).
- **Model `User`:** tabela `users` (`id`, `username` unikalny + indeks `ix_users_username`, `password_hash`, `display_name`, `has_health_flag`, `created_at`, `updated_at`, `is_active` + indeks `ix_users_is_active`, `is_admin`). Bez automatycznie wyliczanych celów zdrowotnych/kalorycznych.
- **Migracje:** wersjonowane w `backend/alembic/versions/` (`render_as_batch=True` dla SQLite). Aplikacja **nie** używa `create_all()` jako zamiennika migracji produkcyjnych.

### Dziennik posiłków

Zalogowany użytkownik może dodawać, przeglądać, edytować i usuwać posiłki z wieloma składnikami oraz przeglądać dziennik według daty. Każdy posiłek jest przypisany do użytkownika, a odczyt, edycja i usuwanie są ograniczone do właściciela. Operacje zapisu wymagają istniejącego tokenu CSRF.

Wartości odżywcze składnika są liczone po stronie backendu jako wartość na 100 g × masa / 100. Backend sumuje składniki, posiłki i dzień z użyciem arytmetyki dziesiętnej; obliczenia przesłane przez klienta są ignorowane. API:

- `GET /api/meals` — dzisiejszy dziennik według strefy czasowej aplikacji;
- `GET /api/meals?date=YYYY-MM-DD` — dziennik wybranego dnia;
- `GET /api/meals/{id}` — szczegóły posiłku;
- `POST /api/meals`, `PUT /api/meals/{id}`, `DELETE /api/meals/{id}` — operacje wymagające zalogowania i CSRF.
- `POST /api/meals/recognize` — propozycja składników z opisu i/lub zdjęć; wymaga logowania i CSRF, nie zapisuje posiłku;
- `POST /api/meals/calculate` — deterministyczne przeliczenie wartości w podglądzie.
- Migracja `0005_add_meal_time` dodaje obowiązkową godzinę posiłku `meal_time` (format `HH:MM`);
  istniejącym wpisom przypisywana jest godzina `12:00`.

Rozpoznawanie używa `GROQ_API_KEY` i `GROQ_VISION_MODEL` z `.env`. Zdjęcia są zmniejszane, obracane zgodnie z orientacją i zapisywane bez EXIF przed wysłaniem; nie są przechowywane w bazie ani na dysku. Z fotografii posiłku odczytywana jest przed kompresją wyłącznie data wykonania; do serwera przesyłana jest tylko ta data, nie pozostałe EXIF. Zdjęcia etykiet nie wpływają na czas posiłku. Opis i zdjęcia trafiają do Groq dopiero po ręcznym wybraniu „Rozpoznaj posiłek”. Wymagane jest potwierdzenie, że zdjęcia nie zawierają danych medycznych ani osobowych. Opisy zawierające wykryte dane medyczne są odrzucane przed wysłaniem.

Do rozpoznawania trafia też aktualny czas `Europe/Warsaw`; model odczytuje z opisu datę, godzinę, rodzaj i gramaturę. Backend waliduje wynik. Priorytet czasu: ręczna zmiana, czas z tekstu, czas zdjęcia posiłku, bieżący czas. Przyszłe daty są odrzucane.

Frontend sprawdza aktualizacje PWA na starcie, po powrocie do aplikacji i co godzinę. Nowy service worker przejmuje klientów, ale widok przeładowuje się dopiero po zamknięciu formularza, aby nie utracić niezapisanego wpisu. `index.html` i `sw.js` są serwowane z `Cache-Control: no-cache`.

Propozycja AI jest wyłącznie podglądem. Użytkownik może poprawić składniki, gramaturę i wartości na 100 g, a zapis następuje dopiero po zatwierdzeniu. Jawnie podana masa jest zachowywana; przy masie całej wieloskładnikowej porcji proporcje składników są oznaczone jako szacowane. Wartości etykiety są konwertowane na 100 g tylko wtedy, gdy znana jest podstawa i masa/gęstość; w przeciwnym razie wymagają ręcznego uzupełnienia.
Lokalny katalog rozpoznaje jedynie jawnie zdefiniowane fixture i zawsze zwraca backendowe provenance. Dane przekazane przez użytkownika w wiadomości nie są automatycznie oznaczane jako oficjalne; UI wyświetla market, wariant, masę porcji i status weryfikacji. Rekordy z bazy mogą być użyte przed estymacją AI, ale brak wiarygodnego dopasowania nadal oznacza wynik jako „Szacunek AI”. Groq działa z temperaturą `0` i `top_p=1`; seed nie jest deklarowany jako gwarancja identycznej odpowiedzi dostawcy.
Zapisany posiłek można skorygować w edycji przez procent zjedzonej porcji lub masę zjedzoną. Opcjonalnie można przesłać dwa zdjęcia — przed i po jedzeniu — a backend poprosi Groq o estymację proporcji zjedzonej masy. Zdjęcia są anonimizowane i nie są zapisywane; wynik zawsze jest propozycją do potwierdzenia przez użytkownika, a końcowe makro, WW i WBT liczy backend.

WW i WBT są liczone przez backend według wzorów projektu: `WW = węglowodany / 10`, `WBT = (białko * 4 + tłuszcz * 9) / 100`. Do WW używana jest wartość węglowodanów z etykiety UE bez ponownego odejmowania błonnika.

Migracja `0003_create_meals` dodała tabele posiłków i składników, a `0004_add_ingredient_provenance` dodaje pochodzenie i niepewność danych; istniejące konta i posiłki pozostają zachowane.

### Kopia zapasowa przed migracją produkcyjną (Debian)

```bash
mkdir -p backups
cp -a ./data/app.db "backups/app.db.$(date +%Y%m%d-%H%M%S).bak"
# W trybie WAL bezpieczniej wykonać też online backup przez sqlite3 (jeśli dostępny):
# sqlite3 ./data/app.db ".backup 'backups/app.db.$(date +%Y%m%d-%H%M%S).bak'"
```

### Wykonanie migracji

W kontenerze produkcyjnym (dopiero po wykonaniu kopii zapasowej):

```bash
docker compose exec app alembic upgrade head
```

Lokalnie (na własnej bazie testowej w `.env` lub zmiennej środowiskowej):

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
$env:DATABASE_URL = "sqlite:///C:/sciezka/do/testowej.db"
alembic upgrade head
```

### Testy bazy danych (izolowane)

Testy automatycznie używają tymczasowego pliku SQLite z `pytest` (`tmp_path`) i mają blokadę przed użyciem produkcyjnej bazy `/app/data/app.db`:

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
pytest -v
```

## Zasady projektu

- Reguły domenowe, bezpieczeństwa i architektury: [AGENTS.md](./AGENTS.md)
- Zasady wizualne i tokeny motywu: [DESIGN.md](./DESIGN.md)
- Wdrożenie (Docker, nginx, HTTPS, Android CA): [deploy/README.md](./deploy/README.md)
