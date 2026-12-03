import hmac

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import ValidationError

from domain.capture import BrowserAuthConflict

from .models import (
    BrowserAuthInput,
    RefreshBrowserAuthInput,
    StageBrowserAuthInput,
)
from .routes import BROWSER_AUTH_IMPORT_PATH, BROWSER_AUTH_REFRESH_PATH

router = APIRouter()


@router.post(BROWSER_AUTH_IMPORT_PATH)
async def stage_browser_auth(request: Request) -> dict[str, str]:
    data = await read_browser_auth_input(request, StageBrowserAuthInput)

    try:
        reference = await request.app.state.runtime.browser_auth.stage(
            data.seedUrl,
            data.idempotencyKey,
            data.cookies,
        )
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail="Invalid browser cookies or site scope.",
        ) from None

    return {"authImportId": reference}


@router.put(BROWSER_AUTH_REFRESH_PATH)
async def refresh_browser_auth(archive_id: str, request: Request) -> Response:
    data = await read_browser_auth_input(request, RefreshBrowserAuthInput)
    runtime = request.app.state.runtime

    try:
        generation = await runtime.browser_auth.refresh(
            archive_id,
            data.authGeneration,
            data.cookies,
        )
    except BrowserAuthConflict:
        raise HTTPException(
            status_code=409,
            detail="Archive is closed or authentication has changed.",
        ) from None
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail="Invalid browser cookies or site scope.",
        ) from None

    await runtime.browser_auth.resume(
        archive_id,
        generation,
        runtime.browser_auth_tasks.reactivate_waiting,
    )

    return Response(status_code=204)


async def read_browser_auth_input[Input: BrowserAuthInput](
    request: Request,
    schema: type[Input],
) -> Input:
    token = request.app.state.runtime.settings.browser_auth_token
    supplied = request.headers.get("Authorization", "")

    if not token or not hmac.compare_digest(
        supplied.encode(),
        f"Bearer {token}".encode(),
    ):
        raise HTTPException(
            status_code=403,
            detail="Browser authentication is unavailable.",
        )

    body = bytearray()

    async for chunk in request.stream():
        if len(body) + len(chunk) > 128 * 1024:
            raise HTTPException(
                status_code=413,
                detail="Browser session is too large.",
            )

        body.extend(chunk)

    try:
        return schema.model_validate_json(body)
    except ValidationError:
        raise HTTPException(
            status_code=400,
            detail="Invalid browser session.",
        ) from None
