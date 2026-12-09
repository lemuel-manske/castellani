from fastapi import Request
from fastapi.responses import Response

from domain.capture import WACZRangeNotSatisfiable
from utils.problem import problem


async def handle_archive_error(_: Request, error: Exception) -> Response:
    if isinstance(error, WACZRangeNotSatisfiable):
        return problem(
            416,
            "range-not-satisfiable",
            "Range Not Satisfiable",
            "The requested byte range is outside the published WACZ.",
            headers={"Content-Range": f"bytes */{error.content_length}"},
        )

    raise error
