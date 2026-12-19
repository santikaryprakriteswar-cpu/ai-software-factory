"""Log analytics: SLO math, error clustering, slow routes, optional Claude summary."""

import asyncio
from collections import Counter, defaultdict
from statistics import median

import httpx

from app.config import get_settings
from app.ops.logbuffer import LogRecord

SLO_AVAILABILITY = 0.995  # 99.5% -> 0.5% error budget
SLO_P95_MS = 500.0


def percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    k = max(0, min(len(s) - 1, round(p / 100 * (len(s) - 1))))
    return round(s[k], 1)


def summarize(records: list[LogRecord], window_s: int) -> dict:
    total = len(records)
    errors = [r for r in records if r.status >= 500]
    err_rate = (len(errors) / total) if total else 0.0
    lat = [r.ms for r in records]
    budget = 1 - SLO_AVAILABILITY
    by_route: dict[str, list[LogRecord]] = defaultdict(list)
    for r in records:
        by_route[r.route].append(r)

    routes: list[dict] = sorted(
        (
            {
                "route": route,
                "requests": len(rs),
                "errors": sum(1 for r in rs if r.status >= 500),
                "p50_ms": percentile([r.ms for r in rs], 50),
                "p95_ms": percentile([r.ms for r in rs], 95),
            }
            for route, rs in by_route.items()
        ),
        key=lambda x: -int(x["requests"]),
    )
    p95 = percentile(lat, 95)
    return {
        "window_s": window_s,
        "requests": total,
        "rps": round(total / window_s, 2) if window_s else 0,
        "error_rate": round(err_rate, 4),
        "p50_ms": percentile(lat, 50),
        "p95_ms": p95,
        "slo": {
            "availability_target": SLO_AVAILABILITY,
            "p95_target_ms": SLO_P95_MS,
            "availability_ok": err_rate <= budget,
            "latency_ok": p95 <= SLO_P95_MS,
            "burn_rate": round(err_rate / budget, 2) if budget else 0,
        },
        "routes": routes,
    }


def analyze(records: list[LogRecord]) -> dict:
    """Deterministic findings an on-call engineer would look for first."""
    findings: list[dict] = []
    errors = [r for r in records if r.status >= 500]
    clusters = Counter((r.route, r.status, r.detail or "") for r in errors)
    error_clusters: list[dict] = [
        {"route": route, "status": status, "detail": detail, "count": n}
        for (route, status, detail), n in clusters.most_common(10)
    ]
    for c in error_clusters[:3]:
        findings.append(
            {
                "severity": "high" if c["count"] >= 5 else "medium",
                "title": f"{c['count']}× HTTP {c['status']} on {c['route']}",
                "evidence": c["detail"] or "no error detail captured",
            }
        )

    all_ms = [r.ms for r in records]
    overall_median = median(all_ms) if all_ms else 0
    by_route: dict[str, list[float]] = defaultdict(list)
    for r in records:
        by_route[r.route].append(r.ms)
    slow: list[dict] = [
        {"route": route, "p95_ms": percentile(ms, 95), "requests": len(ms)}
        for route, ms in by_route.items()
        if len(ms) >= 3 and percentile(ms, 95) > max(SLO_P95_MS, 3 * overall_median)
    ]
    for s in slow:
        findings.append(
            {
                "severity": "medium",
                "title": f"Slow route {s['route']} (p95 {s['p95_ms']} ms)",
                "evidence": f"{s['requests']} requests; SLO p95 is {SLO_P95_MS:.0f} ms",
            }
        )

    client_errors = Counter(r.status for r in records if 400 <= r.status < 500)
    if sum(client_errors.values()) > 0.2 * max(len(records), 1):
        findings.append(
            {
                "severity": "low",
                "title": "Elevated 4xx rate",
                "evidence": f"status mix {dict(client_errors)}; check client/validation changes",
            }
        )

    if any("injected fault" in (r.detail or "") for r in errors):
        hypothesis = "Errors carry the chaos-drill marker: fault injection is enabled."
    elif error_clusters:
        top = error_clusters[0]
        hypothesis = (
            f"Errors concentrate on {top['route']}; start with its recent changes and deps."
        )
    elif slow:
        hypothesis = "No errors, but latency regression on specific routes; check DB queries."
    else:
        hypothesis = "No anomalies detected in the window."

    return {
        "findings": findings,
        "error_clusters": error_clusters,
        "slow_routes": slow,
        "hypothesis": hypothesis,
    }


def _prompt(summary: dict, analysis: dict, sample: list[dict]) -> str:
    return (
        "You are the on-call SRE for the DevPulse API. Using the metrics, findings and log sample "
        "below, write a short incident read-out with: 1) Impact, 2) Most likely cause, "
        "3) Next 3 diagnostic steps, 4) Mitigation. Be specific and terse. Do not invent data.\n\n"
        f"METRICS:\n{summary}\n\nFINDINGS:\n{analysis}\n\nLOG SAMPLE (latest errors):\n{sample}"
    )


async def _anthropic(prompt: str, model: str | None = None) -> dict:
    s = get_settings()
    model = model or s.anthropic_model
    if not s.anthropic_api_key:
        return {"enabled": False, "text": "Set ANTHROPIC_API_KEY in .env (or pick Amazon Bedrock)."}
    async with httpx.AsyncClient(timeout=60) as client:
        r = await client.post(
            "https://api.anthropic.com/v1/messages",
            headers={
                "x-api-key": s.anthropic_api_key,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
            json={
                "model": model,
                "max_tokens": 800,
                "messages": [{"role": "user", "content": prompt}],
            },
        )
    if r.status_code != 200:
        return {"enabled": True, "error": f"Claude API returned {r.status_code}", "text": ""}
    text = "".join(b.get("text", "") for b in r.json().get("content", []))
    return {"enabled": True, "provider": "anthropic", "model": model, "text": text}


async def _bedrock(prompt: str, model: str | None = None) -> dict:
    """Amazon Bedrock Converse API via boto3 (listed in requirements.txt)."""
    from app.agents.providers import aws_session

    s = get_settings()
    model = model or s.bedrock_model_id
    try:
        import boto3  # noqa: F401
    except ImportError:
        return {
            "enabled": False,
            "text": "AI_PROVIDER=bedrock needs boto3: pip install -r requirements.txt",
        }

    def call() -> dict:
        client = aws_session().client("bedrock-runtime")
        return client.converse(
            modelId=model,
            messages=[{"role": "user", "content": [{"text": prompt}]}],
            inferenceConfig={"maxTokens": 800},
        )

    try:
        resp = await asyncio.to_thread(call)
    except Exception as exc:  # credentials, access denied, throttling
        return {
            "enabled": True,
            "error": f"Bedrock error: {type(exc).__name__}: {exc}"[:300],
            "text": "",
        }
    blocks = resp.get("output", {}).get("message", {}).get("content", [])
    text = "".join(b.get("text", "") for b in blocks)
    return {"enabled": True, "provider": "bedrock", "model": model, "text": text}


async def ai_summary(
    summary: dict,
    analysis: dict,
    sample: list[dict],
    provider: str | None = None,
    model: str | None = None,
) -> dict:
    """Incident-style read-out from Claude. provider/model come from the screen's dropdowns;
    blank = AI_PROVIDER and ANTHROPIC_MODEL / BEDROCK_MODEL_ID from .env.
    model is an Anthropic model id; on Bedrock it runs through the inference profile."""
    from app.agents.providers import bedrock_id

    prompt = _prompt(summary, analysis, sample)
    provider = (provider or get_settings().ai_provider).lower()
    if provider == "bedrock":
        return await _bedrock(prompt, bedrock_id(model) if model else None)
    return await _anthropic(prompt, model)
