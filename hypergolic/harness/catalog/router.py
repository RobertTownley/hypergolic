import asyncio

from fastapi import APIRouter

from hypergolic.harness.app.state import get_app
from hypergolic.harness.catalog.builder import build_catalog
from hypergolic.harness.catalog.schemas import BuildingBlock

# Under /api/harness so readonly (spectator) tokens are denied, like the raw
# harness files: prompts and tool source are the harness config itself.
router = APIRouter(prefix="/api/harness/catalog", tags=["harness-catalog"])


@router.get("", response_model=list[BuildingBlock])
async def get_catalog():
    return await asyncio.to_thread(build_catalog, get_app())
