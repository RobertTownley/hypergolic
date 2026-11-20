"""System-level endpoints (e.g. opening URLs in the host OS browser)."""

from __future__ import annotations

import webbrowser

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from hypergolic.config.models import Pricing, WorkingHours
from hypergolic.enums import ModelTier
from hypergolic.harness.app.state import get_app
from hypergolic.providers import tier_pricing

router = APIRouter(prefix="/api/system", tags=["system"])


class OpenUrlRequest(BaseModel):
    url: str


class OpenUrlResponse(BaseModel):
    opened: bool


class WorkingHoursConfig(BaseModel):
    windows: list[WorkingHours]
    message: str


class SystemConfig(BaseModel):
    default_model_tier: ModelTier
    truncate_token_threshold: int
    working_hours: WorkingHoursConfig | None = None
    pricing: dict[ModelTier, Pricing]


@router.get("/config", response_model=SystemConfig)
def get_system_config() -> SystemConfig:
    """Return app-level configuration the UI needs at startup."""
    app = get_app()
    return SystemConfig(
        default_model_tier=app.default_model_tier,
        truncate_token_threshold=app.truncate_token_threshold,
        working_hours=(
            None
            if app.working_hours is None
            else WorkingHoursConfig(windows=list(app.working_hours), message=app.working_hours_message)
        ),
        pricing={tier: tier_pricing(tier) for tier in ModelTier},
    )


@router.post("/open-url", response_model=OpenUrlResponse)
def open_url(payload: OpenUrlRequest) -> OpenUrlResponse:
    """Open a URL in the host system's default browser.

    Only http(s) URLs are permitted to prevent the webview from being used
    as a vector for invoking other URL-handler schemes.
    """
    url = payload.url.strip()
    if not (url.startswith("http://") or url.startswith("https://")):
        raise HTTPException(status_code=400, detail="Only http(s) URLs are allowed")
    opened = webbrowser.open(url)
    return OpenUrlResponse(opened=opened)
