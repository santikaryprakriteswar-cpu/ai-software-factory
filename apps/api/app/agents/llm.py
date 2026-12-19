"""Chat model per agent role for a run's model plan: Anthropic API, Amazon Bedrock, OpenAI API
or Ollama."""

from collections.abc import Callable

from langchain_core.language_models.chat_models import BaseChatModel
from pydantic import SecretStr

from app.agents.providers import ModelPlan, bedrock_chat_kwargs, clean_aws_env, status
from app.config import get_settings

# Tests swap this for a scripted model; production leaves it None.
MODEL_OVERRIDE: Callable[[str, ModelPlan], BaseChatModel] | None = None


class AgentConfigError(RuntimeError):
    pass


def provider_label(plan: ModelPlan) -> str:
    return plan.provider


def check_ready(plan: ModelPlan) -> None:
    if MODEL_OVERRIDE:
        return
    st = status(plan.provider)
    if not st["available"]:
        raise AgentConfigError(st["hint"] or f"{plan.provider} is not available")


def chat_model(role: str, plan: ModelPlan) -> BaseChatModel:
    if MODEL_OVERRIDE:
        return MODEL_OVERRIDE(role, plan)
    s = get_settings()
    model = plan.model_for(role)
    if plan.provider == "openai":
        from langchain_openai import ChatOpenAI

        return ChatOpenAI(  # type: ignore[call-arg]
            model=model,
            api_key=SecretStr(s.openai_api_key),
            max_tokens=16000,  # sent as max_completion_tokens
            max_retries=2,
        )
    if plan.provider == "ollama":
        from langchain_ollama import ChatOllama

        # Local model: $0 per token. A larger context window than Ollama's default so tool
        # schemas and evidence fit.
        return ChatOllama(model=model, base_url=s.ollama_base_url, num_ctx=32768, temperature=0)
    if plan.provider == "bedrock":
        from langchain_aws import ChatBedrockConverse

        clean_aws_env()
        # Converse API through a cross-region inference profile. Model defaults for effort.
        return ChatBedrockConverse(
            model=model, region_name=s.aws_region, max_tokens=16000, **bedrock_chat_kwargs()
        )
    from langchain_anthropic import ChatAnthropic

    return ChatAnthropic(  # type: ignore[call-arg]
        model=model,
        api_key=SecretStr(s.anthropic_api_key),
        max_tokens=16000,
        # Effort trades depth for tokens: the planner and judge think harder than the workers.
        output_config={"effort": "high" if role in ("supervisor", "evaluator") else "medium"},
        max_retries=2,
    )
