import asyncio
from collections.abc import Awaitable, Callable, Coroutine
from functools import partial
from typing import Any, ParamSpec, TypeVar

P = ParamSpec("P")
T = TypeVar("T")


async def complete_before_cancellation(operation: Awaitable[T]) -> T:
    """
    Wait for the operation to finish before propagating cancellation.
    """

    task = asyncio.ensure_future(operation)

    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        try:
            await task
        except Exception:
            pass
        raise


def awaitable(func: Callable[P, T]) -> Callable[P, Coroutine[None, None, T]]:
    """
    Wraps a function in an awaitable callable.
    """

    async def wrapper(*args: P.args, **kwargs: P.kwargs) -> T:
        return await asyncio.to_thread(partial(func, *args, **kwargs))

    return wrapper


def noop(*args: Any, **kwargs: Any) -> None:
    """A no-op error handler."""

    _args = args
    _kwargs = kwargs

    pass
