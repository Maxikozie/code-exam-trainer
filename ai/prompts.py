from __future__ import annotations

from core.candidate import QuestionCandidate


EVALUATOR_PROMPT_TEMPLATE = """You are helping a student prepare for an oral programming exam. The student must explain code clearly and correctly.

Evaluate the student's explanation of the selected code.

Be fair:

* Do not require exact wording.
* Accept explanations that are conceptually correct.
* Penalize explanations that miss important side effects, data flow, control flow, async behavior, state changes, API calls, database effects, validation, error handling, or security implications.
* If the selected line is part of a larger function, class, component, route, loop, or conditional block, evaluate whether the student explained the relevant larger block too.
* Do not be overly strict about small terminology differences.
* Be strict about wrong explanations.
* Set "review_again" to true when the score is lower than 5 out of 10.
* Also set "review_again" to true when the answer misses a major control-flow, data-flow, side-effect, async, validation, error-handling, or security point that the student should practice again.
* Set "review_again" to false only when the answer is good enough to move on without targeted review.

Return only valid JSON in this exact format:

{{
  "score": 0,
  "correct_points": [],
  "missing_points": [],
  "model_answer": "",
  "review_again": true
}}

Input data:

File path:
{file_path}

Selected line number:
{line_number}

Selected line:
{selected_line}

Surrounding context:
{surrounding_context}

Detected enclosing block:
{detected_block}

Student explanation:
{student_explanation}
"""


def build_evaluator_prompt(candidate: QuestionCandidate, student_explanation: str) -> str:
    return EVALUATOR_PROMPT_TEMPLATE.format(
        file_path=candidate.relative_path,
        line_number=candidate.line_number,
        selected_line=candidate.selected_line,
        surrounding_context=candidate.surrounding_context,
        detected_block=candidate.detected_block or "(No enclosing block detected.)",
        student_explanation=student_explanation.strip(),
    )
