from __future__ import annotations

import math
import re
from pathlib import Path

from core.block_detector import detect_enclosing_block
from core.candidate import QuestionCandidate
from utils.hashing import project_fingerprint, stable_question_id


SOURCE_EXTENSIONS = {
    ".js",
    ".jsx",
    ".ts",
    ".tsx",
    ".py",
    ".java",
    ".cs",
    ".html",
    ".css",
    ".scss",
    ".json",
}
EXCLUDED_DIRS = {
    "node_modules",
    ".git",
    "dist",
    "build",
    ".next",
    "coverage",
    "__pycache__",
    ".venv",
    "venv",
    "env",
    "target",
    "bin",
    "obj",
}
EXCLUDED_FILES = {
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
}
IMPORTANT_IMPORT_WORDS = {
    "api",
    "auth",
    "config",
    "database",
    "db",
    "router",
    "route",
    "service",
    "store",
    "security",
    "jwt",
    "token",
}


class ScanError(RuntimeError):
    pass


class SourceScanner:
    def __init__(self, project_root: Path, source_root: Path, target: str):
        self.project_root = project_root.resolve()
        self.source_root = source_root.resolve()
        self.target = target
        self.project_fingerprint = project_fingerprint(self.project_root, target)

    def scan(self) -> list[QuestionCandidate]:
        if not self.source_root.exists():
            raise ScanError(f"Source folder does not exist: {self.source_root}")
        files = list(self.iter_source_files())
        if not files:
            raise ScanError("No useful source files were found in the selected folder.")
        candidates: list[QuestionCandidate] = []
        read_errors: list[str] = []
        for path in files:
            try:
                lines = read_text_lines(path)
            except OSError as exc:
                read_errors.append(f"{path.name}: {exc}")
                continue
            relative_path = path.relative_to(self.project_root).as_posix()
            for line_index, line in enumerate(lines):
                if not is_meaningful_line(line, path.suffix):
                    continue
                block = detect_enclosing_block(path, lines, line_index)
                selected_line = line.rstrip()
                context = make_surrounding_context(lines, line_index)
                detected_block = block.text if block else ""
                candidate = QuestionCandidate(
                    id=stable_question_id(
                        self.project_fingerprint,
                        relative_path,
                        line_index + 1,
                        selected_line,
                        detected_block,
                    ),
                    project_fingerprint=self.project_fingerprint,
                    file_path=str(path),
                    relative_path=relative_path,
                    line_number=line_index + 1,
                    selected_line=selected_line,
                    surrounding_context=context,
                    detected_block=detected_block,
                    block_label=block.label if block else "",
                    candidate_type=detect_candidate_type(selected_line, block.label if block else ""),
                    difficulty=estimate_difficulty(selected_line, detected_block),
                )
                candidates.append(candidate)
        if not candidates:
            extra = f" Read errors: {'; '.join(read_errors[:3])}" if read_errors else ""
            raise ScanError(f"No meaningful code lines were found.{extra}")
        return candidates

    def iter_source_files(self) -> list[Path]:
        paths: list[Path] = []
        for path in self.source_root.rglob("*"):
            if path.is_dir():
                continue
            if should_skip_path(path, self.source_root):
                continue
            if path.suffix.casefold() not in SOURCE_EXTENSIONS:
                continue
            if path.suffix.casefold() == ".json" and not is_useful_json(path):
                continue
            paths.append(path)
        return sorted(paths, key=lambda item: item.as_posix().casefold())


def should_skip_path(path: Path, source_root: Path) -> bool:
    lower_name = path.name.casefold()
    if lower_name in EXCLUDED_FILES:
        return True
    if lower_name.endswith(".min.js") or lower_name.endswith(".min.css"):
        return True
    if "generated" in lower_name or lower_name.endswith(".g.cs"):
        return True
    try:
        relative_parts = path.relative_to(source_root).parts
    except ValueError:
        relative_parts = path.parts
    return any(part.casefold() in EXCLUDED_DIRS for part in relative_parts)


def is_useful_json(path: Path) -> bool:
    name = path.name.casefold()
    return name in {"package.json", "tsconfig.json", "vite.config.json"} or "config" in name


def read_text_lines(path: Path) -> list[str]:
    raw = path.read_bytes()
    if b"\x00" in raw[:4096]:
        raise OSError("binary-looking file")
    for encoding in ("utf-8-sig", "utf-8", "cp1252"):
        try:
            return raw.decode(encoding).splitlines()
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace").splitlines()


def make_surrounding_context(lines: list[str], line_index: int, radius: int = 8) -> str:
    start = max(0, line_index - radius)
    end = min(len(lines), line_index + radius + 1)
    formatted: list[str] = []
    for idx in range(start, end):
        marker = ">" if idx == line_index else " "
        formatted.append(f"{marker} {idx + 1:4d} | {lines[idx].rstrip()}")
    return "\n".join(formatted)


def is_meaningful_line(line: str, suffix: str) -> bool:
    stripped = line.strip()
    if not stripped:
        return False
    if is_comment_only(stripped):
        return False
    if is_pure_formatting(stripped):
        return False
    if is_trivial_import(stripped, suffix):
        return False
    if suffix.casefold() == ".json":
        return ":" in stripped and not stripped in {"{", "}", "},"}
    return True


def is_comment_only(stripped: str) -> bool:
    comment_prefixes = ("//", "#", "/*", "*", "*/", "<!--", "-->")
    return stripped.startswith(comment_prefixes)


def is_pure_formatting(stripped: str) -> bool:
    if re.fullmatch(r"[{}\[\]();,]+", stripped):
        return True
    if re.fullmatch(r"[)}\]]+;?,?", stripped):
        return True
    if re.fullmatch(r"</[\w:-]+>\s*;?", stripped):
        return True
    if re.fullmatch(r"<[/!]?\w[\w:-]*\s*/?>", stripped):
        return True
    return stripped in {"};", ");", "});", "</>", ")};"}


def is_trivial_import(stripped: str, suffix: str) -> bool:
    lower = stripped.casefold()
    import_like = (
        lower.startswith("import ")
        or lower.startswith("from ")
        or lower.startswith("using ")
        or lower.startswith("package ")
        or lower.startswith("#include ")
    )
    if not import_like:
        return False
    if suffix.casefold() in {".java", ".cs"}:
        return True
    return not any(word in lower for word in IMPORTANT_IMPORT_WORDS)


def detect_candidate_type(line: str, block_label: str) -> str:
    lower = line.casefold()
    if "route handler" in block_label:
        return "route"
    if re.search(r"\bclass\s+\w+", line):
        return "class"
    if re.search(r"\b(function|def)\s+\w+|\basync\s+function\b", line):
        return "function"
    if "=>" in line:
        if re.search(r"\b[A-Z][A-Za-z0-9_]*\s*=", line):
            return "component"
        return "event handler" if re.search(r"\bon[A-Z]\w+|addEventListener", line) else "function"
    if re.search(r"\b(if|else if|switch|case)\b", lower):
        return "conditional"
    if re.search(r"\b(for|while|foreach)\b", lower):
        return "loop"
    if re.search(r"\btry\b|\bcatch\b|\bexcept\b|\bfinally\b", lower):
        return "exception handling"
    if re.search(r"\bfetch\s*\(|axios\.|http\.|client\.(get|post|put|delete)", lower):
        return "API call"
    if re.search(r"\b(query|execute|repository|dao|save|find|delete|insert|update)\b", lower):
        return "database call"
    if re.search(r"\buseState\b|\bset[A-Z]\w*\s*\(", line):
        return "state update"
    if re.search(r"\bon[A-Z]\w+\s*=|addEventListener|preventDefault", line):
        return "event handler"
    if lower.startswith("return ") or lower == "return;":
        return "returned value"
    if "config" in lower or re.search(r"\bconst\s+[A-Z0-9_]+\b", line):
        return "configuration"
    return block_label or "line"


def estimate_difficulty(line: str, detected_block: str) -> str:
    lower = f"{line}\n{detected_block}".casefold()
    block_lines = detected_block.count("\n") + 1 if detected_block else 0
    hard_words = (
        "async",
        "await",
        "promise",
        "token",
        "auth",
        "jwt",
        "security",
        "password",
        "query",
        "database",
        "transaction",
        "exception",
    )
    if any(word in lower for word in hard_words) or block_lines > 45:
        return "hard"
    medium_words = (
        "if",
        "else",
        "for",
        "while",
        "switch",
        "return",
        "fetch",
        "useState",
        "set",
        "class",
        "function",
        "=>",
    )
    if any(word.casefold() in lower for word in medium_words) or block_lines > 15:
        return "medium"
    return "easy"


def recommended_random_question_count(meaningful_line_count: int) -> int:
    return max(1, math.ceil(math.sqrt(max(0, meaningful_line_count))))
