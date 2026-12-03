from dataclasses import dataclass
from os import getenv
from pathlib import Path

from config.environment import (
    CAPTURE_ALLOW_PRIVATE_NETWORKS,
    CAPTURE_ARTIFACT_DIRECTORY,
    CAPTURE_AWS_ACCESS_KEY_ID,
    CAPTURE_AWS_REGION,
    CAPTURE_AWS_SECRET_ACCESS_KEY,
    CAPTURE_BROWSER_AUTH_TOKEN,
    CAPTURE_BROWSER_SLOT_COUNT,
    CAPTURE_DYNAMODB_ENDPOINT_URL,
    CAPTURE_HOST_REQUEST_INTERVAL_SECONDS,
    CAPTURE_LEASE_DURATION_SECONDS,
    CAPTURE_OUTBOX_LEASE_SECONDS,
    CAPTURE_OUTBOX_POLL_SECONDS,
    CAPTURE_OUTBOX_RETRY_SECONDS,
    CAPTURE_RABBITMQ_URL,
    CAPTURE_S3_ENDPOINT_URL,
    a_path,
    boolean,
    browser_auth_key,
    nonnegative_float,
    positive_float,
    positive_int,
    required,
)

DEFAULT_LEASE_DURATION = 60.0
DEFAULT_BROWSER_SLOT_COUNT = 10
DEFAULT_HOST_REQUEST_INTERVAL = 1.0
DEFAULT_OUTBOX_LEASE_DURATION = 30.0
DEFAULT_OUTBOX_POLL_INTERVAL = 0.5
DEFAULT_OUTBOX_RETRY_DELAY = 5.0
DEFAULT_ALLOW_PRIVATE_NETWORKS = False
DEFAULT_ARTIFACT_DIRECTORY = "/tmp/castellani/capture"
DEFAULT_PACKAGES_DIRECTORY = "/tmp/castellani/capture/packages"


@dataclass(frozen=True)
class CaptureSettings:
    """Runtime configuration for one Capture service process."""

    aws_region: str
    aws_access_key_id: str
    aws_secret_access_key: str

    dynamodb_endpoint_url: str
    rabbitmq_url: str
    s3_endpoint_url: str

    browser_auth_key: bytes

    browser_slot_count: int = DEFAULT_BROWSER_SLOT_COUNT
    host_request_interval: float = DEFAULT_HOST_REQUEST_INTERVAL

    lease_duration: float = DEFAULT_LEASE_DURATION

    outbox_lease_duration: float = DEFAULT_OUTBOX_LEASE_DURATION
    outbox_poll_interval: float = DEFAULT_OUTBOX_POLL_INTERVAL
    outbox_retry_delay: float = DEFAULT_OUTBOX_RETRY_DELAY

    artifact_directory: Path = Path(DEFAULT_ARTIFACT_DIRECTORY)
    packages_directory: Path = Path(DEFAULT_PACKAGES_DIRECTORY)

    allow_private_networks: bool = DEFAULT_ALLOW_PRIVATE_NETWORKS
    browser_auth_token: str = ""

    @classmethod
    def from_environment(cls) -> "CaptureSettings":
        artifact_dir = a_path(
            CAPTURE_ARTIFACT_DIRECTORY,
            DEFAULT_ARTIFACT_DIRECTORY,
        )

        return cls(
            aws_region=required(CAPTURE_AWS_REGION),
            aws_access_key_id=required(CAPTURE_AWS_ACCESS_KEY_ID),
            aws_secret_access_key=required(CAPTURE_AWS_SECRET_ACCESS_KEY),
            dynamodb_endpoint_url=required(CAPTURE_DYNAMODB_ENDPOINT_URL),
            rabbitmq_url=required(CAPTURE_RABBITMQ_URL),
            s3_endpoint_url=required(CAPTURE_S3_ENDPOINT_URL),
            browser_auth_key=browser_auth_key(),
            browser_slot_count=positive_int(
                CAPTURE_BROWSER_SLOT_COUNT,
                DEFAULT_BROWSER_SLOT_COUNT,
            ),
            host_request_interval=nonnegative_float(
                CAPTURE_HOST_REQUEST_INTERVAL_SECONDS,
                DEFAULT_HOST_REQUEST_INTERVAL,
            ),
            lease_duration=positive_float(
                CAPTURE_LEASE_DURATION_SECONDS,
                DEFAULT_LEASE_DURATION,
            ),
            outbox_lease_duration=positive_float(
                CAPTURE_OUTBOX_LEASE_SECONDS,
                DEFAULT_OUTBOX_LEASE_DURATION,
            ),
            outbox_poll_interval=positive_float(
                CAPTURE_OUTBOX_POLL_SECONDS,
                DEFAULT_OUTBOX_POLL_INTERVAL,
            ),
            outbox_retry_delay=positive_float(
                CAPTURE_OUTBOX_RETRY_SECONDS,
                DEFAULT_OUTBOX_RETRY_DELAY,
            ),
            artifact_directory=artifact_dir,
            packages_directory=Path(artifact_dir) / "packages",
            allow_private_networks=boolean(CAPTURE_ALLOW_PRIVATE_NETWORKS),
            browser_auth_token=getenv(CAPTURE_BROWSER_AUTH_TOKEN, ""),
        )
