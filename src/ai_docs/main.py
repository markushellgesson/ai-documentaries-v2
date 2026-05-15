"""FastAPI application entry point."""
import asyncio
from contextlib import asynccontextmanager
import structlog
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pathlib import Path

from .config import get_settings
from .db import Database

log = structlog.get_logger()

_db: Database = None


def get_db() -> Database:
    return _db


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _db
    settings = get_settings()
    _db = Database(settings.db_path)
    await _db.init()
    log.info("app.startup", db=settings.db_path)
    yield
    log.info("app.shutdown")


app = FastAPI(title="AI Documentaries", lifespan=lifespan)

# Mount static files
static_dir = Path(__file__).parent / "web" / "static"
static_dir.mkdir(parents=True, exist_ok=True)
app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

# Register routes
from .web.routes import router as main_router
from .web.cowork_routes import router as cowork_router

app.include_router(main_router)
app.include_router(cowork_router, prefix="/cowork")
