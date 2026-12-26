"""Creates the table in a local DynamoDB and fills it with the demo data. Never used on AWS.

Set AWS_ENDPOINT_URL_DYNAMODB to the local database. Demo logins need Amazon Cognito, so a local copy
serves the public part of the API: treatments, dentists, free times and open jobs.
"""

import os
import random
import sys
import time

import boto3
from botocore.exceptions import BotoCoreError, ClientError

import db
import seed


def main() -> None:
    if not os.environ.get("AWS_ENDPOINT_URL_DYNAMODB", "").startswith("http://"):
        sys.exit("Refusing to run without a local AWS_ENDPOINT_URL_DYNAMODB.")
    client, name = boto3.client("dynamodb"), os.environ["TABLE_NAME"]
    for _ in range(60):
        try:
            client.list_tables()
            break
        except (BotoCoreError, ClientError):
            time.sleep(1)
    text = [{"AttributeName": key, "AttributeType": "S"} for key in ("PK", "SK", "GSI1PK", "GSI1SK")]
    def keys(first, second):
        return [{"AttributeName": first, "KeyType": "HASH"}, {"AttributeName": second, "KeyType": "RANGE"}]
    client.create_table(TableName=name, BillingMode="PAY_PER_REQUEST", AttributeDefinitions=text,
                        KeySchema=keys("PK", "SK"), GlobalSecondaryIndexes=[{
                            "IndexName": "GSI1", "Projection": {"ProjectionType": "ALL"},
                            "KeySchema": keys("GSI1PK", "GSI1SK")}])
    items, _ = seed.rows(random.Random(str(db.today())), db.today())
    with db.table().batch_writer() as batch:
        for item in items:
            batch.put_item(Item=item)
    print(f"Wrote {len(items)} items to {name}")


if __name__ == "__main__":
    main()
