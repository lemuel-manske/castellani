from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from domain.capture.package import ArchiveDecisionStore
from topology.buckets import ARCHIVE_ARTIFACTS_BUCKET

from .common import delete_objects_by_prefix
from .keys import archive_prefixes

if TYPE_CHECKING:
    from mypy_boto3_s3.client import S3Client

DELETE_BATCH_SIZE = 1000


class S3DecisionArtifacts(ArchiveDecisionStore):
    def __init__(self, client: S3Client) -> None:
        self.client = client

    async def delete_archive_objects(self, archive_id: str) -> int:
        def delete() -> int:
            return delete_objects_by_prefix(
                self.client,
                ARCHIVE_ARTIFACTS_BUCKET,
                archive_prefixes(archive_id),
            )

        return await asyncio.to_thread(delete)
