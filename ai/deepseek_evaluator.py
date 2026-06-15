from __future__ import annotations

from typing import Any

import httpx

from ai.gemini_evaluator import parse_json_response, result_from_json
from ai.prompts import build_evaluator_prompt
from core.candidate import AnswerResult, QuestionCandidate
from core.settings import DEFAULT_DEEPSEEK_BASE_URL, DEFAULT_DEEPSEEK_MODEL


class DeepSeekEvaluationError(RuntimeError):
    def __init__(self, friendly_message: str, raw_message: str = ""):
        super().__init__(friendly_message)
        self.friendly_message = friendly_message
        self.raw_message = raw_message or friendly_message


class DeepSeekEvaluator:
    def __init__(
        self,
        api_key: str,
        model: str = DEFAULT_DEEPSEEK_MODEL,
        base_url: str = DEFAULT_DEEPSEEK_BASE_URL,
    ):
        self.api_key = api_key.strip()
        self.model = (model or DEFAULT_DEEPSEEK_MODEL).strip()
        self.base_url = (base_url or DEFAULT_DEEPSEEK_BASE_URL).strip().rstrip("/")
        if not self.api_key:
            raise DeepSeekEvaluationError(
                "DeepSeek evaluation is enabled, but no API key was found. Add DEEPSEEK_API_KEY in settings, .env, or the environment."
            )

    def evaluate(self, candidate: QuestionCandidate, student_explanation: str) -> AnswerResult:
        prompt = build_evaluator_prompt(candidate, student_explanation)
        payload = self._build_payload(prompt, json_mode=True)
        try:
            raw_text = self._post_chat_completion(payload)
        except DeepSeekEvaluationError as exc:
            if "response_format" not in exc.raw_message.casefold():
                raise
            raw_text = self._post_chat_completion(self._build_payload(prompt, json_mode=False))
        parsed = parse_json_response(raw_text)
        return result_from_json(candidate.id, student_explanation, parsed, raw_text)

    def _build_payload(self, prompt: str, json_mode: bool) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [
                {
                    "role": "system",
                    "content": "You return only valid JSON for code-explanation evaluation.",
                },
                {"role": "user", "content": prompt},
            ],
            "temperature": 0.2,
            "max_tokens": 1200,
            "stream": False,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        return payload

    def _post_chat_completion(self, payload: dict[str, Any]) -> str:
        endpoint = f"{self.base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        try:
            with httpx.Client(timeout=60) as client:
                response = client.post(endpoint, headers=headers, json=payload)
            if response.status_code >= 400:
                raise map_deepseek_http_error(response)
            data = response.json()
        except DeepSeekEvaluationError:
            raise
        except httpx.RequestError as exc:
            raise DeepSeekEvaluationError(
                "DeepSeek could not be reached. Check your network connection or continue in offline mode.",
                str(exc),
            ) from exc
        except ValueError as exc:
            raise DeepSeekEvaluationError("DeepSeek returned a non-JSON API response.", str(exc)) from exc

        try:
            return str(data["choices"][0]["message"]["content"])
        except (KeyError, IndexError, TypeError) as exc:
            raise DeepSeekEvaluationError("DeepSeek returned an unexpected response shape.", str(data)) from exc


def map_deepseek_http_error(response: httpx.Response) -> DeepSeekEvaluationError:
    raw = response.text
    lower = raw.casefold()
    status = response.status_code
    if status in {401, 403} or "api key" in lower or "unauthorized" in lower:
        friendly = "DeepSeek rejected the API key or credentials. Check DEEPSEEK_API_KEY and try again."
    elif status == 429 or "quota" in lower or "rate" in lower or "balance" in lower:
        friendly = "DeepSeek reported a quota, balance, or rate-limit problem. You can keep studying in offline mode."
    elif status >= 500:
        friendly = "DeepSeek had a server problem. You can continue with offline practice."
    else:
        friendly = "DeepSeek evaluation failed. You can continue with offline practice."
    return DeepSeekEvaluationError(friendly, raw)
