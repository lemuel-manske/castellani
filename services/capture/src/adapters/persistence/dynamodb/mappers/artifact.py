from typing import Any

from domain.capture import ArtifactReference, artifacts


def artifact_attribute(artifact: artifacts.ArtifactReference) -> dict[str, Any]:
    values: dict[str, Any] = {
        "bucket": {"S": artifact.bucket},
        "key": {"S": artifact.key},
        "sha256": {"S": artifact.sha256},
        "sizeBytes": {"N": str(artifact.size_bytes)},
    }

    return {"M": values}
