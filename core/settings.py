from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


DEFAULT_GEMINI_MODEL = "gemini-2.5-flash-lite"
DEFAULT_DEEPSEEK_MODEL = "deepseek-v4-flash"
DEFAULT_DEEPSEEK_BASE_URL = "https://api.deepseek.com"
AI_PROVIDER_GEMINI = "Gemini"
AI_PROVIDER_DEEPSEEK = "DeepSeek"
DEFAULT_AI_PROVIDER = AI_PROVIDER_GEMINI

AI_MODEL_OPTIONS = {
    AI_PROVIDER_GEMINI: [
        "gemini-2.5-flash-lite",
        "gemini-2.5-flash",
        "gemini-2.5-pro",
    ],
    AI_PROVIDER_DEEPSEEK: [
        "deepseek-v4-flash",
        "deepseek-v4-pro",
        "deepseek-chat",
        "deepseek-reasoner",
    ],
}


@dataclass
class AppSettings:
    ai_provider: str = DEFAULT_AI_PROVIDER
    gemini_model: str = DEFAULT_GEMINI_MODEL
    deepseek_model: str = DEFAULT_DEEPSEEK_MODEL
    gemini_api_key: str = ""
    deepseek_api_key: str = ""
    deepseek_base_url: str = DEFAULT_DEEPSEEK_BASE_URL
    ai_enabled: bool = False
    low_score_threshold: int = 6

    @classmethod
    def load(cls, app_dir: Path) -> "AppSettings":
        load_dotenv_if_available(app_dir / ".env")
        provider = os.getenv("AI_PROVIDER", DEFAULT_AI_PROVIDER).strip() or DEFAULT_AI_PROVIDER
        if provider not in AI_MODEL_OPTIONS:
            provider = DEFAULT_AI_PROVIDER
        gemini_model = os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL).strip() or DEFAULT_GEMINI_MODEL
        deepseek_model = os.getenv("DEEPSEEK_MODEL", DEFAULT_DEEPSEEK_MODEL).strip() or DEFAULT_DEEPSEEK_MODEL
        gemini_api_key = os.getenv("GEMINI_API_KEY", "").strip()
        deepseek_api_key = os.getenv("DEEPSEEK_API_KEY", "").strip()
        deepseek_base_url = os.getenv("DEEPSEEK_BASE_URL", DEFAULT_DEEPSEEK_BASE_URL).strip() or DEFAULT_DEEPSEEK_BASE_URL
        return cls(
            ai_provider=provider,
            gemini_model=gemini_model,
            deepseek_model=deepseek_model,
            gemini_api_key=gemini_api_key,
            deepseek_api_key=deepseek_api_key,
            deepseek_base_url=deepseek_base_url,
        )


def load_dotenv_if_available(path: Path) -> None:
    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    load_dotenv(path, override=False)


def save_env_file(
    path: Path,
    ai_provider: str,
    gemini_api_key: str,
    gemini_model: str,
    deepseek_api_key: str,
    deepseek_model: str,
    deepseek_base_url: str = DEFAULT_DEEPSEEK_BASE_URL,
) -> None:
    content = "\n".join(
        [
            f"AI_PROVIDER={ai_provider.strip() or DEFAULT_AI_PROVIDER}",
            f"GEMINI_API_KEY={gemini_api_key.strip()}",
            f"GEMINI_MODEL={gemini_model.strip() or DEFAULT_GEMINI_MODEL}",
            f"DEEPSEEK_API_KEY={deepseek_api_key.strip()}",
            f"DEEPSEEK_MODEL={deepseek_model.strip() or DEFAULT_DEEPSEEK_MODEL}",
            f"DEEPSEEK_BASE_URL={deepseek_base_url.strip() or DEFAULT_DEEPSEEK_BASE_URL}",
            "",
        ]
    )
    path.write_text(content, encoding="utf-8")
