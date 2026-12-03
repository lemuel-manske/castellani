from pywb.apps.cli import wayback  # type: ignore[reportMissingTypeStubs]
from pywb.warcserver.http import (  # type: ignore[reportMissingTypeStubs]
    DefaultAdapters,
    PywbHttpAdapter,
)


def run() -> None:
    DefaultAdapters.live_adapter = PywbHttpAdapter(cert_reqs="CERT_REQUIRED")
    DefaultAdapters.remote_adapter = PywbHttpAdapter(cert_reqs="CERT_REQUIRED")

    wayback()


if __name__ == "__main__":
    try:
        run()
    except KeyboardInterrupt:
        pass
