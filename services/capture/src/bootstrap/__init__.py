from dishka import AsyncContainer, Provider, Scope, make_async_container

from application.capture.archive_retrieval import ArchiveRetrieval
from capture.runtime import CaptureRuntime
from capture.settings import CaptureSettings

from .providers import (
    ArtifactsProvider,
    MessagingProvider,
    PersistenceProvider,
)


def create_container(settings: CaptureSettings) -> AsyncContainer:
    runtime = Provider(scope=Scope.APP)
    runtime.from_context(CaptureSettings)
    runtime.provide(CaptureRuntime)
    runtime.provide(ArchiveRetrieval)

    return make_async_container(
        MessagingProvider(),
        ArtifactsProvider(),
        PersistenceProvider(),
        runtime,
        context={CaptureSettings: settings},
    )
