from abc import ABC, abstractmethod


class CrawlFinalizer(ABC):
    @abstractmethod
    async def __call__(self, archive_id: str) -> None: ...


class HostRateLimiter(ABC):
    @abstractmethod
    async def wait(self, url: str, attempt_id: str) -> None: ...
