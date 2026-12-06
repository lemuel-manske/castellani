from dishka.integrations.fastapi import FromDishka, inject
from fastapi import APIRouter, HTTPException

from utils.types import JSON

from ..runtime import CaptureRuntime
from .routes import HEALTH_CHECK_LIVENESS_PATH, HEALTH_CHECK_READINESS_PATH

router = APIRouter()


@router.get(HEALTH_CHECK_LIVENESS_PATH)
async def live() -> JSON:
    return {"status": "ok"}


@router.get(HEALTH_CHECK_READINESS_PATH)
@inject
async def ready(runtime: FromDishka[CaptureRuntime]) -> JSON:
    if not runtime.ready:
        raise HTTPException(status_code=503, detail="Capture runtime is not ready")

    return {"status": "ok"}
