from dishka import AsyncContainer, Provider, Scope, make_async_container

from capture.runtime import CaptureRuntime
from capture.settings import CaptureSettings

from .providers import (
    ApplicationProvider,
    ArtifactsProvider,
    MessagingProvider,
    PersistenceProvider,
)


def create_container(settings: CaptureSettings) -> AsyncContainer:
    runtime = Provider(scope=Scope.APP)
    runtime.from_context(CaptureSettings)
    runtime.provide(CaptureRuntime)

    return make_async_container(
        MessagingProvider(),
        ArtifactsProvider(),
        PersistenceProvider(),
        ApplicationProvider(),
        runtime,
        context={CaptureSettings: settings},
    )
