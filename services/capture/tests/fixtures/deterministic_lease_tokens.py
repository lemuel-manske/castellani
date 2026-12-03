from itertools import count

import pytest

from adapters.persistence.dynamodb import utils


@pytest.fixture(autouse=True)
def deterministic_lease_tokens(monkeypatch: pytest.MonkeyPatch) -> None:
    tokens = count(1)

    monkeypatch.setattr(
        utils,
        "new_lease_token",
        lambda: f"lease-{next(tokens)}",
    )
