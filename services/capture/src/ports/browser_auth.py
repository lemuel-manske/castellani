from __future__ import annotations

import json
import os
from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, Any

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from domain.capture import AuthContext

if TYPE_CHECKING:
    from application.capture.browser_cookies import BrowserCookie

NONCE_BYTES = 12

KEY_ENCODING = "utf-8"


class BrowserAuthStore(ABC):
    @abstractmethod
    async def load(self, archive_id: str) -> AuthContext: ...

    @abstractmethod
    async def stage(
        self,
        seed_url: str,
        key: str,
        cookies: list[BrowserCookie],
    ) -> str: ...

    @abstractmethod
    def bind(
        self,
        archive_id: str,
        reference: str,
        seed_url: str,
        now: float,
    ) -> list[dict[str, Any]]: ...

    @abstractmethod
    async def refresh(
        self,
        archive_id: str,
        previous_generation: int,
        cookies: list[BrowserCookie],
    ) -> int: ...

    @abstractmethod
    async def resume(
        self,
        archive_id: str,
        generation: int,
        reactivate: Callable[[str, int], Awaitable[None]],
    ) -> None: ...

    @abstractmethod
    async def reconcile(
        self,
        reactivate: Callable[[str, int], Awaitable[None]],
    ) -> None: ...


class BrowserAuthCipher:
    def __init__(self, key: bytes) -> None:
        self.aead = AESGCM(key)

    def encrypt(self, state: dict[str, Any]) -> bytes:
        nonce = os.urandom(NONCE_BYTES)
        payload = json.dumps(
            state,
            separators=(",", ":"),
            sort_keys=True,
        ).encode(KEY_ENCODING)

        return nonce + self.aead.encrypt(nonce, payload, None)

    def decrypt(self, ciphertext: bytes) -> dict[str, Any]:
        payload = self.aead.decrypt(
            ciphertext[:NONCE_BYTES],
            ciphertext[NONCE_BYTES:],
            None,
        )

        result: dict[str, Any] = json.loads(payload.decode(KEY_ENCODING))

        return result
