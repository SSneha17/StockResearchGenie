"""Load versioned prompts from the repo's prompts/ folder.

Layout: prompts/<name>/<version>.md. An optional front-matter block between two ``---``
lines holds notes (version, purpose); only the text after it is sent to the model.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

PROMPTS_DIR = Path(__file__).resolve().parents[2] / "prompts"


@dataclass(frozen=True)
class Prompt:
    name: str
    version: str
    text: str


def load_prompt(name: str, version: str, directory: Path | None = None) -> Prompt:
    path = (directory or PROMPTS_DIR) / name / f"{version}.md"
    if not path.exists():
        raise FileNotFoundError(f"Prompt {name}/{version} not found at {path}")
    raw = path.read_text(encoding="utf-8")
    if raw.startswith("---\n"):
        _, _, body = raw[4:].partition("\n---\n")
        raw = body
    return Prompt(name=name, version=version, text=raw.strip())
