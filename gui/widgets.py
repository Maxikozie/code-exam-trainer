from __future__ import annotations

import html
import re

from PyQt6.QtCore import QTimer
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import QTextBrowser

from core.candidate import AnswerResult, QuestionCandidate


class CodeSnippetView(QTextBrowser):
    def __init__(self):
        super().__init__()
        self.dark_mode = False
        font = QFont("Consolas")
        font.setStyleHint(QFont.StyleHint.Monospace)
        self.setFont(font)
        self.setOpenExternalLinks(False)
        self.setMinimumHeight(220)

    def set_theme(self, dark_mode: bool) -> None:
        self.dark_mode = dark_mode

    def show_candidate(self, candidate: QuestionCandidate) -> None:
        self.show_formatted_lines(candidate.surrounding_context.splitlines())

    def show_file_lines(self, lines: list[str], selected_line_number: int) -> None:
        formatted = []
        for idx, line in enumerate(lines, start=1):
            marker = ">" if idx == selected_line_number else " "
            formatted.append(f"{marker} {idx:4d} | {line.rstrip()}")
        self.show_formatted_lines(formatted, scroll_to_selected=True)

    def show_formatted_lines(self, raw_lines: list[str], scroll_to_selected: bool = False) -> None:
        lines = []
        for raw_line in raw_lines:
            escaped = html.escape(raw_line)
            if re.match(r"&gt;\s+\d+\s+\|", escaped):
                lines.append(f'<a name="selected"></a><span class="selected">{escaped}</span>')
            else:
                lines.append(escaped)
        code = "\n".join(lines)
        css = self._theme_css()
        self.setHtml(
            f"""
            <style>
            {css}
            pre {{ font-family: Consolas, 'Courier New', monospace; font-size: 12px; line-height: 1.35; }}
            .selected {{ background: {self._highlight_background()}; color: {self._highlight_text()}; }}
            </style>
            <pre>{code}</pre>
            """
        )
        if scroll_to_selected:
            QTimer.singleShot(0, lambda: self.scrollToAnchor("selected"))

    def _theme_css(self) -> str:
        if self.dark_mode:
            return "body { background: #0f172a; color: #e5e7eb; }"
        return "body { background: #fbfbfd; color: #1f2937; }"

    def _highlight_background(self) -> str:
        return "#4c1d95" if self.dark_mode else "#dcfce7"

    def _highlight_text(self) -> str:
        return "#f5f3ff" if self.dark_mode else "#111827"


def format_feedback(result: AnswerResult) -> str:
    if result.error:
        return result.error
    parts: list[str] = []
    if result.score is not None:
        parts.append(f"Score: {result.score}/10")
    if result.correct_points:
        parts.append("\nCorrect points:\n" + bullet_list(result.correct_points))
    if result.missing_points:
        parts.append("\nMissing points:\n" + bullet_list(result.missing_points))
    if result.model_answer:
        parts.append("\nModel answer:\n" + result.model_answer)
    parts.append("\nReview again: " + ("yes" if result.review_again else "no"))
    return "\n".join(parts).strip()


def bullet_list(items: list[str]) -> str:
    return "\n".join(f"- {item}" for item in items)


OFFLINE_CHECKLIST = """Offline oral-exam checklist:

- What does this line or block do?
- Why is it needed?
- What variables, state, props, request data, or database data does it use?
- What data does it change?
- What happens before it?
- What happens after it?
- Is there async behavior?
- Are there side effects?
- Are there edge cases?
- Are there errors being handled?
- Is there anything security-sensitive?
- How would you explain this clearly in an oral exam?"""
