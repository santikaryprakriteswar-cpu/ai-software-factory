"""Model providers (Anthropic API, Amazon Bedrock) and the model plan chosen for a run.

Bedrock credentials: AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY (/ AWS_SESSION_TOKEN) or
AWS_PROFILE from .env if set (pydantic-settings does not export them, so they are passed to
boto3 explicitly). Otherwise the AWS default credential chain (aws sso login, aws configure,
IAM role).
"""

import time
from dataclasses import dataclass
from typing import Any

from app.config import get_settings
from app.insights import catalog

PROVIDERS = ("anthropic", "bedrock")
LABELS = {"anthropic": "Anthropic API", "bedrock": "Amazon Bedrock"}
MIX = "mix"
ROLES = ("supervisor", "developer", "qa", "devops", "evaluator")


class ProviderError(RuntimeError):
    pass


@dataclass(frozen=True)
class ModelPlan:
    provider: str  # anthropic | bedrock
    choice: str  # "mix" or one Anthropic model id for every agent

    def model_for(self, role: str) -> str:
        cfg = _cfg()
        base = (
            cfg.get("models", {}).get(role, "claude-sonnet-5-5")
            if self.choice == MIX
            else self.choice
        )
        return bedrock_id(base) if self.provider == "bedrock" else base

    def label(self) -> str:
        return f"{LABELS.get(self.provider, self.provider)} · {choice_name(self.choice)}"


def _cfg() -> dict[str, Any]:
    return catalog.load().get("agents", {})


def bedrock_id(model: str) -> str:
    return f"{_cfg().get('bedrock_profile', 'us')}.anthropic.{model}"


def choice_name(choice: str) -> str:
    if choice == MIX:
        return "Recommended mix"
    return next((m["name"] for m in _cfg().get("single_models", []) if m["id"] == choice), choice)


def choices(provider: str) -> list[dict[str, str]]:
    cfg = _cfg()
    mix_models = cfg.get("models", {})
    opus, sonnet = mix_models.get("supervisor", ""), mix_models.get("developer", "")
    out = [
        {
            "id": MIX,
            "name": f"Recommended mix ({choice_name(opus)} plans, {choice_name(sonnet)} works)",
        }
    ]
    for m in cfg.get("single_models", []):
        if provider == "bedrock" and not m.get("bedrock", True):
            continue
        model = bedrock_id(m["id"]) if provider == "bedrock" else m["id"]
        out.append({"id": m["id"], "name": f"{m['name']} for every agent", "model": model})
    return out


# ------------------------------------------------------------------ AWS credentials
def aws_kwargs() -> dict[str, str]:
    """Credentials from .env for boto3.Session / ChatBedrockConverse; empty = default chain."""
    s = get_settings()
    if s.aws_access_key_id and s.aws_secret_access_key:
        kw = {
            "aws_access_key_id": s.aws_access_key_id,
            "aws_secret_access_key": s.aws_secret_access_key,
        }
        if s.aws_session_token:
            kw["aws_session_token"] = s.aws_session_token
        return kw
    if s.aws_profile:
        return {"profile_name": s.aws_profile}
    return {}


def aws_session():  # type: ignore[no-untyped-def]
    import boto3

    return boto3.Session(region_name=get_settings().aws_region, **aws_kwargs())


def bedrock_chat_kwargs() -> dict[str, Any]:
    kw = aws_kwargs()
    if "profile_name" in kw:
        return {"credentials_profile_name": kw["profile_name"]}
    return kw


# ------------------------------------------------------------------ availability
_bedrock_cache: tuple[float, dict[str, Any]] | None = None


def _bedrock_status() -> dict[str, Any]:
    """Credentials from the default chain, then a cheap control-plane check of the profile."""
    global _bedrock_cache
    if _bedrock_cache and time.monotonic() - _bedrock_cache[0] < 120:
        return _bedrock_cache[1]
    region = get_settings().aws_region
    status: dict[str, Any] = {"available": False, "region": region, "hint": ""}
    try:
        from botocore.config import Config

        session = aws_session()
        creds = session.get_credentials()
        if creds is None:
            status["hint"] = (
                "No AWS credentials found. Set AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY (or "
                "AWS_PROFILE) in .env, or sign in with the AWS CLI (aws sso login / aws "
                "configure), then restart the API."
            )
        else:
            status["available"] = True
            status["credentials"] = creds.method  # e.g. sso, shared-credentials-file, iam-role
            profile = bedrock_id(_cfg().get("models", {}).get("developer", "claude-sonnet-5-5"))
            try:
                bedrock = session.client(
                    "bedrock",
                    config=Config(connect_timeout=3, read_timeout=4, retries={"max_attempts": 1}),
                )
                bedrock.get_inference_profile(inferenceProfileIdentifier=profile)
                status["verified"] = True
            except Exception as exc:  # noqa: BLE001 - report, don't fail
                code = getattr(exc, "response", {}).get("Error", {}).get("Code", type(exc).__name__)
                if code in ("ResourceNotFoundException", "ValidationException"):
                    status["available"] = False
                    status["hint"] = (
                        f"{profile} is not offered in {region}. "
                        "Change AWS_REGION or bedrock_profile."
                    )
                elif code in (
                    "UnrecognizedClientException",
                    "ExpiredTokenException",
                    "InvalidClientTokenId",
                ):
                    status["available"] = False
                    status["hint"] = (
                        "AWS credentials are expired or invalid. Update them in .env or run "
                        "aws sso login, then restart the API."
                    )
                else:  # e.g. AccessDenied on the control plane: invoking may still work
                    status["verified"] = False
                    status["hint"] = f"Credentials found; could not verify model access ({code})."
    except ImportError:
        status["hint"] = "boto3 is missing: pip install -r requirements.txt"
    except Exception as exc:  # noqa: BLE001 - e.g. AWS_PROFILE names a profile that doesn't exist
        status["available"] = False
        status["hint"] = f"AWS credentials problem: {exc}"[:300]
    _bedrock_cache = (time.monotonic(), status)
    return status


def reset_cache() -> None:
    global _bedrock_cache
    _bedrock_cache = None


def status(provider: str) -> dict[str, Any]:
    if provider == "anthropic":
        ok = bool(get_settings().anthropic_api_key)
        return {
            "available": ok,
            "hint": ""
            if ok
            else "Add ANTHROPIC_API_KEY to .env at the repo root and restart the API.",
        }
    return _bedrock_status()


def default_provider() -> str:
    p = get_settings().ai_provider.lower()
    return p if p in PROVIDERS else "anthropic"


def listing() -> dict[str, Any]:
    return {
        "default": default_provider(),
        "providers": [
            {"id": p, "name": LABELS[p], **status(p), "models": choices(p)} for p in PROVIDERS
        ],
    }


def resolve(provider: str | None, choice: str | None) -> ModelPlan:
    provider = (provider or default_provider()).lower()
    if provider not in PROVIDERS:
        raise ProviderError(f"unknown provider {provider}")
    choice = choice or MIX
    if choice not in {c["id"] for c in choices(provider)}:
        raise ProviderError(f"model {choice} is not offered on {LABELS[provider]}")
    return ModelPlan(provider, choice)
