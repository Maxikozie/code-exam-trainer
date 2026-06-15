from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import QObject, pyqtSignal

from ai.gemini_evaluator import GeminiEvaluationError, GeminiEvaluator
from core.candidate import ProgressState, QuestionCandidate
from core.progress import ProgressRepository
from core.scanner import ScanError, SourceScanner


class ScanWorker(QObject):
    finished = pyqtSignal(object, str, str, object)
    error = pyqtSignal(str)

    def __init__(self, project_root: str, source_root: str, target: str, progress_path: str):
        super().__init__()
        self.project_root = project_root
        self.source_root = source_root
        self.target = target
        self.progress_path = progress_path

    def run(self) -> None:
        try:
            scanner = SourceScanner(Path(self.project_root), Path(self.source_root), self.target)
            candidates = scanner.scan()
            progress = ProgressRepository(Path(self.progress_path)).load_state(
                scanner.project_fingerprint,
                self.project_root,
                self.target,
            )
            self.finished.emit(candidates, str(scanner.source_root), scanner.project_fingerprint, progress)
        except ScanError as exc:
            self.error.emit(str(exc))
        except Exception as exc:
            self.error.emit(f"Scanning failed: {exc}")


class EvaluationWorker(QObject):
    finished = pyqtSignal(object)
    error = pyqtSignal(str, str)

    def __init__(self, candidate: QuestionCandidate, answer: str, api_key: str, model: str):
        super().__init__()
        self.candidate = candidate
        self.answer = answer
        self.api_key = api_key
        self.model = model

    def run(self) -> None:
        try:
            evaluator = GeminiEvaluator(self.api_key, self.model)
            result = evaluator.evaluate(self.candidate, self.answer)
            self.finished.emit(result)
        except GeminiEvaluationError as exc:
            self.error.emit(exc.friendly_message, exc.raw_message)
        except Exception as exc:
            self.error.emit("Gemini evaluation failed. You can continue in offline mode.", str(exc))


class SaveProgressWorker(QObject):
    finished = pyqtSignal()
    error = pyqtSignal(str)

    def __init__(self, progress_path: str, state: ProgressState):
        super().__init__()
        self.progress_path = progress_path
        self.state = ProgressState.from_json(state.to_json())

    def run(self) -> None:
        try:
            ProgressRepository(Path(self.progress_path)).save_state(self.state)
            self.finished.emit()
        except Exception as exc:
            self.error.emit(f"Could not save progress: {exc}")
