from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class DetectedBlock:
    label: str
    start_line: int
    end_line: int
    text: str


@dataclass(frozen=True)
class QuestionCandidate:
    id: str
    project_fingerprint: str
    file_path: str
    relative_path: str
    line_number: int
    selected_line: str
    surrounding_context: str
    detected_block: str
    block_label: str
    candidate_type: str
    difficulty: str


@dataclass
class AnswerResult:
    question_id: str
    user_answer: str
    score: int | None = None
    correct_points: list[str] = field(default_factory=list)
    missing_points: list[str] = field(default_factory=list)
    model_answer: str = ""
    review_again: bool = False
    raw_response: str = ""
    error: str = ""


@dataclass
class ProgressState:
    project_fingerprint: str
    project_root: str
    target: str
    selected_mode: str = "Random mode"
    asked_ids: set[str] = field(default_factory=set)
    known_ids: set[str] = field(default_factory=set)
    review_ids: set[str] = field(default_factory=set)
    scores: dict[str, int] = field(default_factory=dict)
    last_seen: dict[str, str] = field(default_factory=dict)
    answer_history: list[dict[str, Any]] = field(default_factory=list)
    coverage: dict[str, Any] = field(default_factory=dict)
    last_session_date: str = ""
    last_selected_model: str = "gemini-2.5-flash-lite"
    settings: dict[str, Any] = field(default_factory=dict)

    @property
    def namespace(self) -> str:
        return f"{self.project_fingerprint}:{self.target}"

    def to_json(self) -> dict[str, Any]:
        return {
            "project_fingerprint": self.project_fingerprint,
            "project_root": self.project_root,
            "target": self.target,
            "selected_mode": self.selected_mode,
            "asked_ids": sorted(self.asked_ids),
            "known_ids": sorted(self.known_ids),
            "review_ids": sorted(self.review_ids),
            "scores": self.scores,
            "last_seen": self.last_seen,
            "answer_history": self.answer_history[-1000:],
            "coverage": self.coverage,
            "last_session_date": self.last_session_date,
            "last_selected_model": self.last_selected_model,
            "settings": self.settings,
        }

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> "ProgressState":
        return cls(
            project_fingerprint=str(data.get("project_fingerprint", "")),
            project_root=str(data.get("project_root", "")),
            target=str(data.get("target", "")),
            selected_mode=str(data.get("selected_mode", "Random mode")),
            asked_ids=set(data.get("asked_ids", [])),
            known_ids=set(data.get("known_ids", [])),
            review_ids=set(data.get("review_ids", [])),
            scores={str(k): int(v) for k, v in data.get("scores", {}).items()},
            last_seen={str(k): str(v) for k, v in data.get("last_seen", {}).items()},
            answer_history=list(data.get("answer_history", [])),
            coverage=dict(data.get("coverage", {})),
            last_session_date=str(data.get("last_session_date", "")),
            last_selected_model=str(data.get("last_selected_model", "gemini-2.5-flash-lite")),
            settings=dict(data.get("settings", {})),
        )
