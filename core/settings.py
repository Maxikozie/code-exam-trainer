from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


DEFAULT_GEMINI_MODEL = "gemini-2.5-flash-lite"


@dataclass
class AppSettings:
    gemini_model: str = DEFAULT_GEMINI_MODEL
    gemini_api_key: str = ""
    ai_enabled: bool = False
    low_score_threshold: int = 6

    @classmethod
    def load(cls, app_dir: Path) -> "AppSettings":
        load_dotenv_if_available(app_dir / ".env")
        model = os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL).strip() or DEFAULT_GEMINI_MODEL
        api_key = os.getenv("GEMINI_API_KEY", "").strip()
        return cls(gemini_model=model, gemini_api_key=api_key)


def load_dotenv_if_available(path: Path) -> None:
    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    load_dotenv(path, override=False)


def save_env_file(path: Path, api_key: str, model: str) -> None:
    content = f"GEMINI_API_KEY={api_key.strip()}\nGEMINI_MODEL={model.strip() or DEFAULT_GEMINI_MODEL}\n"
    path.write_text(content, encoding="utf-8")
