"""Versioned prompt files. Bump the version (new file) instead of editing a
prompt in place once logs depend on it, so evals can tie outputs to prompts."""

from pathlib import Path

FILTER_PROMPT_VERSION = "filter_v2"
ANSWER_PROMPT_VERSION = "answer_v3"

_DIR = Path(__file__).parent


def load(version: str, **values: str) -> str:
    text = (_DIR / f"{version}.md").read_text()
    for key, value in values.items():
        text = text.replace("{{" + key + "}}", value)
    return text
