import pytest
from mypy_boto3_s3.client import S3Client

from adapters.artifacts.s3 import S3AuthProfileStore
from application.capture import StoredAuthContexts
from ports.capture import AuthContextStore
from ports.login import AuthProfileCipher, AuthProfileStore, SessionStore

AUTH_PROFILE_KEY = b"0" * 32


@pytest.fixture
def auth_profile_store(s3: S3Client) -> AuthProfileStore:
    return S3AuthProfileStore(s3, AuthProfileCipher(AUTH_PROFILE_KEY))


@pytest.fixture
def auth_contexts(
    session_store: SessionStore,
    auth_profile_store: AuthProfileStore,
) -> AuthContextStore:
    return StoredAuthContexts(sessions=session_store, profiles=auth_profile_store)
