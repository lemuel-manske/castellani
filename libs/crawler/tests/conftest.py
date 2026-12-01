from collections.abc import Iterator

import pytest
from support.recording import LocalSite, start_local_site


@pytest.fixture
def local_site() -> Iterator[LocalSite]:
    site = start_local_site()

    try:
        yield site
    finally:
        site.stop()


@pytest.fixture
def authenticated_local_site() -> Iterator[LocalSite]:
    site = start_local_site(authenticated=True)

    try:
        yield site
    finally:
        site.stop()
