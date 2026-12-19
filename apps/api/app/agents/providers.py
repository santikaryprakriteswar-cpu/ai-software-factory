"""Model providers and the model plan chosen for a run.

* anthropic: Claude through the Anthropic API (ANTHROPIC_API_KEY).
* bedrock: Claude, plus a few other families, through Amazon Bedrock (AWS credentials).
* openai: GPT models through the OpenAI API (OPENAI_API_KEY).
* ollama: open models running locally in Ollama (OLLAMA_BASE_URL), $0 per token.

Bedrock credentials: AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY (/ AWS_SESSION_TOKEN) or
AWS_PROFILE from .env if set (pydantic-settings does not export them, so they are passed to
boto3 explicitly). Otherwise the AWS default credential chain (aws sso login, aws configure,
IAM role).
"""

import os
import time
from dataclasses import dataclass
from typing import Any

import httpx

from app.config import get_settings
from app.insights import catalog

PROVIDERS = ("anthropic", "bedrock", "openai", "ollama")
LABELS = {
    "anthropic": "Anthropic API",
    "bedrock": "Amazon Bedrock",
    "openai": "OpenAI API",
    "ollama": "Ollama (local)",
}
MIX = "mix"
ROLES = ("supervisor", "developer", "qa", "devops", "evaluator")


class ProviderError(RuntimeError):
    pass


@dataclass(frozen=True)
class ModelPlan:
    provider: str  # anthropic | bedrock | openai | ollama
    choice: str  # "mix" or one model id for every agent

    def model_for(self, role: str) -> str:
        if self.choice == MIX:
            base = _cfg().get("models", {}).get(role, "claude-sonnet-5-5")
        else:
            base = self.choice
        if self.provider == "bedrock" and _is_claude(base):
            return bedrock_id(base)
        return base

    def structured(self) -> bool:
        """Native structured outputs? If not, the JSON schema goes into the prompt."""
        if self.provider != "bedrock" or self.choice == MIX:
            return True
        extra = next((m for m in _cfg().get("bedrock_models", []) if m["id"] == self.choice), None)
        return bool(extra.get("structured", True)) if extra else True

    def label(self) -> str:
        return f"{LABELS.get(self.provider, self.provider)} · {choice_name(self.choice)}"


def _cfg() -> dict[str, Any]:
    return catalog.load().get("agents", {})


def _is_claude(model: str) -> bool:
    return model.startswith("claude-")


def bedrock_id(model: str) -> str:
    return f"{_cfg().get('bedrock_profile', 'us')}.anthropic.{model}"


def choice_name(choice: str) -> str:
    if choice == MIX:
        return "Recommended mix"
    cfg = _cfg()
    named = (
        cfg.get("single_models", [])
        + cfg.get("bedrock_models", [])
        + cfg.get("openai", {}).get("models", [])
        + cfg.get("ollama", {}).get("suggested", [])
    )
    return next((m["name"] for m in named if m["id"] == choice), choice)


def default_choice(provider: str) -> str:
    cfg = _cfg()
    if provider == "openai":
        return str(cfg.get("openai", {}).get("default_model", "gpt-6-luna"))
    if provider == "ollama":
        ids = [c["id"] for c in choices("ollama")]
        for s in cfg.get("ollama", {}).get("suggested", []):
            if _ollama_name(s["id"]) in ids:
                return _ollama_name(s["id"])
        return ids[0] if ids else ""
    return str(cfg.get("default_model", "claude-haiku-5-5"))


def choices(provider: str) -> list[dict[str, Any]]:
    cfg = _cfg()
    if provider == "openai":
        return [
            {"id": m["id"], "name": m["name"], "model": m["id"], "vendor": "OpenAI"}
            for m in cfg.get("openai", {}).get("models", [])
        ]
    if provider == "ollama":
        return [
            {"id": m["name"], "name": m["name"], "model": m["name"], "vendor": m.get("family", "")}
            for m in _ollama_status().get("models", [])
            if m["tools"]
        ]
    out: list[dict[str, Any]] = []
    for m in cfg.get("single_models", []):
        if provider == "bedrock" and not m.get("bedrock", True):
            continue
        model = bedrock_id(m["id"]) if provider == "bedrock" else m["id"]
        out.append(
            {
                "id": m["id"],
                "name": f"{m['name']} for every agent",
                "model": model,
                "vendor": "Anthropic",
            }
        )
    mix = cfg.get("models", {})
    opus, sonnet = mix.get("supervisor", ""), mix.get("developer", "")
    out.append(
        {
            "id": MIX,
            "name": f"Recommended mix ({choice_name(opus)} plans, {choice_name(sonnet)} works)",
            "vendor": "Anthropic",
        }
    )
    if provider == "bedrock":
        for m in cfg.get("bedrock_models", []):
            out.append(
                {
                    "id": m["id"],
                    "name": f"{m['name']} for every agent",
                    "model": m["id"],
                    "vendor": m.get("vendor", ""),
                }
            )
    return out


# ------------------------------------------------------------------ AWS credentials
def aws_kwargs() -> dict[str, str]:
    """Credentials from .env for boto3.Session / ChatBedrockConverse; empty = default chain."""
    s = get_settings()
    key, secret = s.aws_access_key_id.strip(), s.aws_secret_access_key.strip()
    token, profile = s.aws_session_token.strip(), s.aws_profile.strip()
    if key and secret:
        kw = {"aws_access_key_id": key, "aws_secret_access_key": secret}
        if token:
            kw["aws_session_token"] = token
        return kw
    if profile:
        return {"profile_name": profile}
    return {}


AWS_ENV = (
    "AWS_PROFILE",
    "AWS_DEFAULT_PROFILE",
    "AWS_ACCESS_KEY_ID",
    "AWS_SECRET_ACCESS_KEY",
    "AWS_SESSION_TOKEN",
    "AWS_REGION",
    "AWS_DEFAULT_REGION",
)


def clean_aws_env() -> None:
    """Drop blank AWS_* variables from the process environment.

    boto3 reads os.environ itself, and some tools (VS Code's Python extension, docker compose
    env_file, uvicorn --env-file) export every .env line, blanks included. A blank AWS_PROFILE
    then fails with "The config profile () could not be found". Blank means unset.
    """
    for name in AWS_ENV:
        if name in os.environ and not os.environ[name].strip():
            del os.environ[name]


def aws_session():  # type: ignore[no-untyped-def]
    import boto3

    clean_aws_env()
    return boto3.Session(region_name=get_settings().aws_region or "us-east-1", **aws_kwargs())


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
            profile = bedrock_id(str(_cfg().get("default_model", "claude-haiku-5-5")))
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


# ------------------------------------------------------------------ Ollama
_ollama_cache: tuple[float, dict[str, Any]] | None = None


def _ollama_name(model: str) -> str:
    return model if ":" in model else f"{model}:latest"


def _ollama_client(base: str) -> httpx.Client:
    return httpx.Client(base_url=base, timeout=2.0)


def _ollama_status() -> dict[str, Any]:
    """Installed models from GET /api/tags, with tool support from POST /api/show."""
    global _ollama_cache
    if _ollama_cache and time.monotonic() - _ollama_cache[0] < 30:
        return _ollama_cache[1]
    base = get_settings().ollama_base_url.rstrip("/")
    status: dict[str, Any] = {"available": False, "base_url": base, "models": [], "hint": ""}
    try:
        with _ollama_client(base) as client:
            tags = client.get("/api/tags").json().get("models", [])
            models = []
            for t in tags:
                name = t.get("name") or t.get("model")
                try:
                    caps = (
                        client.post("/api/show", json={"model": name})
                        .json()
                        .get("capabilities", [])
                    )
                except (httpx.HTTPError, ValueError):
                    caps = []
                details = t.get("details") or {}
                models.append(
                    {
                        "name": name,
                        "tools": "tools" in caps,
                        "family": details.get("family", ""),
                        "size_gb": round((t.get("size") or 0) / 1e9, 1),
                    }
                )
        status["models"] = models
        if any(m["tools"] for m in models):
            status["available"] = True
        else:
            status["hint"] = (
                "Ollama is running but has no model with tool calling. Pull one, for example: "
                "ollama pull qwen4"
            )
    except (httpx.HTTPError, ValueError):
        status["hint"] = (
            f"Ollama is not reachable at {base}. Install it from ollama.com, start it, and pull a "
            "model with tool calling (for example: ollama pull qwen4)."
        )
    _ollama_cache = (time.monotonic(), status)
    return status


def ollama_suggestions() -> list[dict[str, Any]]:
    installed = {m["name"] for m in _ollama_status().get("models", [])}
    return [
        {
            **s,
            "installed": _ollama_name(s["id"]) in installed,
            "pull": f"ollama pull {s['id']}",
        }
        for s in _cfg().get("ollama", {}).get("suggested", [])
    ]


def reset_cache() -> None:
    global _bedrock_cache, _ollama_cache
    _bedrock_cache = None
    _ollama_cache = None


def status(provider: str) -> dict[str, Any]:
    s = get_settings()
    if provider == "anthropic":
        ok = bool(s.anthropic_api_key)
        hint = "" if ok else "Add ANTHROPIC_API_KEY to .env at the repo root and restart the API."
        return {"available": ok, "hint": hint}
    if provider == "openai":
        ok = bool(s.openai_api_key)
        hint = "" if ok else "Add OPENAI_API_KEY to .env at the repo root and restart the API."
        return {"available": ok, "hint": hint}
    if provider == "ollama":
        st = _ollama_status()
        return {
            "available": st["available"],
            "hint": st["hint"],
            "base_url": st["base_url"],
            "suggested": ollama_suggestions(),
        }
    return _bedrock_status()


def default_provider() -> str:
    p = get_settings().ai_provider.lower()
    return p if p in PROVIDERS else "anthropic"


def listing() -> dict[str, Any]:
    return {
        "default": default_provider(),
        "providers": [
            {
                "id": p,
                "name": LABELS[p],
                **status(p),
                "models": choices(p),
                "default_model": default_choice(p),
            }
            for p in PROVIDERS
        ],
    }


def resolve(provider: str | None, choice: str | None) -> ModelPlan:
    provider = (provider or default_provider()).lower()
    if provider not in PROVIDERS:
        raise ProviderError(f"unknown provider {provider}")
    choice = choice or default_choice(provider)
    if provider == "ollama":
        choice = _ollama_name(choice) if choice else choice
    if not choice or choice not in {c["id"] for c in choices(provider)}:
        raise ProviderError(f"model {choice or '(none)'} is not offered on {LABELS[provider]}")
    return ModelPlan(provider, choice)
