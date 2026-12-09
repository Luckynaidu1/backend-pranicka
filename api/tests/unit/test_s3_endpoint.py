from types import SimpleNamespace
from unittest.mock import Mock

from app.infrastructure.storage import s3


def test_railway_bucket_uses_s3_compatible_endpoint_and_credentials(monkeypatch):
    client = Mock()
    boto3 = SimpleNamespace(client=Mock(return_value=client))
    monkeypatch.setitem(__import__("sys").modules, "boto3", boto3)
    monkeypatch.setattr(
        s3,
        "get_settings",
        lambda: SimpleNamespace(
            AWS_REGION="ap-southeast-2",
            AWS_PROFILE="",
            AWS_ACCESS_KEY_ID="legacy-access",
            AWS_SECRET_ACCESS_KEY="legacy-secret",
            RAILWAY_S3_ENDPOINT_URL="https://object-storage.example.test",
            RAILWAY_S3_REGION="us-west-2",
            RAILWAY_S3_BUCKET="foldable-bento",
            RAILWAY_S3_ACCESS_KEY_ID="railway-access",
            RAILWAY_S3_SECRET_ACCESS_KEY="railway-secret",
        ),
    )
    s3._boto3_client.cache_clear()

    try:
        assert s3._boto3_client("foldable-bento") is client
        boto3.client.assert_called_once_with(
            "s3",
            region_name="us-west-2",
            endpoint_url="https://object-storage.example.test",
            aws_access_key_id="railway-access",
            aws_secret_access_key="railway-secret",
        )
    finally:
        s3._boto3_client.cache_clear()
