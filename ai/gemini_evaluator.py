from __future__ import annotations

import json
import re
from typing import Any

from ai.prompts import build_evaluator_prompt
from core.candidate import AnswerResult, QuestionCandidate
from core.settings import DEFAULT_GEMINI_MODEL


class GeminiEvaluationError(RuntimeError):
    def __init__(self, friendly_message: str, raw_message: str = ""):
        super().__init__(friendly_message)
        self.friendly_message = friendly_message
        self.raw_message = raw_message or friendly_message


EVALUATION_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "score": {"type": "integer", "minimum": 0, "maximum": 10},
        "correct_points": {"type": "array", "items": {"type": "string"}},
        "missing_points": {"type": "array", "items": {"type": "string"}},
        "model_answer": {"type": "string"},
        "review_again": {"type": "boolean"},
    },
    "required": ["score", "correct_points", "missing_points", "model_answer", "review_again"],
}


class GeminiEvaluator:
    def __init__(self, api_key: str, model: str = DEFAULT_GEMINI_MODEL):
        self.api_key = api_key.strip()
        self.model = (model or DEFAULT_GEMINI_MODEL).strip()
        if not self.api_key:
            raise GeminiEvaluationError(
                "Gemini evaluation is enabled, but no API key was found. Add GEMINI_API_KEY in settings, .env, or the environment."
            )

    def evaluate(self, candidate: QuestionCandidate, student_explanation: str) -> AnswerResult:
        prompt = build_evaluator_prompt(candidate, student_explanation)
        try:
            from google import genai
            from google.genai import types
        except ImportError as exc:
            raise GeminiEvaluationError(
                "The google-genai package is not installed. Run run.bat or pip install -r requirements.txt.",
                str(exc),
            ) from exc

        try:
            client = genai.Client(api_key=self.api_key)
            response = self._generate_with_best_available_config(client, types, prompt)
            raw_text = extract_response_text(response)
            parsed = parse_json_response(raw_text)
            return result_from_json(candidate.id, student_explanation, parsed, raw_text)
        except GeminiEvaluationError:
            raise
        except Exception as exc:
            raise map_gemini_error(exc) from exc

    def _generate_with_best_available_config(self, client: Any, types: Any, prompt: str) -> Any:
        try:
            config = types.GenerateContentConfig(
                temperature=0.2,
                response_mime_type="application/json",
                response_schema=EVALUATION_SCHEMA,
            )
            return client.models.generate_content(
                model=self.model,
                contents=prompt,
                config=config,
            )
        except TypeError:
            try:
                config = types.GenerateContentConfig(
                    temperature=0.2,
                    response_mime_type="application/json",
                )
                return client.models.generate_content(
                    model=self.model,
                    contents=prompt,
                    config=config,
                )
            except TypeError:
                return client.models.generate_content(model=self.model, contents=prompt)


def extract_response_text(response: Any) -> str:
    parsed = getattr(response, "parsed", None)
    if parsed:
        if isinstance(parsed, str):
            return parsed
        return json.dumps(parsed)
    text = getattr(response, "text", "")
    if text:
        return text
    try:
        return response.candidates[0].content.parts[0].text
    except (AttributeError, IndexError, TypeError):
        return str(response)


def parse_json_response(raw_text: str) -> dict[str, Any]:
    cleaned = strip_markdown_fences(raw_text)
    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", cleaned, re.DOTALL)
        if not match:
            raise GeminiEvaluationError(
                "Gemini returned feedback, but it was not valid JSON.",
                raw_text,
            )
        try:
            parsed = json.loads(match.group(0))
        except json.JSONDecodeError as exc:
            raise GeminiEvaluationError(
                "Gemini returned feedback, but the JSON could not be parsed.",
                raw_text,
            ) from exc
    if not isinstance(parsed, dict):
        raise GeminiEvaluationError("Gemini returned JSON, but it was not an object.", raw_text)
    return parsed


def strip_markdown_fences(text: str) -> str:
    cleaned = text.strip()
    if cleaned.startswith("```json"):
        cleaned = cleaned[len("```json") :].lstrip()
    elif cleaned.startswith("```"):
        cleaned = cleaned[len("```") :].lstrip()
    if cleaned.endswith("```"):
        cleaned = cleaned[:-3].rstrip()
    return cleaned


def result_from_json(
    question_id: str,
    student_explanation: str,
    data: dict[str, Any],
    raw_response: str,
) -> AnswerResult:
    score = data.get("score", 0)
    try:
        score = max(0, min(10, int(score)))
    except (TypeError, ValueError):
        score = 0
    return AnswerResult(
        question_id=question_id,
        user_answer=student_explanation,
        score=score,
        correct_points=string_list(data.get("correct_points", [])),
        missing_points=string_list(data.get("missing_points", [])),
        model_answer=str(data.get("model_answer", "")),
        review_again=bool(data.get("review_again", score < 7)),
        raw_response=raw_response,
    )


def string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item) for item in value]


def map_gemini_error(exc: Exception) -> GeminiEvaluationError:
    raw = str(exc)
    lower = raw.casefold()
    if "api key" in lower or "unauthenticated" in lower or "permission" in lower or "401" in lower:
        friendly = "Gemini rejected the API key or credentials. Check GEMINI_API_KEY and try again."
    elif "quota" in lower or "billing" in lower or "resource_exhausted" in lower or "429" in lower:
        friendly = "Gemini reported a quota, billing, or rate-limit problem. You can keep studying in offline mode."
    elif "network" in lower or "timeout" in lower or "connection" in lower or "dns" in lower:
        friendly = "Gemini could not be reached. Check your network connection or continue in offline mode."
    else:
        friendly = "Gemini evaluation failed. You can continue with offline practice."
    return GeminiEvaluationError(friendly, raw)
