import os

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError


class SmsConfigurationError(Exception):
    pass


class SmsDeliveryError(Exception):
    pass


def send_verification_sms(phone_e164: str, code: str) -> None:
    region = os.getenv("AWS_REGION") or os.getenv("AWS_DEFAULT_REGION")
    if not region:
        raise SmsConfigurationError("AWS_REGION is required for SNS SMS")

    try:
        client = boto3.client(
            "sns",
            region_name=region,
            config=Config(
                connect_timeout=3,
                read_timeout=8,
                retries={"max_attempts": 2, "mode": "standard"},
            ),
        )
        client.publish(
            PhoneNumber=phone_e164,
            Message=f"Your Harbor Health verification code is {code}. It expires in 5 minutes. Never share this code.",
        )
    except (BotoCoreError, ClientError) as exc:
        raise SmsDeliveryError("Amazon SNS could not accept the SMS request") from exc
