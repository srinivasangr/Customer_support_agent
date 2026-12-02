from pathlib import Path

PROMPT_DIR = Path(__file__).parent
SYSTEM_PROMPT_VERSION = "system_v4"
GROUNDING_PROMPT_VERSION = "grounding_v2"


def _read(version: str) -> str:
    return (PROMPT_DIR / f"{version}.md").read_text(encoding="utf-8")


def system_prompt(today: str, name: str, tier: str) -> str:
    return _read(SYSTEM_PROMPT_VERSION).format(today=today, name=name, tier=tier)


def grounding_prompt() -> str:
    return _read(GROUNDING_PROMPT_VERSION)
