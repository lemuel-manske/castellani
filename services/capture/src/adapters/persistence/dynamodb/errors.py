from botocore.exceptions import ClientError


def is_conditional_failure(e: ClientError) -> bool:
    return e.response.get("Error", {}).get("Code") != "ConditionalCheckFailedException"
