from fastapi import APIRouter, HTTPException, Request

from utils.types import JSON

from ..runtime import CaptureRuntime

from .routes import HEALTH_CHECK_LIVENESS_PATH, HEALTH_CHECK_READINESS_PATH

router = APIRouter()


@router.get(HEALTH_CHECK_LIVENESS_PATH)
async def live() -> JSON:
    return {"status": "ok"}


@router.get(HEALTH_CHECK_READINESS_PATH)
async def ready(request: Request) -> JSON:
    runtime: CaptureRuntime = request.app.state.runtime

    if not runtime.ready:
        raise HTTPException(status_code=503, detail="Capture runtime is not ready")

    return {"status": "ok"}
