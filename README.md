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

Migracja `0003_create_meals` dodaje tabele posiłków i składników bez zmian ani usuwania istniejących kont.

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
