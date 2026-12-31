from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "expense-platform-core"
    environment: str = Field(default="local", pattern="^(local|test|staging|production)$")
    database_url: str = (
        "postgresql+asyncpg://expense_platform:local-development-only"
        "@localhost:5432/expense_platform"
    )
    valkey_url: str = "redis://localhost:6379"
    receipt_s3_bucket: str | None = None
    receipt_aws_region: str = "us-east-2"
    receipt_aws_profile: str | None = None
    invitation_db_path: Path = Path(".cache/invitations/invites.sqlite3")
    sms_queue_url: str | None = None
    sms_aws_region: str = "us-east-2"
    sms_aws_profile: str | None = None
    sms_public_app_url: str | None = None
    sms_allowed_recipients: str = ""
    twilio_account_sid: str | None = Field(default=None, pattern=r"^AC[0-9a-fA-F]{32}$")
    twilio_api_key_sid: str | None = Field(default=None, pattern=r"^SK[0-9a-fA-F]{32}$")
    twilio_api_key_secret: SecretStr | None = None
    twilio_messaging_service_sid: str | None = Field(default=None, pattern=r"^MG[0-9a-fA-F]{32}$")


@lru_cache
def get_settings() -> Settings:
    return Settings()
