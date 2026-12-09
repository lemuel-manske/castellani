import os
import time

import boto3

dynamodb = boto3.client(
    "dynamodb",
    endpoint_url=os.environ["CAPTURE_DYNAMODB_ENDPOINT_URL"],
    region_name=os.environ["CAPTURE_AWS_REGION"],
    aws_access_key_id=os.environ["CAPTURE_AWS_ACCESS_KEY_ID"],
    aws_secret_access_key=os.environ["CAPTURE_AWS_SECRET_ACCESS_KEY"],
)

pages = dynamodb.get_paginator("scan").paginate(
    TableName="capture_browser_slots",
    ConsistentRead=True,
    ProjectionExpression="slotId, ownerAttemptId, leaseUntil",
)
slots = {
    int(item["slotId"]["S"]): item
    for page in pages
    for item in page["Items"]
    if "ownerAttemptId" in item and "leaseUntil" in item
}

slot_count = int(os.environ["CAPTURE_BROWSER_SLOT_COUNT"])
now = time.time()
reservations = {
    slot_id: item["ownerAttemptId"]["S"]
    for slot_id, item in slots.items()
    if slot_id < slot_count and float(item["leaseUntil"]["N"]) > now
}

print(f"Vagas ocupadas: {len(reservations)} / {slot_count}\n")
print(f"{'VAGA':<6} {'ESTADO':<9} TENTATIVA")
for slot_id in range(slot_count):
    attempt = reservations.get(slot_id)
    state = "OCUPADA" if attempt else "LIVRE"
    print(f"{slot_id:<6} {state:<9} {attempt or '-'}")
