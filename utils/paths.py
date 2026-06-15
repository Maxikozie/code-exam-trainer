from __future__ import annotations

from pathlib import Path


def app_dir() -> Path:
    return Path(__file__).resolve().parents[1]


def default_project_root() -> Path:
    return app_dir().parent


def progress_file_path() -> Path:
    return app_dir() / "study_progress.json"


def env_file_path() -> Path:
    return app_dir() / ".env"


def relative_to_or_name(path: Path, root: Path) -> str:
    try:
        return str(path.relative_to(root)).replace("\\", "/")
    except ValueError:
        return path.name
