from __future__ import annotations

import hashlib
import re
from pathlib import Path


def normalize_path(path: str | Path) -> str:
    try:
        return str(Path(path).resolve()).replace("\\", "/").casefold()
    except OSError:
        return str(path).replace("\\", "/").casefold()


def normalize_code_line(line: str) -> str:
    return re.sub(r"\s+", " ", line.strip())


def short_hash(value: str, length: int = 16) -> str:
    return hashlib.sha256(value.encode("utf-8", errors="replace")).hexdigest()[:length]


def project_fingerprint(project_root: str | Path, target: str) -> str:
    root = Path(project_root)
    payload = f"{normalize_path(root)}|{root.name.casefold()}|{target.casefold()}"
    return short_hash(payload, 20)


def stable_question_id(
    fingerprint: str,
    relative_path: str,
    line_number: int,
    selected_line: str,
    detected_block: str,
) -> str:
    block_hash = short_hash(detected_block, 16) if detected_block else "no-block"
    payload = "|".join(
        [
            fingerprint,
            relative_path.replace("\\", "/").casefold(),
            str(line_number),
            normalize_code_line(selected_line),
            block_hash,
        ]
    )
    return short_hash(payload, 24)
