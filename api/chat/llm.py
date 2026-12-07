"""LLM gateway: a LiteLLM Router with a primary and a fallback model.

The rest of the chat code only sees the small `LLMClient` protocol, so tests
can pass a fake and providers can change through env vars alone.
"""

import time
from dataclasses import dataclass, field
from typing import Protocol

from api.chat.config import ChatConfig

PRIMARY = "primary"
FALLBACK = "fallback"


@dataclass
class LLMResult:
    text: str
    model: str  # the model that actually answered
    fallback_used: bool
    latency_ms: int
    usage: dict = field(default_factory=dict)


class LLMClient(Protocol):
    def complete(self, messages: list[dict], *, max_tokens: int = 800) -> LLMResult: ...


def build_router(cfg: ChatConfig):
    from litellm import Router
    from litellm.router import RetryPolicy

    return Router(
        model_list=[
            {"model_name": PRIMARY, "litellm_params": {"model": cfg.primary_model, "timeout": cfg.timeout_s}},
            {"model_name": FALLBACK, "litellm_params": {"model": cfg.fallback_model, "timeout": cfg.timeout_s}},
        ],
        fallbacks=[{PRIMARY: [FALLBACK]}],
        num_retries=cfg.num_retries,
        # Don't retry errors that won't fix themselves; go straight to the fallback.
        retry_policy=RetryPolicy(
            AuthenticationErrorRetries=0,
            BadRequestErrorRetries=0,
            NotFoundErrorRetries=0,
            ContentPolicyViolationErrorRetries=0,
            TimeoutErrorRetries=1,
            RateLimitErrorRetries=cfg.num_retries,
            InternalServerErrorRetries=cfg.num_retries,
            ServiceUnavailableErrorRetries=cfg.num_retries,
        ),
        allowed_fails=cfg.allowed_fails,
        cooldown_time=cfg.cooldown_s,
        timeout=cfg.timeout_s,
    )


def _model_matches(configured: str, returned: str) -> bool:
    """LiteLLM reports e.g. 'claude-haiku-5-5' for 'anthropic/claude-haiku-5-5'."""
    return configured.split("/", 1)[-1] in returned or returned in configured


class RouterClient:
    def __init__(self, cfg: ChatConfig | None = None):
        self.cfg = cfg or ChatConfig()
        self.router = build_router(self.cfg)

    def complete(self, messages: list[dict], *, max_tokens: int = 800) -> LLMResult:
        t0 = time.perf_counter()
        # No temperature: some models (e.g. Claude Haiku 5.5) only accept their default.
        resp = self.router.completion(model=PRIMARY, messages=messages, max_tokens=max_tokens)
        latency = int((time.perf_counter() - t0) * 1000)
        returned = str(getattr(resp, "model", "") or "")
        fallback_used = not _model_matches(self.cfg.primary_model, returned)
        usage = getattr(resp, "usage", None)
        usage_d = {}
        if usage is not None:
            usage_d = {k: getattr(usage, k, None) for k in ("prompt_tokens", "completion_tokens", "total_tokens")}
        return LLMResult(
            text=resp.choices[0].message.content or "",
            model=self.cfg.fallback_model if fallback_used else self.cfg.primary_model,
            fallback_used=fallback_used,
            latency_ms=latency,
            usage=usage_d,
        )
