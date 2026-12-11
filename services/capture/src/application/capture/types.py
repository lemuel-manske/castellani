import asyncio
from typing import Protocol


class Processor(Protocol):
    async def run(self, ready: asyncio.Event | None = None) -> None: ...
