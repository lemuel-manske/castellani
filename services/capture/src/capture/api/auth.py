from fastapi import APIRouter, Request, Response

from ..serialization import auth_wait_json
from .routes import ARCHIVE_AUTH_CONTINUE_PATH, ARCHIVE_AUTH_PATH

router = APIRouter()


@router.get(ARCHIVE_AUTH_PATH, response_model=None)
async def get_auth_wait(archive_id: str, request: Request) -> dict[str, object]:
    service = request.app.state.auth_wait

    wait = await service.read(archive_id)

    return auth_wait_json(wait)


@router.post(ARCHIVE_AUTH_CONTINUE_PATH, response_model=None)
async def continue_without_renewal(archive_id: str, request: Request) -> Response:
    service = request.app.state.auth_wait

    await service.continue_without_renewal(archive_id)

    return Response(status_code=204)
