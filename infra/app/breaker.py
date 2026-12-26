"""The cost breaker. A CloudWatch alarm starts this when one day used a thirtieth of AWS's free compute.

It allows the API no parallel runs at all, so AWS refuses every request before anything costs money.
The website itself stays up. To switch the API on again: scripts/breaker.sh on
"""

import os

import boto3


def handler(event, context):
    boto3.client("lambda").put_function_concurrency(
        FunctionName=os.environ["API_FUNCTION"], ReservedConcurrentExecutions=0)
    print('{"level": "warn", "breaker": "The API is switched off."}')
    return {"api": "off"}
