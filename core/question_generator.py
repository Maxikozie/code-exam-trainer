from __future__ import annotations

import math
import random
from collections import defaultdict
from dataclasses import dataclass

from core.candidate import ProgressState, QuestionCandidate


RANDOM_MODE = "Random mode"
FULL_COVERAGE_MODE = "Full coverage mode"
REVIEW_MODE = "Review mode"
MODES = (RANDOM_MODE, FULL_COVERAGE_MODE, REVIEW_MODE)
CSS_EXTENSION_WEIGHT = 0.25


@dataclass(frozen=True)
class FileCoverage:
    relative_path: str
    total: int
    asked: int
    remaining: int
    percent: float


class QuestionGenerator:
    def __init__(self, candidates: list[QuestionCandidate], rng: random.Random | None = None):
        self.candidates = list(candidates)
        self.rng = rng or random.Random()
        self.by_id = {candidate.id: candidate for candidate in self.candidates}
        self.by_file: dict[str, list[QuestionCandidate]] = defaultdict(list)
        for candidate in self.candidates:
            self.by_file[candidate.relative_path].append(candidate)

    def next_question(
        self,
        mode: str,
        progress: ProgressState,
        low_score_threshold: int = 6,
    ) -> QuestionCandidate | None:
        if mode == FULL_COVERAGE_MODE:
            return self.next_full_coverage(progress)
        if mode == REVIEW_MODE:
            return self.next_review(progress, low_score_threshold)
        return self.next_random(progress)

    def next_full_coverage(self, progress: ProgressState) -> QuestionCandidate | None:
        never_asked = [candidate for candidate in self.candidates if candidate.id not in progress.asked_ids]
        if not never_asked:
            return None
        return sorted(
            never_asked,
            key=lambda c: (
                self._coverage_extension_priority(c.relative_path),
                c.relative_path.casefold(),
                c.line_number,
                c.id,
            ),
        )[0]

    def next_random(self, progress: ProgressState) -> QuestionCandidate | None:
        if not self.candidates:
            return None
        recent_ids = {
            item.get("question_id")
            for item in progress.answer_history[-15:]
            if isinstance(item, dict)
        }
        files = list(self.by_file.keys())
        weights = [self._file_random_weight(file) for file in files]
        for _ in range(10):
            chosen_file = self.rng.choices(files, weights=weights, k=1)[0]
            pool = [candidate for candidate in self.by_file[chosen_file] if candidate.id not in recent_ids]
            if pool:
                return self.rng.choice(pool)
        return self.rng.choice(self.candidates)

    def _file_random_weight(self, relative_path: str) -> float:
        base_weight = math.sqrt(len(self.by_file[relative_path]))
        if relative_path.casefold().endswith((".css", ".scss")):
            return max(0.1, base_weight * CSS_EXTENSION_WEIGHT)
        return base_weight

    def _coverage_extension_priority(self, relative_path: str) -> int:
        lower = relative_path.casefold()
        if lower.endswith((".js", ".jsx", ".ts", ".tsx", ".java", ".py", ".cs")):
            return 0
        if lower.endswith(".html"):
            return 1
        if lower.endswith(".json"):
            return 2
        if lower.endswith((".css", ".scss")):
            return 3
        return 2

    def next_review(self, progress: ProgressState, low_score_threshold: int = 6) -> QuestionCandidate | None:
        review_ids: set[str] = set(progress.review_ids)
        review_ids.update(
            question_id
            for question_id, score in progress.scores.items()
            if score <= low_score_threshold
        )
        if not review_ids:
            return None
        review_candidates = [self.by_id[qid] for qid in review_ids if qid in self.by_id]
        if not review_candidates:
            return None

        def priority(candidate: QuestionCandidate) -> tuple[int, int, str]:
            score = progress.scores.get(candidate.id, 99)
            last_seen = progress.last_seen.get(candidate.id, "")
            is_flagged = 0 if candidate.id in progress.review_ids else 1
            return (is_flagged, score, last_seen)

        return sorted(review_candidates, key=priority)[0]

    def coverage_summary(self, progress: ProgressState) -> dict[str, float | int]:
        total = len(self.candidates)
        asked = len({candidate.id for candidate in self.candidates if candidate.id in progress.asked_ids})
        remaining = max(0, total - asked)
        files_total = len(self.by_file)
        files_covered = sum(
            1
            for candidates in self.by_file.values()
            if any(candidate.id in progress.asked_ids for candidate in candidates)
        )
        low_scores = sum(1 for score in progress.scores.values() if score <= 6)
        return {
            "total": total,
            "asked": asked,
            "remaining": remaining,
            "percent": (asked / total * 100.0) if total else 0.0,
            "files_total": files_total,
            "files_covered": files_covered,
            "known": len(progress.known_ids),
            "review": len(progress.review_ids),
            "low_scores": low_scores,
        }

    def coverage_by_file(self, progress: ProgressState) -> list[FileCoverage]:
        rows: list[FileCoverage] = []
        for relative_path, candidates in sorted(self.by_file.items()):
            total = len(candidates)
            asked = len([candidate for candidate in candidates if candidate.id in progress.asked_ids])
            remaining = max(0, total - asked)
            percent = (asked / total * 100.0) if total else 0.0
            rows.append(FileCoverage(relative_path, total, asked, remaining, percent))
        return rows

    def current_file_coverage(self, candidate: QuestionCandidate, progress: ProgressState) -> FileCoverage:
        candidates = self.by_file.get(candidate.relative_path, [])
        total = len(candidates)
        asked = len([item for item in candidates if item.id in progress.asked_ids])
        remaining = max(0, total - asked)
        percent = (asked / total * 100.0) if total else 0.0
        return FileCoverage(candidate.relative_path, total, asked, remaining, percent)
