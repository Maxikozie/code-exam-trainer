from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from PyQt6.QtCore import Qt, QThread
from PyQt6.QtGui import QCloseEvent
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from core.candidate import AnswerResult, ProgressState, QuestionCandidate
from core.progress import ProgressRepository, mark_for_review, mark_known, record_answer
from core.question_generator import FULL_COVERAGE_MODE, MODES, RANDOM_MODE, REVIEW_MODE, QuestionGenerator
from core.scanner import read_text_lines
from core.settings import (
    AI_MODEL_OPTIONS,
    AI_PROVIDER_DEEPSEEK,
    AI_PROVIDER_GEMINI,
    DEFAULT_AI_PROVIDER,
    DEFAULT_DEEPSEEK_BASE_URL,
    DEFAULT_DEEPSEEK_MODEL,
    DEFAULT_GEMINI_MODEL,
    AppSettings,
    save_env_file,
)
from gui.widgets import OFFLINE_CHECKLIST, CodeSnippetView, format_feedback
from gui.workers import EvaluationWorker, SaveProgressWorker, ScanWorker
from utils.paths import default_project_root, env_file_path, progress_file_path


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Code Exam Trainer")
        self.settings = AppSettings.load(Path(__file__).resolve().parents[1])
        self.progress_repo = ProgressRepository(progress_file_path())
        self.project_root: Path | None = None
        self.source_root: Path | None = None
        self.project_fingerprint = ""
        self.candidates: list[QuestionCandidate] = []
        self.generator: QuestionGenerator | None = None
        self.progress: ProgressState | None = None
        self.current_candidate: QuestionCandidate | None = None
        self.last_feedback: str = ""
        self.dark_mode = False
        self.showing_full_file = False
        self.current_ai_provider = self.settings.ai_provider or DEFAULT_AI_PROVIDER
        self.api_keys = {
            AI_PROVIDER_GEMINI: self.settings.gemini_api_key,
            AI_PROVIDER_DEEPSEEK: self.settings.deepseek_api_key,
        }
        self.provider_models = {
            AI_PROVIDER_GEMINI: self.settings.gemini_model or DEFAULT_GEMINI_MODEL,
            AI_PROVIDER_DEEPSEEK: self.settings.deepseek_model or DEFAULT_DEEPSEEK_MODEL,
        }
        self._threads: list[QThread] = []
        self._workers: list[object] = []

        self._build_ui()
        self._apply_style()
        self._set_session_controls_enabled(False)
        self.statusBar().showMessage("Select a project folder and start a study session.")

    def _build_ui(self) -> None:
        central = QWidget()
        root_layout = QVBoxLayout(central)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(self._build_left_panel())
        splitter.addWidget(self._build_session_panel())
        splitter.setSizes([430, 890])
        root_layout.addWidget(splitter)
        self.setCentralWidget(central)

    def _build_left_panel(self) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout(panel)

        project_group = QGroupBox("Project")
        project_layout = QGridLayout(project_group)
        self.project_input = QLineEdit(str(default_project_root()))
        self.project_input.setPlaceholderText("Choose the project root folder")
        browse_button = QPushButton("Select project folder")
        browse_button.clicked.connect(self._choose_project_folder)
        self.target_combo = QComboBox()
        self.target_combo.addItems(["Client", "Server"])
        self.mode_combo = QComboBox()
        self.mode_combo.addItems(MODES)
        self.start_button = QPushButton("Start session")
        self.start_button.clicked.connect(self.start_session)
        project_layout.addWidget(QLabel("Root"), 0, 0)
        project_layout.addWidget(self.project_input, 0, 1)
        project_layout.addWidget(browse_button, 1, 1)
        project_layout.addWidget(QLabel("Target"), 2, 0)
        project_layout.addWidget(self.target_combo, 2, 1)
        project_layout.addWidget(QLabel("Mode"), 3, 0)
        project_layout.addWidget(self.mode_combo, 3, 1)
        project_layout.addWidget(self.start_button, 4, 1)
        layout.addWidget(project_group)

        settings_group = QGroupBox("AI Settings")
        settings_layout = QFormLayout(settings_group)
        self.ai_enabled_checkbox = QCheckBox("Enable AI evaluation")
        self.ai_enabled_checkbox.setChecked(self.settings.ai_enabled)
        self.provider_combo = QComboBox()
        self.provider_combo.addItems([AI_PROVIDER_GEMINI, AI_PROVIDER_DEEPSEEK])
        self.provider_combo.setCurrentText(self.current_ai_provider)
        self.model_combo = QComboBox()
        self.model_combo.setEditable(True)
        self._populate_model_combo(self.current_ai_provider, self.provider_models[self.current_ai_provider])
        self.api_key_input = QLineEdit(self.api_keys.get(self.current_ai_provider, ""))
        self.api_key_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.api_key_input.setPlaceholderText(self._api_key_env_name(self.current_ai_provider))
        self.deepseek_base_url_label = QLabel("DeepSeek base URL")
        self.deepseek_base_url_input = QLineEdit(self.settings.deepseek_base_url or DEFAULT_DEEPSEEK_BASE_URL)
        self.low_score_spin = QSpinBox()
        self.low_score_spin.setRange(0, 10)
        self.low_score_spin.setValue(self.settings.low_score_threshold)
        self.dark_mode_checkbox = QCheckBox("Dark mode")
        self.dark_mode_checkbox.toggled.connect(self._toggle_dark_mode)
        self.cost_warning = QLabel(self._cost_warning_for_provider(self.current_ai_provider))
        self.cost_warning.setWordWrap(True)
        save_env_button = QPushButton("Save key to .env")
        save_env_button.clicked.connect(self._save_key_to_env)
        settings_layout.addRow(self.ai_enabled_checkbox)
        settings_layout.addRow("Provider", self.provider_combo)
        settings_layout.addRow("Model", self.model_combo)
        settings_layout.addRow("API key", self.api_key_input)
        settings_layout.addRow(self.deepseek_base_url_label, self.deepseek_base_url_input)
        settings_layout.addRow("Low-score review threshold", self.low_score_spin)
        settings_layout.addRow(self.dark_mode_checkbox)
        settings_layout.addRow(self.cost_warning)
        settings_layout.addRow(save_env_button)
        layout.addWidget(settings_group)
        self.provider_combo.currentTextChanged.connect(self._provider_changed)
        self._sync_provider_specific_fields()

        stats_group = QGroupBox("Session Stats")
        stats_layout = QFormLayout(stats_group)
        self.stats_labels: dict[str, QLabel] = {}
        for key, label in [
            ("answered", "Questions answered"),
            ("average", "Average AI score"),
            ("known", "Marked known"),
            ("review", "Marked for review"),
            ("files", "Files covered"),
            ("coverage", "Coverage"),
            ("remaining", "Remaining"),
        ]:
            value = QLabel("-")
            self.stats_labels[key] = value
            stats_layout.addRow(label, value)
        layout.addWidget(stats_group)

        coverage_group = QGroupBox("Coverage by File")
        coverage_layout = QVBoxLayout(coverage_group)
        self.coverage_table = QTableWidget(0, 5)
        self.coverage_table.setHorizontalHeaderLabels(["File", "Total", "Asked", "Remaining", "%"])
        self.coverage_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for column in range(1, 5):
            self.coverage_table.horizontalHeader().setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        self.coverage_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        coverage_layout.addWidget(self.coverage_table)
        layout.addWidget(coverage_group, 1)

        reset_row = QHBoxLayout()
        self.reset_coverage_button = QPushButton("Reset coverage progress")
        self.reset_coverage_button.clicked.connect(self.reset_current_progress)
        self.reset_all_button = QPushButton("Reset all progress")
        self.reset_all_button.clicked.connect(self.reset_all_progress)
        reset_row.addWidget(self.reset_coverage_button)
        reset_row.addWidget(self.reset_all_button)
        layout.addLayout(reset_row)
        return panel

    def _build_session_panel(self) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout(panel)

        question_group = QGroupBox("Current Question")
        question_layout = QVBoxLayout(question_group)
        self.question_title = QLabel("No question loaded")
        self.question_title.setWordWrap(True)
        self.question_meta = QLabel("")
        self.question_meta.setWordWrap(True)
        self.selected_line = QLabel("")
        self.selected_line.setWordWrap(True)
        self.code_view = CodeSnippetView()
        question_layout.addWidget(self.question_title)
        question_layout.addWidget(self.question_meta)
        question_layout.addWidget(self.selected_line)
        question_layout.addWidget(self.code_view)
        layout.addWidget(question_group, 3)

        answer_group = QGroupBox("Your Explanation")
        answer_layout = QVBoxLayout(answer_group)
        self.answer_edit = QTextEdit()
        self.answer_edit.setPlaceholderText("Type the explanation you would give out loud in the oral exam.")
        self.answer_edit.setMinimumHeight(80)
        self.answer_edit.setMaximumHeight(120)
        answer_layout.addWidget(self.answer_edit)
        layout.addWidget(answer_group, 1)

        primary_button_row = QHBoxLayout()
        self.next_button = QPushButton("Next question")
        self.next_button.clicked.connect(self.next_question)
        self.submit_button = QPushButton("Submit answer")
        self.submit_button.clicked.connect(self.submit_answer)
        self.show_feedback_button = QPushButton("Show feedback")
        self.show_feedback_button.clicked.connect(self.show_feedback)
        self.known_button = QPushButton("Mark as known")
        self.known_button.clicked.connect(self.mark_current_known)
        self.review_button = QPushButton("Mark for review")
        self.review_button.clicked.connect(self.mark_current_for_review)
        for button in [
            self.next_button,
            self.submit_button,
            self.show_feedback_button,
            self.known_button,
            self.review_button,
        ]:
            primary_button_row.addWidget(button)
        layout.addLayout(primary_button_row)

        context_button_row = QHBoxLayout()
        self.context_button = QPushButton("Show suggested answer/context")
        self.context_button.clicked.connect(self.show_suggested_context)
        self.full_file_button = QPushButton("Show full file")
        self.full_file_button.clicked.connect(self.toggle_file_context)
        self.open_ide_button = QPushButton("Open in IDE")
        self.open_ide_button.clicked.connect(self.open_current_file_in_ide)
        self.reset_session_button = QPushButton("Reset session")
        self.reset_session_button.clicked.connect(self.reset_session_display)
        for button in [
            self.context_button,
            self.full_file_button,
            self.open_ide_button,
            self.reset_session_button,
        ]:
            context_button_row.addWidget(button)
        layout.addLayout(context_button_row)

        feedback_group = QGroupBox("Feedback")
        feedback_layout = QVBoxLayout(feedback_group)
        self.feedback_edit = QTextEdit()
        self.feedback_edit.setReadOnly(True)
        self.feedback_edit.setMinimumHeight(260)
        feedback_layout.addWidget(self.feedback_edit)
        layout.addWidget(feedback_group, 3)
        return panel

    def _populate_model_combo(self, provider: str, selected_model: str = "") -> None:
        if not hasattr(self, "model_combo"):
            return
        options = AI_MODEL_OPTIONS.get(provider, AI_MODEL_OPTIONS[AI_PROVIDER_GEMINI])
        selected = selected_model or self._default_model_for_provider(provider)
        self.model_combo.blockSignals(True)
        self.model_combo.clear()
        self.model_combo.addItems(options)
        self.model_combo.setCurrentText(selected)
        self.model_combo.blockSignals(False)

    def _provider_changed(self, provider: str) -> None:
        if provider not in AI_MODEL_OPTIONS:
            provider = DEFAULT_AI_PROVIDER
        self._store_current_provider_inputs()
        self.current_ai_provider = provider
        self._populate_model_combo(provider, self.provider_models.get(provider, self._default_model_for_provider(provider)))
        self.api_key_input.setText(self.api_keys.get(provider, ""))
        self.api_key_input.setPlaceholderText(self._api_key_env_name(provider))
        self.cost_warning.setText(self._cost_warning_for_provider(provider))
        self._sync_provider_specific_fields()
        self._save_settings_only()

    def _store_current_provider_inputs(self) -> None:
        if not hasattr(self, "api_key_input") or not hasattr(self, "model_combo"):
            return
        provider = self.current_ai_provider if self.current_ai_provider in AI_MODEL_OPTIONS else DEFAULT_AI_PROVIDER
        self.api_keys[provider] = self.api_key_input.text().strip()
        self.provider_models[provider] = self.model_combo.currentText().strip() or self._default_model_for_provider(provider)

    def _current_provider(self) -> str:
        if not hasattr(self, "provider_combo"):
            return self.current_ai_provider
        provider = self.provider_combo.currentText()
        return provider if provider in AI_MODEL_OPTIONS else DEFAULT_AI_PROVIDER

    def _current_model(self) -> str:
        if not hasattr(self, "model_combo"):
            return self.provider_models.get(self.current_ai_provider, self._default_model_for_provider(self.current_ai_provider))
        provider = self._current_provider()
        return self.model_combo.currentText().strip() or self._default_model_for_provider(provider)

    def _current_api_key(self) -> str:
        self._store_current_provider_inputs()
        provider = self._current_provider()
        return self.api_keys.get(provider, "").strip() or os.getenv(self._api_key_env_name(provider), "").strip()

    def _default_model_for_provider(self, provider: str) -> str:
        if provider == AI_PROVIDER_DEEPSEEK:
            return DEFAULT_DEEPSEEK_MODEL
        return DEFAULT_GEMINI_MODEL

    def _api_key_env_name(self, provider: str) -> str:
        if provider == AI_PROVIDER_DEEPSEEK:
            return "DEEPSEEK_API_KEY"
        return "GEMINI_API_KEY"

    def _cost_warning_for_provider(self, provider: str) -> str:
        shared = "The app sends only the selected line, nearby context, detected block, and your explanation."
        if provider == AI_PROVIDER_DEEPSEEK:
            return (
                "DeepSeek API usage may incur costs after free credits. "
                "Check DeepSeek's data policy; prompts may be used for training unless you opt out. "
                + shared
            )
        return "Paid Gemini API usage may incur costs. " + shared

    def _sync_provider_specific_fields(self) -> None:
        is_deepseek = self.current_ai_provider == AI_PROVIDER_DEEPSEEK
        if hasattr(self, "deepseek_base_url_label"):
            self.deepseek_base_url_label.setVisible(is_deepseek)
            self.deepseek_base_url_input.setVisible(is_deepseek)

    def _apply_style(self) -> None:
        if hasattr(self, "code_view"):
            self.code_view.set_theme(self.dark_mode)
        if self.dark_mode:
            colors = {
                "window": "#111827",
                "panel": "#1f2937",
                "text": "#e5e7eb",
                "muted": "#9ca3af",
                "border": "#374151",
                "input": "#0f172a",
                "button": "#243244",
                "hover": "#35265a",
                "disabled": "#1f2937",
                "disabled_text": "#6b7280",
                "accent": "#4c1d95",
                "accent_border": "#a78bfa",
                "accent_text": "#f5f3ff",
                "header": "#182235",
            }
        else:
            colors = {
                "window": "#f6f7f9",
                "panel": "#ffffff",
                "text": "#1f2937",
                "muted": "#4b5563",
                "border": "#d1d5db",
                "input": "#ffffff",
                "button": "#f9fafb",
                "hover": "#e7f4ea",
                "disabled": "#eef0f3",
                "disabled_text": "#9ca3af",
                "accent": "#dcfce7",
                "accent_border": "#16a34a",
                "accent_text": "#14532d",
                "header": "#eef2f7",
            }
        self.setStyleSheet(
            f"""
            QMainWindow, QWidget {{ background: {colors["window"]}; color: {colors["text"]}; font-size: 13px; }}
            QGroupBox {{
                background: {colors["panel"]};
                border: 1px solid {colors["border"]};
                border-radius: 6px;
                margin-top: 10px;
                padding: 8px;
                font-weight: 600;
            }}
            QGroupBox::title {{
                subcontrol-origin: margin;
                left: 10px;
                padding: 0 4px;
                background: {colors["panel"]};
                color: {colors["text"]};
            }}
            QPushButton {{
                background: {colors["button"]};
                border: 1px solid {colors["border"]};
                border-radius: 5px;
                padding: 6px 10px;
                color: {colors["text"]};
            }}
            QPushButton:hover {{ background: {colors["hover"]}; border-color: {colors["accent_border"]}; }}
            QPushButton:disabled {{ color: {colors["disabled_text"]}; background: {colors["disabled"]}; }}
            QPushButton[confirmed="true"] {{
                background: {colors["accent"]};
                border: 1px solid {colors["accent_border"]};
                color: {colors["accent_text"]};
                font-weight: 600;
            }}
            QCheckBox {{
                background: transparent;
                color: {colors["text"]};
                spacing: 8px;
            }}
            QCheckBox::indicator {{
                width: 18px;
                height: 18px;
                border: 2px solid {colors["border"]};
                border-radius: 4px;
                background: {colors["input"]};
            }}
            QCheckBox::indicator:hover {{
                border-color: {colors["accent_border"]};
            }}
            QCheckBox::indicator:checked {{
                background: {colors["accent"]};
                border-color: {colors["accent_border"]};
            }}
            QLineEdit, QTextEdit, QComboBox, QSpinBox, QTableWidget, QTextBrowser {{
                background: {colors["input"]};
                border: 1px solid {colors["border"]};
                border-radius: 4px;
                padding: 4px;
                color: {colors["text"]};
            }}
            QHeaderView::section {{
                background: {colors["header"]};
                color: {colors["text"]};
                border: 1px solid {colors["border"]};
                padding: 4px;
            }}
            QTableWidget::item {{ border-bottom: 1px solid {colors["border"]}; }}
            QLabel {{ background: transparent; color: {colors["text"]}; }}
            """
        )
        if hasattr(self, "known_button"):
            self._refresh_mark_buttons()

    def _toggle_dark_mode(self, checked: bool) -> None:
        self.dark_mode = checked
        self._apply_style()
        if self.current_candidate:
            if self.showing_full_file:
                self._show_full_file_for_candidate(self.current_candidate)
            else:
                self.code_view.show_candidate(self.current_candidate)
        self._save_settings_only()
        self.statusBar().showMessage("Dark mode enabled." if checked else "Light mode enabled.")

    def _refresh_mark_buttons(self) -> None:
        if not hasattr(self, "known_button") or not hasattr(self, "review_button"):
            return
        known = bool(self.current_candidate and self.progress and self.current_candidate.id in self.progress.known_ids)
        review = bool(self.current_candidate and self.progress and self.current_candidate.id in self.progress.review_ids)
        self.known_button.setText("Known" if known else "Mark as known")
        self.review_button.setText("Review marked" if review else "Mark for review")
        self._set_button_confirmed(self.known_button, known)
        self._set_button_confirmed(self.review_button, review)

    def _set_button_confirmed(self, button: QPushButton, confirmed: bool) -> None:
        button.setProperty("confirmed", "true" if confirmed else "false")
        button.style().unpolish(button)
        button.style().polish(button)
        button.update()

    def _choose_project_folder(self) -> None:
        selected = QFileDialog.getExistingDirectory(
            self,
            "Select project root",
            self.project_input.text() or str(default_project_root()),
        )
        if selected:
            self.project_input.setText(selected)

    def start_session(self) -> None:
        project_root = Path(self.project_input.text().strip()).expanduser()
        if not project_root.exists() or not project_root.is_dir():
            self._show_warning("Project folder not selected", "Select an existing project root folder first.")
            return
        target = self.target_combo.currentText()
        source_root = self._resolve_source_folder(project_root, target)
        if source_root is None:
            return
        if not source_root.exists():
            self._show_warning("Source folder missing", f"The selected source folder does not exist:\n{source_root}")
            return

        self.project_root = project_root.resolve()
        self.source_root = source_root.resolve()
        self._set_busy(True, "Scanning source files...")
        worker = ScanWorker(str(self.project_root), str(self.source_root), target, str(progress_file_path()))
        thread = self._prepare_worker_thread(worker)
        worker.finished.connect(self._scan_finished)
        worker.error.connect(self._scan_failed)
        worker.finished.connect(thread.quit)
        worker.error.connect(thread.quit)
        thread.start()

    def _resolve_source_folder(self, project_root: Path, target: str) -> Path | None:
        if target == "Client":
            client_src = project_root / "client" / "src"
            if not (project_root / "client").exists():
                self._show_warning("Client folder missing", "The project root does not contain a client folder.")
                return None
            if not client_src.exists():
                self._show_warning("client/src missing", "The expected client source folder was not found: client/src")
                return None
            return client_src

        server_folder = project_root / "server"
        alpina_folder = server_folder / "alpina"
        expected = alpina_folder / "src"
        if expected.exists():
            return expected
        if not server_folder.exists():
            self._show_warning("Server folder missing", "The project root does not contain a server folder.")
            return None

        message = (
            "The expected server source folder was not found:\n"
            f"{expected}\n\nChoose how to continue."
        )
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle("server/alpina/src missing")
        box.setText(message)
        manual_button = box.addButton("Select manually", QMessageBox.ButtonRole.AcceptRole)
        fallback_button = None
        if alpina_folder.exists():
            fallback_button = box.addButton("Scan server/alpina", QMessageBox.ButtonRole.ActionRole)
        cancel_button = box.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        clicked = box.clickedButton()
        if clicked == manual_button:
            selected = QFileDialog.getExistingDirectory(self, "Select server source folder", str(server_folder))
            return Path(selected) if selected else None
        if fallback_button is not None and clicked == fallback_button:
            return alpina_folder
        if clicked == cancel_button:
            self.statusBar().showMessage("Server source folder selection cancelled.")
        return None

    def _scan_finished(
        self,
        candidates: list[QuestionCandidate],
        source_root: str,
        fingerprint: str,
        progress: ProgressState,
    ) -> None:
        self._set_busy(False, f"Loaded {len(candidates)} question candidates.")
        self.candidates = candidates
        self.source_root = Path(source_root)
        self.project_fingerprint = fingerprint
        target = self.target_combo.currentText()
        self.progress = progress
        self.progress.project_root = str(self.project_root or "")
        self.progress.target = target
        stored_dark_mode = self.progress.settings.get("dark_mode") if self.progress.settings else None
        if isinstance(stored_dark_mode, bool) and self.dark_mode_checkbox.isChecked() != stored_dark_mode:
            self.dark_mode_checkbox.setChecked(stored_dark_mode)
        stored_provider = self.progress.settings.get("ai_provider") if self.progress.settings else None
        if stored_provider in AI_MODEL_OPTIONS and self.provider_combo.currentText() != stored_provider:
            self.provider_combo.setCurrentText(stored_provider)
        stored_model = self.progress.settings.get("ai_model") if self.progress.settings else None
        if isinstance(stored_model, str) and stored_model.strip():
            self.model_combo.setCurrentText(stored_model.strip())
        self.progress.selected_mode = self.mode_combo.currentText()
        self.progress.last_selected_model = self._current_model()
        self.generator = QuestionGenerator(self.candidates)
        self._set_session_controls_enabled(True)
        self.update_stats()
        self.next_question()

    def _scan_failed(self, message: str) -> None:
        self._set_busy(False, "Scanning failed.")
        self._set_session_controls_enabled(False)
        self._show_warning("Could not start session", message)

    def next_question(self) -> None:
        if not self.generator or not self.progress:
            self._show_warning("No session", "Start a session before asking for a question.")
            return
        mode = self.mode_combo.currentText()
        candidate = self.generator.next_question(mode, self.progress, self.low_score_spin.value())
        if candidate is None:
            if mode == FULL_COVERAGE_MODE:
                self._handle_full_coverage_complete()
            elif mode == REVIEW_MODE:
                self._show_warning(
                    "Nothing to review",
                    "There are no review candidates yet. Mark questions for review or answer with low AI scores first.",
                )
            else:
                self._show_warning("No question", "No question candidates are available.")
            return
        self.current_candidate = candidate
        self.answer_edit.clear()
        self.feedback_edit.clear()
        self.last_feedback = ""
        self.showing_full_file = False
        self.full_file_button.setText("Show full file")
        self.submit_button.setEnabled(True)
        self._display_candidate(candidate)

    def _display_candidate(self, candidate: QuestionCandidate) -> None:
        self.question_title.setText(f"{candidate.relative_path}:{candidate.line_number}")
        block_text = candidate.block_label or "No enclosing block detected"
        ai_status = (
            f"AI: {self._current_provider()} / {self._current_model()}"
            if self.ai_enabled_checkbox.isChecked()
            else "Offline mode"
        )
        self.question_meta.setText(
            f"Type: {candidate.candidate_type} | Difficulty: {candidate.difficulty} | Block: {block_text} | {ai_status}"
        )
        self.selected_line.setText(f"Selected line: {candidate.selected_line.strip()}")
        self.code_view.show_candidate(candidate)
        self._refresh_mark_buttons()
        if self.generator and self.progress:
            file_cov = self.generator.current_file_coverage(candidate, self.progress)
            self.statusBar().showMessage(
                f"Current file coverage: {file_cov.asked}/{file_cov.total} ({file_cov.percent:.1f}%)."
            )

    def toggle_file_context(self) -> None:
        if not self.current_candidate:
            self._show_warning("No question", "Load a question before showing more file context.")
            return
        if self.showing_full_file:
            self.showing_full_file = False
            self.full_file_button.setText("Show full file")
            self.code_view.show_candidate(self.current_candidate)
            self.statusBar().showMessage("Showing the focused question snippet.")
            return
        self._show_full_file_for_candidate(self.current_candidate)

    def _show_full_file_for_candidate(self, candidate: QuestionCandidate) -> None:
        path = Path(candidate.file_path)
        if not path.exists():
            self._show_warning("File missing", f"The source file no longer exists:\n{path}")
            return
        try:
            lines = read_text_lines(path)
        except OSError as exc:
            self._show_warning("Could not read file", str(exc))
            return
        self.showing_full_file = True
        self.full_file_button.setText("Show snippet")
        self.code_view.show_file_lines(lines, candidate.line_number)
        self.statusBar().showMessage("Showing the full file. The selected line is highlighted.")

    def open_current_file_in_ide(self) -> None:
        if not self.current_candidate:
            self._show_warning("No question", "Load a question before opening a file.")
            return
        path = Path(self.current_candidate.file_path)
        if not path.exists():
            self._show_warning("File missing", f"The source file no longer exists:\n{path}")
            return
        code_command = shutil.which("code") or shutil.which("code.cmd")
        try:
            if code_command:
                subprocess.Popen(
                    [code_command, "-g", f"{path}:{self.current_candidate.line_number}"],
                    cwd=str(self.project_root or path.parent),
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                self.statusBar().showMessage("Opened the file in VS Code at the selected line.")
                return
            if os.name == "nt":
                os.startfile(path)  # type: ignore[attr-defined]
            else:
                opener = shutil.which("open") or shutil.which("xdg-open")
                if not opener:
                    self._show_warning("Could not open file", "No system file opener was found.")
                    return
                subprocess.Popen([opener, str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self.statusBar().showMessage("Opened the file. Add VS Code's code command to PATH for line jumping.")
        except OSError as exc:
            self._show_warning("Could not open file", str(exc))

    def submit_answer(self) -> None:
        if not self.current_candidate or not self.progress:
            self._show_warning("No question", "Load a question before submitting an answer.")
            return
        answer = self.answer_edit.toPlainText().strip()
        if not answer:
            self._show_warning("Empty answer", "Type your oral-exam explanation before submitting.")
            return

        self.submit_button.setEnabled(False)
        if not self.ai_enabled_checkbox.isChecked():
            self._record_answer_and_save(None, answer)
            self.last_feedback = OFFLINE_CHECKLIST
            self.feedback_edit.setPlainText(self.last_feedback)
            return

        provider = self._current_provider()
        api_key = self._current_api_key()
        if not api_key:
            self._show_warning(
                f"Missing {provider} API key",
                f"AI evaluation is enabled, but no {self._api_key_env_name(provider)} value was found. The answer was saved in offline mode.",
            )
            self._record_answer_and_save(None, answer)
            self.last_feedback = OFFLINE_CHECKLIST
            self.feedback_edit.setPlainText(self.last_feedback)
            return

        model = self._current_model()
        deepseek_base_url = self.deepseek_base_url_input.text().strip() or DEFAULT_DEEPSEEK_BASE_URL
        self.feedback_edit.setPlainText(f"Evaluating with {provider}...")
        self._set_question_buttons_enabled(False)
        worker = EvaluationWorker(self.current_candidate, answer, provider, api_key, model, deepseek_base_url)
        thread = self._prepare_worker_thread(worker)
        worker.finished.connect(lambda result: self._ai_finished(result, answer))
        worker.error.connect(lambda friendly, raw: self._ai_failed(friendly, raw, answer))
        worker.finished.connect(thread.quit)
        worker.error.connect(thread.quit)
        thread.start()

    def _ai_finished(self, result: AnswerResult, answer: str) -> None:
        self._set_question_buttons_enabled(True)
        self._record_answer_and_save(result, answer)
        self.last_feedback = format_feedback(result)
        self.feedback_edit.setPlainText(self.last_feedback)

    def _ai_failed(self, friendly_message: str, raw_message: str, answer: str) -> None:
        self._set_question_buttons_enabled(True)
        self._record_answer_and_save(None, answer)
        debug = f"{friendly_message}\n\nRaw response or error:\n{raw_message}\n\n{OFFLINE_CHECKLIST}"
        self.last_feedback = debug
        self.feedback_edit.setPlainText(debug)

    def _record_answer_and_save(self, result: AnswerResult | None, answer: str) -> None:
        if not self.current_candidate or not self.progress:
            return
        self._store_current_provider_inputs()
        provider = self._current_provider()
        model = self._current_model()
        self.progress.selected_mode = self.mode_combo.currentText()
        self.progress.last_selected_model = model
        self.progress.settings = {
            "ai_enabled": self.ai_enabled_checkbox.isChecked(),
            "ai_provider": provider,
            "ai_model": model,
            "gemini_model": self.provider_models.get(AI_PROVIDER_GEMINI, DEFAULT_GEMINI_MODEL),
            "deepseek_model": self.provider_models.get(AI_PROVIDER_DEEPSEEK, DEFAULT_DEEPSEEK_MODEL),
            "deepseek_base_url": self.deepseek_base_url_input.text().strip() or DEFAULT_DEEPSEEK_BASE_URL,
            "low_score_threshold": self.low_score_spin.value(),
            "dark_mode": self.dark_mode,
        }
        record_answer(
            self.progress,
            self.current_candidate,
            answer,
            result,
            self.low_score_spin.value(),
        )
        self._save_progress_async()
        self.update_stats()

    def mark_current_known(self) -> None:
        if not self.current_candidate or not self.progress:
            return
        mark_known(self.progress, self.current_candidate.id)
        self._save_progress_async()
        self.update_stats()
        self._refresh_mark_buttons()
        self.statusBar().showMessage("Marked current question as known.")

    def mark_current_for_review(self) -> None:
        if not self.current_candidate or not self.progress:
            return
        mark_for_review(self.progress, self.current_candidate.id)
        self._save_progress_async()
        self.update_stats()
        self._refresh_mark_buttons()
        self.statusBar().showMessage("Marked current question for review.")

    def show_suggested_context(self) -> None:
        if not self.current_candidate:
            self._show_warning("No question", "Load a question before showing context.")
            return
        candidate = self.current_candidate
        text = (
            f"Selected line:\n{candidate.selected_line}\n\n"
            f"Surrounding context:\n{candidate.surrounding_context}\n\n"
            f"Detected enclosing block:\n{candidate.detected_block or '(No block detected.)'}\n\n"
            f"{OFFLINE_CHECKLIST}"
        )
        self.last_feedback = text
        self.feedback_edit.setPlainText(text)

    def show_feedback(self) -> None:
        if self.last_feedback:
            self.feedback_edit.setPlainText(self.last_feedback)
        else:
            self.feedback_edit.setPlainText("No feedback yet. Submit an answer or show suggested context first.")

    def reset_session_display(self) -> None:
        self.answer_edit.clear()
        self.feedback_edit.clear()
        self.last_feedback = ""
        if self.current_candidate:
            self.showing_full_file = False
            self.full_file_button.setText("Show full file")
            self._display_candidate(self.current_candidate)
        self.statusBar().showMessage("Session display reset.")

    def reset_current_progress(self) -> None:
        if not self.progress or not self.project_root:
            self._show_warning("No session", "Start a session before resetting coverage progress.")
            return
        reply = QMessageBox.question(
            self,
            "Reset current progress",
            "Reset progress only for the current project and current target?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        target = self.target_combo.currentText()
        self.progress = ProgressState(
            project_fingerprint=self.project_fingerprint,
            project_root=str(self.project_root),
            target=target,
            selected_mode=self.mode_combo.currentText(),
            last_selected_model=self._current_model(),
        )
        self.progress_repo.save_state(self.progress)
        self.update_stats()
        self.next_question()
        self.statusBar().showMessage("Current project and target progress reset.")

    def reset_all_progress(self) -> None:
        reply = QMessageBox.question(
            self,
            "Reset all progress",
            "Reset progress for all projects and all targets?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        self.progress_repo.reset_all()
        if self.project_root and self.project_fingerprint:
            self.progress = ProgressState(
                project_fingerprint=self.project_fingerprint,
                project_root=str(self.project_root),
                target=self.target_combo.currentText(),
            )
        self.update_stats()
        self.statusBar().showMessage("All saved progress reset.")

    def update_stats(self) -> None:
        if not self.generator or not self.progress:
            for label in self.stats_labels.values():
                label.setText("-")
            self.coverage_table.setRowCount(0)
            return
        summary = self.generator.coverage_summary(self.progress)
        scores = list(self.progress.scores.values())
        average = f"{sum(scores) / len(scores):.1f}/10" if scores else "-"
        self.stats_labels["answered"].setText(str(summary["asked"]))
        self.stats_labels["average"].setText(average)
        self.stats_labels["known"].setText(str(summary["known"]))
        self.stats_labels["review"].setText(str(summary["review"]))
        self.stats_labels["files"].setText(f"{summary['files_covered']}/{summary['files_total']}")
        self.stats_labels["coverage"].setText(f"{summary['percent']:.1f}%")
        self.stats_labels["remaining"].setText(str(summary["remaining"]))
        self._update_coverage_table()

    def _update_coverage_table(self) -> None:
        if not self.generator or not self.progress:
            return
        rows = self.generator.coverage_by_file(self.progress)
        self.coverage_table.setRowCount(len(rows))
        for row_idx, row in enumerate(rows):
            values = [
                row.relative_path,
                str(row.total),
                str(row.asked),
                str(row.remaining),
                f"{row.percent:.1f}",
            ]
            for col_idx, value in enumerate(values):
                item = QTableWidgetItem(value)
                if col_idx > 0:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.coverage_table.setItem(row_idx, col_idx, item)

    def _handle_full_coverage_complete(self) -> None:
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Information)
        box.setWindowTitle("Full coverage complete")
        box.setText("All meaningful candidates have been asked for this project and target.")
        restart = box.addButton("Restart full coverage", QMessageBox.ButtonRole.AcceptRole)
        review = box.addButton("Switch to review mode", QMessageBox.ButtonRole.ActionRole)
        random_button = box.addButton("Continue random questions", QMessageBox.ButtonRole.ActionRole)
        box.exec()
        clicked = box.clickedButton()
        if clicked == restart:
            self.reset_current_progress()
        elif clicked == review:
            self.mode_combo.setCurrentText(REVIEW_MODE)
            self.next_question()
        elif clicked == random_button:
            self.mode_combo.setCurrentText(RANDOM_MODE)
            self.next_question()

    def _save_key_to_env(self) -> None:
        self._store_current_provider_inputs()
        provider = self._current_provider()
        api_key = self.api_keys.get(provider, "").strip()
        if not api_key:
            self._show_warning("No API key", f"Paste a {provider} API key before saving .env.")
            return
        reply = QMessageBox.warning(
            self,
            "Save API key in plain text?",
            "This writes API settings to code_exam_trainer/.env in plain text. Do not commit or share that file.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        try:
            save_env_file(
                env_file_path(),
                provider,
                self.api_keys.get(AI_PROVIDER_GEMINI, ""),
                self.provider_models.get(AI_PROVIDER_GEMINI, DEFAULT_GEMINI_MODEL),
                self.api_keys.get(AI_PROVIDER_DEEPSEEK, ""),
                self.provider_models.get(AI_PROVIDER_DEEPSEEK, DEFAULT_DEEPSEEK_MODEL),
                self.deepseek_base_url_input.text().strip() or DEFAULT_DEEPSEEK_BASE_URL,
            )
            self.statusBar().showMessage("Saved AI settings to .env.")
        except OSError as exc:
            self._show_warning("Could not save .env", str(exc))

    def _save_progress_async(self) -> None:
        if not self.progress:
            return
        worker = SaveProgressWorker(str(progress_file_path()), self.progress)
        thread = self._prepare_worker_thread(worker)
        worker.finished.connect(lambda: self.statusBar().showMessage("Progress saved."))
        worker.error.connect(lambda message: self.statusBar().showMessage(message))
        worker.finished.connect(thread.quit)
        worker.error.connect(thread.quit)
        thread.start()

    def _save_settings_only(self) -> None:
        if not self.progress:
            return
        self._store_current_provider_inputs()
        provider = self._current_provider()
        model = self._current_model()
        self.progress.last_selected_model = model
        self.progress.settings = {
            **self.progress.settings,
            "ai_enabled": self.ai_enabled_checkbox.isChecked(),
            "ai_provider": provider,
            "ai_model": model,
            "gemini_model": self.provider_models.get(AI_PROVIDER_GEMINI, DEFAULT_GEMINI_MODEL),
            "deepseek_model": self.provider_models.get(AI_PROVIDER_DEEPSEEK, DEFAULT_DEEPSEEK_MODEL),
            "deepseek_base_url": self.deepseek_base_url_input.text().strip() or DEFAULT_DEEPSEEK_BASE_URL,
            "low_score_threshold": self.low_score_spin.value(),
            "dark_mode": self.dark_mode,
        }
        self._save_progress_async()

    def _prepare_worker_thread(self, worker: object) -> QThread:
        thread = QThread(self)
        worker.moveToThread(thread)  # type: ignore[attr-defined]
        thread.started.connect(worker.run)  # type: ignore[attr-defined]
        self._threads.append(thread)
        self._workers.append(worker)

        def cleanup() -> None:
            if thread in self._threads:
                self._threads.remove(thread)
            if worker in self._workers:
                self._workers.remove(worker)
            worker.deleteLater()  # type: ignore[attr-defined]
            thread.deleteLater()

        thread.finished.connect(cleanup)
        return thread

    def _set_busy(self, busy: bool, message: str) -> None:
        self.start_button.setEnabled(not busy)
        self.statusBar().showMessage(message)

    def _set_session_controls_enabled(self, enabled: bool) -> None:
        for button in [
            self.next_button,
            self.submit_button,
            self.show_feedback_button,
            self.known_button,
            self.review_button,
            self.context_button,
            self.full_file_button,
            self.open_ide_button,
            self.reset_session_button,
            self.reset_coverage_button,
        ]:
            button.setEnabled(enabled)

    def _set_question_buttons_enabled(self, enabled: bool) -> None:
        for button in [
            self.next_button,
            self.show_feedback_button,
            self.known_button,
            self.review_button,
            self.context_button,
            self.full_file_button,
            self.open_ide_button,
            self.reset_session_button,
        ]:
            button.setEnabled(enabled)

    def _show_warning(self, title: str, message: str) -> None:
        QMessageBox.warning(self, title, message)
        self.statusBar().showMessage(message)

    def closeEvent(self, event: QCloseEvent) -> None:
        if self.progress:
            try:
                self.progress_repo.save_state(self.progress)
            except OSError:
                pass
        super().closeEvent(event)
