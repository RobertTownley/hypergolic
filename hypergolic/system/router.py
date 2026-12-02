"""System-level endpoints (e.g. opening URLs in the host OS browser)."""

from __future__ import annotations

import webbrowser

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from hypergolic.config.models import Pricing, WorkingHours
from hypergolic.harness.app.state import get_app

router = APIRouter(prefix="/api/system", tags=["system"])


class OpenUrlRequest(BaseModel):
    url: str


class OpenUrlResponse(BaseModel):
    opened: bool


class WorkingHoursConfig(BaseModel):
    windows: list[WorkingHours]
    message: str


class ModelInfo(BaseModel):
    key: str
    label: str
    provider: str
    pricing: Pricing
    is_default: bool


class SystemConfig(BaseModel):
    models: list[ModelInfo]
    truncate_token_threshold: int
    working_hours: WorkingHoursConfig | None = None


@router.get("/config", response_model=SystemConfig)
def get_system_config() -> SystemConfig:
    """Return app-level configuration the UI needs at startup."""
    app = get_app()
    return SystemConfig(
        models=[
            ModelInfo(
                key=m.key,
                label=m.label,
                provider=m.provider.name,
                pricing=m.pricing,
                is_default=m.key == app.default_model,
            )
            for m in app.models
        ],
        truncate_token_threshold=app.truncate_token_threshold,
        working_hours=(
            None
            if app.working_hours is None
            else WorkingHoursConfig(windows=list(app.working_hours), message=app.working_hours_message)
        ),
    )


@router.post("/open-url", response_model=OpenUrlResponse)
def open_url(payload: OpenUrlRequest) -> OpenUrlResponse:
    """Open a URL in the host system's default browser.

    Only http(s) URLs are permitted to prevent the webview from being used
    as a vector for invoking other URL-handler schemes.
    """
    url = payload.url.strip()
    if not (url.startswith(("http://", "https://"))):
        raise HTTPException(status_code=400, detail="Only http(s) URLs are allowed")
    opened = webbrowser.open(url)
    return OpenUrlResponse(opened=opened)
