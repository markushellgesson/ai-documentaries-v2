"""Cowork browser-automation routes (Spotify upload etc.)."""
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, HTMLResponse
from fastapi.templating import Jinja2Templates
from pathlib import Path

router = APIRouter()
templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))


@router.get("/", response_class=HTMLResponse)
async def cowork_dashboard(request: Request):
    return templates.TemplateResponse(request, "cowork_dashboard.html", {})


@router.get("/episodes/{episode_id}", response_class=HTMLResponse)
async def cowork_episode(request: Request, episode_id: str):
    return templates.TemplateResponse(request, "cowork_episode.html", {"episode_id": episode_id})


@router.get("/new", response_class=HTMLResponse)
async def cowork_new(request: Request):
    return templates.TemplateResponse(request, "cowork_new.html", {})


@router.post("/api/upload/{episode_id}")
async def cowork_upload(episode_id: str, request: Request):
    return JSONResponse({"status": "queued", "episode_id": episode_id})


@router.get("/api/status/{episode_id}")
async def cowork_status(episode_id: str):
    return JSONResponse({"status": "idle", "episode_id": episode_id})
