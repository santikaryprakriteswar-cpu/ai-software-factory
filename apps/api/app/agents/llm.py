"""Chat model per agent role: Anthropic API (default) or Amazon Bedrock (AI_PROVIDER=bedrock)."""

from collections.abc import Callable

from langchain_core.language_models.chat_models import BaseChatModel
from pydantic import SecretStr

from app.config import get_settings
from app.insights import catalog

# Tests swap this for a scripted model; production leaves it None.
MODEL_OVERRIDE: Callable[[str], BaseChatModel] | None = None


class AgentConfigError(RuntimeError):
    pass


def model_id(role: str) -> str:
    s = get_settings()
    if s.ai_provider == "bedrock":
        return s.bedrock_model_id
    models = catalog.load().get("agents", {}).get("models", {})
    return models.get(role, "claude-sonnet-5-5")


def provider() -> str:
    return "test" if MODEL_OVERRIDE else get_settings().ai_provider


def check_ready() -> None:
    s = get_settings()
    if MODEL_OVERRIDE or s.ai_provider == "bedrock":
        return
    if not s.anthropic_api_key:
        raise AgentConfigError(
            "ANTHROPIC_API_KEY is not set. Add it to .env at the repo root (or set "
            "AI_PROVIDER=bedrock with AWS credentials) and restart the API."
        )


def chat_model(role: str) -> BaseChatModel:
    if MODEL_OVERRIDE:
        return MODEL_OVERRIDE(role)
    s = get_settings()
    if s.ai_provider == "bedrock":
        from langchain_aws import ChatBedrockConverse

        return ChatBedrockConverse(
            model=s.bedrock_model_id, region_name=s.aws_region, max_tokens=8000
        )
    from langchain_anthropic import ChatAnthropic

    return ChatAnthropic(  # type: ignore[call-arg]
        model=model_id(role),
        api_key=SecretStr(s.anthropic_api_key),
        max_tokens=16000,
        # Effort trades depth for tokens: the planner and judge think harder than the workers.
        output_config={"effort": "high" if role in ("supervisor", "evaluator") else "medium"},
        max_retries=2,
    )
