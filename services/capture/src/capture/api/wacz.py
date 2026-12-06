from dishka.integrations.fastapi import FromDishka, inject
from fastapi import APIRouter, Request
from fastapi.responses import Response, StreamingResponse

from application.capture.archive_retrieval import ArchiveRetrieval
from domain.capture import WACZObject
from utils.http import desserialize_etag, desserialize_range, serialize_last_modified
from utils.problem import problem

from .routes import ARCHIVE_WACZ_PATH

router = APIRouter()


@router.get(ARCHIVE_WACZ_PATH)
@inject
async def get_wacz(
    archive_id: str,
    request: Request,
    retrieval: FromDishka[ArchiveRetrieval],
) -> Response:
    result = await read_wacz(archive_id, request, retrieval, metadata_only=False)

    if result is None:
        return problem(
            404,
            "wacz-not-found",
            "WACZ Not Found",
            "No published WACZ exists for this archive.",
        )

    if result.body is None:
        return problem(
            500,
            "internal",
            "Internal Server Error",
            "WACZ body is unavailable.",
        )

    return StreamingResponse(
        result.body,
        status_code=status_code(result),
        media_type="application/wacz",
        headers=wacz_headers(result),
    )


@router.head(ARCHIVE_WACZ_PATH)
@inject
async def head_wacz(
    archive_id: str,
    request: Request,
    retrieval: FromDishka[ArchiveRetrieval],
) -> Response:
    result = await read_wacz(archive_id, request, retrieval, metadata_only=True)

    if result is None:
        return problem(
            404,
            "wacz-not-found",
            "WACZ Not Found",
            "No published WACZ exists for this archive.",
        )

    return Response(
        status_code=status_code(result),
        media_type="application/wacz",
        headers=wacz_headers(result),
    )


async def read_wacz(
    archive_id: str,
    request: Request,
    retrieval: ArchiveRetrieval,
    metadata_only: bool,
) -> WACZObject | None:
    range_header = request.headers.get("Range")
    etag_header = request.headers.get("If-None-Match")

    range_ = desserialize_range(range_header) if range_header else None
    etag = desserialize_etag(etag_header) if etag_header else None

    result = await retrieval.read_wacz(
        archive_id,
        range_=range_,
        fingerprint=etag,
        metadata_only=metadata_only,
    )

    return result


def status_code(result: WACZObject) -> int:
    return 206 if result.partial else 200


def wacz_headers(result: WACZObject) -> dict[str, str]:
    content_length = str(result.content_length)

    headers = {
        "Accept-Ranges": "bytes",
        "Content-Length": content_length,
        "ETag": result.fingerprint,
    }

    if result.last_modified is not None:
        headers["Last-Modified"] = serialize_last_modified(result.last_modified)

    start = result.start
    end = result.end

    if result.partial and start is not None and end is not None:
        headers["Content-Length"] = str(end - start + 1)
        headers["Content-Range"] = f"bytes {start}-{end}/{content_length}"

    return headers
