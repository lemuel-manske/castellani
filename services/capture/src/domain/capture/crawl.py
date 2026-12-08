from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..roles import ValueObject
from .url import URL, InvalidURL


@dataclass(frozen=True)
class CrawlScope(ValueObject):
    origins: frozenset[str]

    @classmethod
    def from_seed(
        cls,
        seed: URL,
        allowed_origins: tuple[str, ...] = (),
    ) -> CrawlScope:
        origins = (seed.origin(), *(URL.of(origin).origin() for origin in allowed_origins))

        return cls(frozenset(origins))

    def contains(self, raw_url: str) -> bool:
        try:
            return URL.of(raw_url).origin() in self.origins
        except InvalidURL:
            return False

    def __eq__(self, other: Any) -> bool:
        if not isinstance(other, CrawlScope):
            return False

        return self.origins == other.origins
