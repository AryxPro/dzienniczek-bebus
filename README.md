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

## Zasady projektu

- Reguły domenowe, bezpieczeństwa i architektury: [AGENTS.md](./AGENTS.md)
- Zasady wizualne i tokeny motywu: [DESIGN.md](./DESIGN.md)
- Wdrożenie (Docker, nginx, HTTPS, Android CA): [deploy/README.md](./deploy/README.md)
