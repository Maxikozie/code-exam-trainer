from __future__ import annotations

import json
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from core.candidate import AnswerResult, ProgressState, QuestionCandidate


class ProgressRepository:
    def __init__(self, path: Path):
        self.path = path

    def _read_all(self) -> dict[str, Any]:
        if not self.path.exists():
            return {"projects": {}}
        try:
            with self.path.open("r", encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, json.JSONDecodeError):
            return {"projects": {}}
        if not isinstance(data, dict):
            return {"projects": {}}
        data.setdefault("projects", {})
        return data

    def load_state(self, project_fingerprint: str, project_root: str, target: str) -> ProgressState:
        namespace = f"{project_fingerprint}:{target}"
        data = self._read_all()
        raw = data.get("projects", {}).get(namespace)
        if isinstance(raw, dict):
            state = ProgressState.from_json(raw)
            state.project_root = project_root
            return state
        return ProgressState(
            project_fingerprint=project_fingerprint,
            project_root=project_root,
            target=target,
        )

    def save_state(self, state: ProgressState) -> None:
        data = self._read_all()
        data.setdefault("projects", {})
        to_save = replace(state)
        to_save.last_session_date = utc_now()
        data["projects"][to_save.namespace] = to_save.to_json()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.path.with_suffix(".tmp")
        with tmp_path.open("w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=2, sort_keys=True)
        tmp_path.replace(self.path)

    def reset_state(self, project_fingerprint: str, target: str) -> None:
        namespace = f"{project_fingerprint}:{target}"
        data = self._read_all()
        data.setdefault("projects", {})
        data["projects"].pop(namespace, None)
        self._write_all(data)

    def reset_all(self) -> None:
        self._write_all({"projects": {}})

    def _write_all(self, data: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.path.with_suffix(".tmp")
        with tmp_path.open("w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=2, sort_keys=True)
        tmp_path.replace(self.path)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def record_answer(
    state: ProgressState,
    candidate: QuestionCandidate,
    user_answer: str,
    result: AnswerResult | None,
    low_score_threshold: int,
) -> None:
    now = utc_now()
    state.asked_ids.add(candidate.id)
    state.last_seen[candidate.id] = now
    state.answer_history.append(
        {
            "question_id": candidate.id,
            "relative_path": candidate.relative_path,
            "line_number": candidate.line_number,
            "answered_at": now,
            "score": result.score if result else None,
            "review_again": bool(result.review_again) if result else False,
            "answer_preview": user_answer[:300],
        }
    )
    if len(state.answer_history) > 1000:
        state.answer_history = state.answer_history[-1000:]
    if result and result.score is not None:
        state.scores[candidate.id] = result.score
        if result.score <= low_score_threshold or result.review_again:
            state.review_ids.add(candidate.id)
    elif result and result.review_again:
        state.review_ids.add(candidate.id)


def mark_known(state: ProgressState, candidate_id: str) -> None:
    state.asked_ids.add(candidate_id)
    state.last_seen[candidate_id] = utc_now()
    state.known_ids.add(candidate_id)
    state.review_ids.discard(candidate_id)


def mark_for_review(state: ProgressState, candidate_id: str) -> None:
    state.asked_ids.add(candidate_id)
    state.last_seen[candidate_id] = utc_now()
    state.review_ids.add(candidate_id)
    state.known_ids.discard(candidate_id)
