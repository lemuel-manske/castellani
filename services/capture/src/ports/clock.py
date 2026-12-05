from collections.abc import Awaitable, Callable
from typing import Protocol


type Sleeper = Callable[[float], Awaitable[None]]


class Clock(Protocol):
    """Returns the current Unix timestamp in seconds."""

    def __call__(self) -> float: ...
