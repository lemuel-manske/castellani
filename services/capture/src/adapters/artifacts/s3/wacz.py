from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

from domain.capture import ArtifactReference, WACZObject, WACZRangeNotSatisfiable
from domain.capture.archive import WACZArtifactsStore
from utils.io import stream_body

if TYPE_CHECKING:
    from mypy_boto3_s3.client import S3Client


def parse_range(range_: tuple[int, int | None], length: int) -> tuple[int, int] | None:
    start, end = range_

    if start < 0 or (end is not None and end < start):
        return None

    if end is None or end >= length:
        end = length - 1

    return (start, end)


class S3WACZArtifacts(WACZArtifactsStore):
    def __init__(self, client: S3Client) -> None:
        self.client = client

    async def read_wacz(
        self,
        reference: ArtifactReference,
        range_: tuple[int, int | None] | None,
        fingerprint: str | None = None,
        metadata_only: bool = False,
    ) -> WACZObject:
        request: dict[str, Any] = {
            "Bucket": reference.bucket,
            "Key": reference.key,
        }

        def read_raw():
            head = self.client.head_object(**request)

            object_fingerpint = str(head["ETag"])
            content_length = int(head["ContentLength"])

            last_modified = head.get("LastModified")

            return object_fingerpint, content_length, last_modified

        def read() -> WACZObject:
            object_fingerpint, content_length, last_modified = read_raw()

            valid_fingerprint = fingerprint is None or fingerprint == object_fingerpint

            requested = (
                parse_range(range_, content_length) if range_ and valid_fingerprint else None
            )

            if requested is None:
                body = None if metadata_only else self.client.get_object(**request)["Body"]

                return WACZObject(
                    content_length=content_length,
                    fingerprint=object_fingerpint,
                    partial=False,
                    body=stream_body(body) if body else None,
                    last_modified=last_modified,
                )

            start, end = requested

            if start >= content_length or start < 0:
                raise WACZRangeNotSatisfiable(content_length)

            end = min(end, content_length - 1)

            body = None

            if not metadata_only:
                body = self.client.get_object(
                    **request,
                    Range=f"bytes={start}-{end}",
                )["Body"]

            return WACZObject(
                start=start,
                end=end,
                content_length=content_length,
                fingerprint=object_fingerpint,
                partial=True,
                body=stream_body(body) if body else None,
                last_modified=last_modified,
            )

        return await asyncio.to_thread(read)
