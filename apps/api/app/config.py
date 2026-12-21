from datetime import datetime
from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_parents = Path(__file__).resolve().parents
# apps/api/app/config.py -> repo root; in the container (/app/app/config.py) fall back to /app
REPO_ROOT = _parents[3] if len(_parents) > 3 else _parents[1]


class Settings(BaseSettings):
    """Runtime configuration, read from environment variables or a .env file."""

    # Reads the repo-root .env first, then apps/api/.env; real env vars always win.
    model_config = SettingsConfigDict(env_file=(REPO_ROOT / ".env", ".env"), extra="ignore")

    app_name: str = "EngineeringPulse API"
    environment: str = "local"
    database_url: str = "sqlite:///./devpulse.db"
    cors_origins: str = "http://localhost:5173"

    # Shared secret Jira sends in the X-Webhook-Secret header (configure in Jira webhook settings).
    jira_webhook_secret: str = ""

    # OpenTelemetry (app.telemetry). Blank endpoint = traces stay in the in-app view only.
    otel_service_name: str = "engineeringpulse-api"
    otel_exporter_otlp_endpoint: str = ""
    otel_sdk_disabled: bool = False
    # Azure Monitor / Application Insights: the resource's connection string (Overview blade).
    applicationinsights_connection_string: str = ""

    # Chaos / incident-drill controls (SRE demos). Off by default.
    chaos_enabled: bool = False
    chaos_latency_ms: int = 0
    chaos_error_rate: float = 0.0

    # Default AI provider (preselected in the dropdowns): anthropic | bedrock | openai | ollama.
    ai_provider: str = "anthropic"
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-haiku-5-5"
    # Amazon Bedrock: AWS default credential chain (role, SSO profile, env keys) + region.
    # Use a cross-region inference profile ID or an application inference profile ARN.
    aws_region: str = "us-east-1"
    bedrock_model_id: str = "us.anthropic.claude-haiku-5-5"
    # Optional, for local demos. Blank = AWS default chain (aws sso login / aws configure /
    # IAM role). Production uses IAM roles or SSO, never long-lived keys in a file.
    aws_access_key_id: str = ""
    aws_secret_access_key: str = ""
    aws_session_token: str = ""
    aws_profile: str = ""
    # OpenAI API. Optional.
    openai_api_key: str = ""
    openai_model: str = "gpt-6-luna"
    # Ollama: open models on this machine. Optional.
    ollama_base_url: str = "http://127.0.0.1:11434"

    # DevOps screen: live GitHub Actions data. Optional.
    github_token: str = ""
    github_repository: str = ""  # "owner/repo"
    deploy_workflow_name: str = "CI"
    github_incident_label: str = "incident"

    # Software factory (Jira story -> pull request). The token needs write access to one repo:
    # Contents + Pull requests read/write, Actions read. Blank = GITHUB_TOKEN.
    factory_github_token: str = ""
    factory_base_branch: str = "main"  # the PR targets this branch
    factory_git_remote: str = "origin"  # pushes use your own git credentials for this remote

    # Every business and productivity number (and the 12-month storyline) lives in this file.
    business_metrics_file: str = str(REPO_ROOT / "config" / "business_metrics.toml")

    # Optional override for when AI tooling went live; defaults to measurement_start in the
    # business metrics file.
    ai_adoption_date: datetime | None = None

    @field_validator("ai_adoption_date", mode="before")
    @classmethod
    def _blank_is_none(cls, v: object) -> object:
        return None if v in ("", None) else v

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
