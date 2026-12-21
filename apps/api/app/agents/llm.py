"""Chat model per agent role for a run's model plan: Anthropic API, Amazon Bedrock, OpenAI API
or Ollama."""

from collections.abc import Callable

from langchain_core.language_models.chat_models import BaseChatModel
from pydantic import SecretStr

from app.agents.providers import ModelPlan, bedrock_chat_kwargs, clean_aws_env, status
from app.config import get_settings
from app.insights import catalog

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
    cfg = catalog.load().get("agents", {})
    # HTTP timeout per attempt; the graph also bounds each call (call_timeout_s), so a stalled
    # connection ends the run with a reason instead of leaving it "running".
    timeout = float(cfg.get("call_timeout_s", 180))
    if plan.provider == "openai":
        from langchain_openai import ChatOpenAI

        return ChatOpenAI(  # type: ignore[call-arg]
            model=model,
            api_key=SecretStr(s.openai_api_key),
            max_tokens=16000,  # sent as max_completion_tokens
            timeout=timeout,
            max_retries=1,
        )
    if plan.provider == "ollama":
        from langchain_ollama import ChatOllama

        # Local model: $0 per token. A larger context window than Ollama's default so tool
        # schemas and evidence fit.
        return ChatOllama(
            model=model,
            base_url=s.ollama_base_url,
            num_ctx=32768,
            temperature=0,
            client_kwargs={"timeout": float(cfg.get("local_call_timeout_s", 600))},
        )
    if plan.provider == "bedrock":
        from botocore.config import Config
        from langchain_aws import ChatBedrockConverse

        clean_aws_env()
        # Converse API through a cross-region inference profile. Model defaults for effort.
        return ChatBedrockConverse(
            model=model,
            region_name=s.aws_region,
            max_tokens=16000,
            config=Config(connect_timeout=10, read_timeout=timeout, retries={"max_attempts": 2}),
            **bedrock_chat_kwargs(),
        )
    from langchain_anthropic import ChatAnthropic

    return ChatAnthropic(  # type: ignore[call-arg]
        model=model,
        api_key=SecretStr(s.anthropic_api_key),
        max_tokens=16000,
        # Effort trades depth for tokens: the planner and judge think harder than the workers.
        output_config={
            "effort": "high"
            if role in ("supervisor", "evaluator", "architect", "reviewer")
            else "medium"
        },
        default_request_timeout=timeout,
        max_retries=1,
    )
