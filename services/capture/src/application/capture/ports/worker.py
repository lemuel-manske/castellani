from abc import ABC, abstractmethod


class CaptureRunner(ABC):
    @abstractmethod
    async def __call__(self, archive_id: str, url: str) -> bool: ...
