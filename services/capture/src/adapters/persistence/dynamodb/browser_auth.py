from __future__ import annotations

import asyncio
import hmac
import json
import logging
import time
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, Any

from botocore.exceptions import ClientError
from cryptography.exceptions import InvalidTag

from application.capture.browser_cookies import BrowserCookie, cookie_state
from domain.capture import (
    ADMISSION_CLOSED,
    ADMISSION_OPEN,
    DEFAULT_AUTH_GENERATION,
    AuthContext,
    BrowserAuthConflict,
)
from ports.browser_auth import BrowserAuthCipher, BrowserAuthStore
from ports.clock import Clock

from .error_handling import extract_cancellation_reasons, raise_unless_conditional_failure
from .queries.browser_auth import (
    bind_browser_auth_transaction,
    browser_auth_ciphertext,
    browser_auth_import_ciphertext,
    clean_closed_browser_auth,
    clear_browser_auth_refresh,
    put_browser_auth_import,
    read_browser_auth_item,
    refresh_browser_auth,
    scan_pending_browser_auth,
)
from .queries.task import read_run
from .values import number_from_item, string_from_item

if TYPE_CHECKING:
    from mypy_boto3_dynamodb.client import DynamoDBClient

IMPORT_LIFETIME = 15 * 60

AUTH_LIFETIME = 24 * 60 * 60

RECONCILE_INTERVAL = 10

logger = logging.getLogger(__name__)


class DynamoDBBrowserAuthStore(BrowserAuthStore):
    def __init__(
        self,
        client: DynamoDBClient,
        key: bytes,
        clock: Clock = time.time,
    ) -> None:
        self.client = client
        self.key = key
        self.clock = clock
        self.cipher = BrowserAuthCipher(key)

    async def stage(self, seed_url: str, key: str, cookies: list[BrowserCookie]) -> str:
        now = int(self.clock())
        state = cookie_state(seed_url, cookies, now)

        identity = json.dumps([key, seed_url, state], sort_keys=True).encode()
        reference = hmac.digest(self.key, b"browser-cookie-import\0" + identity, "sha256").hex()

        auth_id = f"import:{reference}"

        def save() -> None:
            if read_browser_auth_item(self.client, auth_id) is not None:
                return

            try:
                put_browser_auth_import(
                    self.client,
                    auth_id,
                    seed_url,
                    self.cipher.encrypt(state),
                    now + IMPORT_LIFETIME,
                )
            except ClientError as error:
                raise_unless_conditional_failure(error)

        await asyncio.to_thread(save)

        return reference

    def bind(
        self,
        archive_id: str,
        reference: str,
        seed_url: str,
        now: float,
    ) -> list[dict[str, Any]]:
        auth_id = f"import:{reference}"

        item = read_browser_auth_item(self.client, auth_id)

        ciphertext = (
            browser_auth_import_ciphertext(item, seed_url, now) if item is not None else None
        )

        if ciphertext is None:
            return []

        return bind_browser_auth_transaction(
            archive_id,
            auth_id,
            ciphertext,
            now,
            now + AUTH_LIFETIME,
        )

    async def load(self, archive_id: str) -> AuthContext:
        def restore() -> AuthContext:
            run = read_run(self.client, archive_id)

            if run is None or "cookieAuth" not in run:
                return AuthContext(generation=DEFAULT_AUTH_GENERATION)

            generation = int(number_from_item(run, "authGeneration"))

            seed_url = string_from_item(run, "seedUrl")
            item = read_browser_auth_item(self.client, f"archive:{archive_id}:{generation}")

            state = None

            if item is not None and number_from_item(item, "expiresAtEpoch") > self.clock():
                ciphertext = browser_auth_ciphertext(item)

                if ciphertext is not None:
                    try:
                        state = self.cipher.decrypt(ciphertext)
                    except InvalidTag:
                        pass

            return AuthContext(generation, state, seed_url)

        return await asyncio.to_thread(restore)

    async def refresh(
        self,
        archive_id: str,
        previous_generation: int,
        cookies: list[BrowserCookie],
    ) -> int:
        def update() -> int:
            run = read_run(self.client, archive_id)

            if (
                not run
                or "cookieAuth" not in run
                or string_from_item(run, "admission") != ADMISSION_OPEN
            ):
                raise BrowserAuthConflict

            now = self.clock()
            state = cookie_state(string_from_item(run, "seedUrl"), cookies, now)
            generation = previous_generation + 1

            if int(number_from_item(run, "authGeneration")) == generation:
                item = read_browser_auth_item(
                    self.client,
                    f"archive:{archive_id}:{generation}",
                )
                ciphertext = browser_auth_ciphertext(item) if item is not None else None

                if ciphertext is not None and state == self.cipher.decrypt(ciphertext):
                    return generation

            try:
                refresh_browser_auth(
                    self.client,
                    archive_id,
                    previous_generation,
                    generation,
                    self.cipher.encrypt(state),
                    now,
                    now + AUTH_LIFETIME,
                )
            except ClientError as error:
                if "ConditionalCheckFailed" in extract_cancellation_reasons(error):
                    raise BrowserAuthConflict from None

                raise

            return generation

        return await asyncio.to_thread(update)

    async def resume(
        self,
        archive_id: str,
        generation: int,
        reactivate: Callable[[str, int], Awaitable[None]],
    ) -> None:
        await reactivate(archive_id, generation)

        def clear() -> None:
            try:
                clear_browser_auth_refresh(self.client, archive_id, generation)
            except ClientError as error:
                raise_unless_conditional_failure(error)

        await asyncio.to_thread(clear)

    async def reconcile(self, reactivate: Callable[[str, int], Awaitable[None]]) -> None:
        while True:
            try:
                cursor = None

                while True:
                    batch = await asyncio.to_thread(
                        scan_pending_browser_auth,
                        self.client,
                        cursor,
                    )

                    for item in batch.get("Items", []):
                        archive_id = string_from_item(item, "archiveId")

                        if string_from_item(item, "admission") == ADMISSION_CLOSED:
                            generation = int(number_from_item(item, "authGeneration"))

                            await asyncio.to_thread(
                                clean_closed_browser_auth,
                                self.client,
                                archive_id,
                                generation,
                            )
                        else:
                            generation = int(number_from_item(item, "authRefreshPending"))

                            await self.resume(archive_id, generation, reactivate)

                    cursor = batch.get("LastEvaluatedKey")

                    if not cursor:
                        break
            except Exception:
                logger.warning("Could not reconcile browser authentication")

            await asyncio.sleep(RECONCILE_INTERVAL)
