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


def _settings(**over):
    base = dict(
        AWS_REGION="ap-southeast-2", AWS_PROFILE="", AWS_ACCESS_KEY_ID="", AWS_SECRET_ACCESS_KEY="",
        AWS_S3_BUCKET="aws-bucket", AWS_S3_PREFIX="",
        RAILWAY_S3_ENDPOINT_URL="https://object-storage.example.test", RAILWAY_S3_REGION="auto",
        RAILWAY_S3_BUCKET="foldable-bento", RAILWAY_S3_ACCESS_KEY_ID="a", RAILWAY_S3_SECRET_ACCESS_KEY="b",
    )
    base.update(over)
    return SimpleNamespace(**base)


def test_blank_aws_profile_is_removed_from_environment(monkeypatch):
    boto3 = SimpleNamespace(client=Mock(return_value=Mock()))
    monkeypatch.setitem(__import__("sys").modules, "boto3", boto3)
    monkeypatch.setattr(s3, "get_settings", lambda: _settings())
    monkeypatch.setenv("AWS_PROFILE", "  ")
    monkeypatch.setenv("AWS_DEFAULT_PROFILE", "")
    s3._boto3_client.cache_clear()
    try:
        s3._boto3_client("foldable-bento")
        import os
        assert "AWS_PROFILE" not in os.environ
        assert "AWS_DEFAULT_PROFILE" not in os.environ
    finally:
        s3._boto3_client.cache_clear()


def test_railway_bucket_takes_priority_over_aws_bucket(monkeypatch):
    monkeypatch.setattr(s3, "get_settings", lambda: _settings())
    assert s3._resolve_bucket(s3.get_settings()) == "foldable-bento"
    monkeypatch.setattr(s3, "get_settings", lambda: _settings(RAILWAY_S3_ENDPOINT_URL=""))
    assert s3._resolve_bucket(s3.get_settings()) == "aws-bucket"


def test_aws_path_still_works_without_railway(monkeypatch):
    client = Mock()
    boto3 = SimpleNamespace(client=Mock(return_value=client))
    monkeypatch.setitem(__import__("sys").modules, "boto3", boto3)
    monkeypatch.setattr(s3, "get_settings", lambda: _settings(
        RAILWAY_S3_ENDPOINT_URL="", RAILWAY_S3_BUCKET="", AWS_ACCESS_KEY_ID="k", AWS_SECRET_ACCESS_KEY="s"))
    s3._boto3_client.cache_clear()
    try:
        assert s3._boto3_client("aws-bucket") is client
        boto3.client.assert_called_once_with(
            "s3", region_name="ap-southeast-2", aws_access_key_id="k", aws_secret_access_key="s")
    finally:
        s3._boto3_client.cache_clear()
