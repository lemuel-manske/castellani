import asyncio
from abc import ABC, abstractmethod


class Processor(ABC):
    """A simple Event processor."""

    @abstractmethod
    async def run(self, ready: asyncio.Event | None = None) -> None: ...
