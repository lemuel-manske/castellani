from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from dishka import AsyncContainer
from dishka.integrations.fastapi import setup_dishka
from fastapi import FastAPI

from bootstrap import create_container
from domain.capture import InvalidArchiveCursor, WACZRangeNotSatisfiable, wacz

from ..runtime import CaptureRuntime
from ..settings import CaptureSettings
from .health import router as health_router
from .metadata import router as metadata_router
from .problem import handle_archive_error
from .wacz import router as wacz_router


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    container: AsyncContainer = app.state.dishka_container

    try:
        runtime = await container.get(CaptureRuntime)

        await runtime.start()

        try:
            yield
        finally:
            await runtime.stop()
    finally:
        await container.close()


def app() -> FastAPI:
    application = FastAPI(title="Castellani Capture", lifespan=lifespan)

    setup_dishka(create_container(CaptureSettings.from_environment()), application)

    application.add_exception_handler(InvalidArchiveCursor, handle_archive_error)
    application.add_exception_handler(wacz.WACZRangeNotSatisfiable, handle_archive_error)

    application.include_router(metadata_router)
    application.include_router(wacz_router)
    application.include_router(health_router)

    return application
