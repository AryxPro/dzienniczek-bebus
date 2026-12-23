from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse

from app.api.auth import router as auth_router
from app.api.health import router as health_router
from app.api.meals import router as meals_router
from app.api.recognition import router as recognition_router
from app.config import get_settings

settings = get_settings()


@asynccontextmanager
async def lifespan(application: FastAPI):
    settings_provider = application.dependency_overrides.get(get_settings, get_settings)
    settings_provider().validate_runtime_secrets()
    yield


app = FastAPI(title=settings.app_name, lifespan=lifespan)
app.include_router(health_router, prefix="/api")
app.include_router(auth_router, prefix="/api")
app.include_router(meals_router, prefix="/api")
app.include_router(recognition_router, prefix="/api")


def _resolve_static_dir() -> Path | None:
    if settings.static_dir:
        candidate = Path(settings.static_dir)
        return candidate.resolve() if candidate.is_dir() else None
    default_candidate = Path(__file__).resolve().parent.parent / "static"
    if default_candidate.is_dir():
        return default_candidate.resolve()
    return None


STATIC_DIR = _resolve_static_dir()

if STATIC_DIR is not None:
    INDEX_FILE = STATIC_DIR / "index.html"

    @app.get("/{full_path:path}", include_in_schema=False)
    def serve_spa(full_path: str) -> FileResponse:
        if full_path == "api" or full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not Found")

        if full_path:
            target = (STATIC_DIR / full_path).resolve()
            if target.is_relative_to(STATIC_DIR) and target.is_file():
                if target.name in {"index.html", "sw.js"}:
                    return FileResponse(target, headers={"Cache-Control": "no-cache"})
                return FileResponse(target)

        if INDEX_FILE.is_file():
            return FileResponse(INDEX_FILE, headers={"Cache-Control": "no-cache"})
        raise HTTPException(status_code=404, detail="Not Found")
