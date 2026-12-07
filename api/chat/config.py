"""Chat configuration from environment variables (and a root .env file).

Nothing provider-specific lives in app logic: model names are LiteLLM model
strings from env, and LiteLLM reads each provider's standard key variable
(ANTHROPIC_API_KEY, GEMINI_API_KEY, ...).
"""

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

from pipeline.sources import ROOT

load_dotenv(ROOT / ".env", override=False)  # real environment wins


@dataclass(frozen=True)
class ChatConfig:
    primary_model: str = field(
        default_factory=lambda: os.environ.get("CHAT_PRIMARY_MODEL", "anthropic/claude-haiku-5-5")
    )
    fallback_model: str = field(
        default_factory=lambda: os.environ.get("CHAT_FALLBACK_MODEL", "gemini/gemini-flash-latest")
    )
    timeout_s: float = field(default_factory=lambda: float(os.environ.get("CHAT_TIMEOUT_S", "20")))
    num_retries: int = field(default_factory=lambda: int(os.environ.get("CHAT_NUM_RETRIES", "2")))
    cooldown_s: float = field(default_factory=lambda: float(os.environ.get("CHAT_COOLDOWN_S", "30")))
    allowed_fails: int = field(default_factory=lambda: int(os.environ.get("CHAT_ALLOWED_FAILS", "2")))
    log_dir: Path = field(default_factory=lambda: Path(os.environ.get("CHAT_LOG_DIR", ROOT / "chat_logs")))
    geocoder: str = field(default_factory=lambda: os.environ.get("GEOCODER", "nominatim"))
