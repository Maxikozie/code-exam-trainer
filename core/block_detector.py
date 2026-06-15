from __future__ import annotations

import re
from pathlib import Path

from core.candidate import DetectedBlock


BRACE_EXTENSIONS = {
    ".js",
    ".jsx",
    ".ts",
    ".tsx",
    ".java",
    ".cs",
    ".css",
    ".scss",
}
PYTHON_EXTENSIONS = {".py"}
HTML_EXTENSIONS = {".html", ".jsx", ".tsx"}
VOID_TAGS = {
    "area",
    "base",
    "br",
    "col",
    "embed",
    "hr",
    "img",
    "input",
    "link",
    "meta",
    "param",
    "source",
    "track",
    "wbr",
}


def detect_enclosing_block(file_path: str | Path, lines: list[str], line_index: int) -> DetectedBlock | None:
    ext = Path(file_path).suffix.casefold()
    if not 0 <= line_index < len(lines):
        return None
    if ext in PYTHON_EXTENSIONS:
        return _detect_python_block(lines, line_index)
    if ext in BRACE_EXTENSIONS:
        brace_block = _detect_brace_block(lines, line_index)
        if brace_block:
            return brace_block
    if ext in HTML_EXTENSIONS:
        return _detect_html_tag_block(lines, line_index)
    return None


def _detect_python_block(lines: list[str], line_index: int) -> DetectedBlock | None:
    selected_indent = _indent_width(lines[line_index])
    header_pattern = re.compile(
        r"^\s*(async\s+def|def|class|if|elif|else|for|while|try|except|finally|with)\b.*:\s*(#.*)?$"
    )
    best: tuple[int, int] | None = None
    for idx in range(line_index, -1, -1):
        line = lines[idx]
        if not header_pattern.match(line):
            continue
        indent = _indent_width(line)
        if idx != line_index and indent > selected_indent:
            continue
        end = _python_block_end(lines, idx, indent)
        if end >= line_index:
            start = _include_python_decorators(lines, idx)
            best = (start, end)
            break
    if not best:
        return None
    start, end = best
    header = lines[start].strip()
    for idx in range(start, min(end + 1, start + 5)):
        if header_pattern.match(lines[idx]):
            header = lines[idx].strip()
            break
    label = _classify_header(header)
    return DetectedBlock(label, start + 1, end + 1, _format_block(lines, start, end, line_index))


def _python_block_end(lines: list[str], start: int, header_indent: int) -> int:
    end = start
    for idx in range(start + 1, len(lines)):
        line = lines[idx]
        stripped = line.strip()
        if not stripped:
            end = idx
            continue
        if stripped.startswith("#"):
            end = idx
            continue
        indent = _indent_width(line)
        if indent <= header_indent:
            return max(start, idx - 1)
        end = idx
    return end


def _include_python_decorators(lines: list[str], header_idx: int) -> int:
    idx = header_idx - 1
    while idx >= 0 and lines[idx].lstrip().startswith("@"):
        idx -= 1
    return idx + 1


def _detect_brace_block(lines: list[str], line_index: int) -> DetectedBlock | None:
    candidates: list[tuple[int, int]] = []
    for idx in range(0, line_index + 1):
        if "{" not in lines[idx]:
            continue
        end = _matching_brace_line(lines, idx)
        if end is not None and end >= line_index:
            candidates.append((idx, end))
    if not candidates:
        return None
    start, end = sorted(candidates, key=lambda pair: (pair[1] - pair[0], -pair[0]))[0]
    header = lines[start].strip()
    label = _classify_header(header)
    return DetectedBlock(label, start + 1, end + 1, _format_block(lines, start, end, line_index))


def _matching_brace_line(lines: list[str], start: int) -> int | None:
    depth = 0
    opened = False
    for idx in range(start, len(lines)):
        scrubbed = _remove_simple_strings_and_comments(lines[idx])
        depth += scrubbed.count("{")
        if scrubbed.count("{"):
            opened = True
        depth -= scrubbed.count("}")
        if opened and depth <= 0:
            return idx
    return None


def _remove_simple_strings_and_comments(line: str) -> str:
    line = re.sub(r"//.*", "", line)
    line = re.sub(r"/\*.*?\*/", "", line)
    line = re.sub(r'"(?:\\.|[^"\\])*"', '""', line)
    line = re.sub(r"'(?:\\.|[^'\\])*'", "''", line)
    line = re.sub(r"`(?:\\.|[^`\\])*`", "``", line)
    return line


def _detect_html_tag_block(lines: list[str], line_index: int) -> DetectedBlock | None:
    tag_pattern = re.compile(r"<(/?)([A-Za-z][\w:-]*)([^>]*)>")
    stack: list[tuple[str, int]] = []
    for idx in range(0, line_index + 1):
        for match in tag_pattern.finditer(lines[idx]):
            closing, tag, rest = match.groups()
            tag_key = tag.casefold()
            if tag_key in VOID_TAGS or rest.strip().endswith("/"):
                continue
            if closing:
                for stack_idx in range(len(stack) - 1, -1, -1):
                    if stack[stack_idx][0].casefold() == tag_key:
                        del stack[stack_idx:]
                        break
            else:
                stack.append((tag, idx))
    if not stack:
        return None
    tag, start = stack[-1]
    end = _find_closing_tag(lines, start, tag)
    if end is None or end < line_index:
        end = min(len(lines) - 1, line_index + 8)
    label = f"HTML/JSX tag <{tag}>"
    return DetectedBlock(label, start + 1, end + 1, _format_block(lines, start, end, line_index))


def _find_closing_tag(lines: list[str], start: int, tag: str) -> int | None:
    open_pattern = re.compile(rf"<{re.escape(tag)}(\s|>|/)", re.IGNORECASE)
    close_pattern = re.compile(rf"</{re.escape(tag)}\s*>", re.IGNORECASE)
    depth = 0
    for idx in range(start, len(lines)):
        depth += len(open_pattern.findall(lines[idx]))
        depth -= len(close_pattern.findall(lines[idx]))
        if depth <= 0 and idx > start:
            return idx
    return None


def _format_block(lines: list[str], start: int, end: int, selected_idx: int, max_lines: int = 120) -> str:
    total = end - start + 1
    display_start = start
    display_end = end
    omitted_top = False
    omitted_bottom = False
    if total > max_lines:
        half = max_lines // 2
        display_start = max(start, selected_idx - half)
        display_end = min(end, display_start + max_lines - 1)
        if display_end - display_start + 1 < max_lines:
            display_start = max(start, display_end - max_lines + 1)
        omitted_top = display_start > start
        omitted_bottom = display_end < end

    formatted: list[str] = []
    if omitted_top:
        formatted.append(f"... omitted lines {start + 1}-{display_start} ...")
    for idx in range(display_start, display_end + 1):
        marker = ">" if idx == selected_idx else " "
        formatted.append(f"{marker} {idx + 1:4d} | {lines[idx].rstrip()}")
    if omitted_bottom:
        formatted.append(f"... omitted lines {display_end + 2}-{end + 1} ...")
    return "\n".join(formatted)


def _indent_width(line: str) -> int:
    expanded = line.replace("\t", "    ")
    return len(expanded) - len(expanded.lstrip(" "))


def _classify_header(header: str) -> str:
    stripped = header.strip()
    if re.search(r"\bclass\s+\w+", stripped):
        return "class"
    if re.search(r"\b(async\s+)?function\b|\b(def|async\s+def)\b", stripped):
        return "function"
    if re.search(r"\b(if|elif|else|switch|case)\b", stripped):
        return "conditional"
    if re.search(r"\b(for|while|foreach)\b", stripped):
        return "loop"
    if re.search(r"\btry\b|\bcatch\b|\bexcept\b|\bfinally\b", stripped):
        return "exception handling"
    if re.search(r"\b(router|app)\.(get|post|put|patch|delete)\s*\(", stripped):
        return "route handler"
    if "=>" in stripped:
        if re.search(r"\b[A-Z][A-Za-z0-9_]*\s*=", stripped):
            return "React component or callback"
        return "arrow function"
    if stripped.startswith("@"):
        return "decorated block"
    if stripped.startswith("<"):
        return "HTML/JSX tag"
    return "code block"
