from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Any, List, Optional, Sequence, cast

from google import genai
from google.genai import errors, types

from .config import AgentSettings
from .history import ConversationHistory, log_response_summary

LOGGER = logging.getLogger(__name__)

DEFAULT_MAX_ATTEMPTS = 3
DEFAULT_BASE_DELAY = 0.5
DEFAULT_MAX_DELAY = 4.0
RETRYABLE_SERVER_STATUS = {408, 429, 502, 503, 504, None}


@dataclass
class GeminiResponse:
    """Container describing the result of a response generation call."""

    response: types.GenerateContentResponse
    config: types.GenerateContentConfig
    include_safety_override: bool


class GeminiService:
    """Manage Gemini requests, centralizing retries and the transcript stitched from screenshots."""

    def __init__(
        self,
        settings: AgentSettings,
        history: ConversationHistory,
        client: Optional[genai.Client] = None,
    ) -> None:
        self._settings = settings
        self._history = history
        self._client = client or genai.Client()
        self._max_attempts = DEFAULT_MAX_ATTEMPTS
        self._base_delay = DEFAULT_BASE_DELAY
        self._max_delay = DEFAULT_MAX_DELAY

    @property
    def history(self) -> ConversationHistory:
        return self._history

    def record_user_turn(self, text: str, screenshot_bytes: bytes) -> None:
        self._history.add_user_turn(text, screenshot_bytes)
        self._history.log_request_summary()

    def record_candidate(self, candidate: types.Candidate) -> None:
        self._history.add_candidate(candidate)

    def record_function_responses(self, responses: Sequence[types.FunctionResponse]) -> None:
        self._history.append_function_responses(responses)

    async def generate_response(self, include_safety_override: bool) -> GeminiResponse:
        response, config, used_override = await self._generate_with_retries(include_safety_override)
        return GeminiResponse(
            response=response,
            config=config,
            include_safety_override=used_override,
        )

    def summarize_candidates(
        self,
        session_id: str,
        turn_index: int,
        candidates: Sequence[types.Candidate],
        prompt_feedback: Optional[types.GenerateContentResponsePromptFeedback],
    ) -> None:
        log_response_summary(session_id, turn_index, candidates, prompt_feedback)

    def build_no_candidate_message(self, response: types.GenerateContentResponse) -> str:
        diagnostics = self._collect_diagnostics(response)
        message = "Gemini did not return any actions. Diagnostics: " + "; ".join(diagnostics)
        LOGGER.warning(message)
        try:
            full_json = response.to_json_dict()
        except Exception as exc:
            LOGGER.warning("Failed to serialize response: %s", exc)
        else:
            LOGGER.info("Full Gemini response with no candidates: %s", full_json)
        return message

    async def _generate_with_retries(
        self,
        include_safety_override: bool,
    ) -> tuple[types.GenerateContentResponse, types.GenerateContentConfig, bool]:
        safety_enabled = include_safety_override
        delay = self._base_delay

        for attempt in range(self._max_attempts):
            config = self._build_config(safety_enabled)
            try:
                response = await self._call_model(config)
                return response, config, safety_enabled
            except errors.ClientError as exc:
                if safety_enabled and self._should_disable_safety(exc):
                    LOGGER.warning(
                        "Safety override rejected by API (%s). Retrying without custom thresholds.",
                        exc,
                    )
                    safety_enabled = False
                    continue
                raise
            except errors.ServerError as exc:
                if safety_enabled and self._should_disable_safety(exc):
                    LOGGER.warning(
                        "Safety override rejected by API (%s). Retrying without custom thresholds.",
                        exc,
                    )
                    safety_enabled = False
                    continue

                status_code = getattr(exc, "status_code", None)
                if (
                    status_code == 500
                    or status_code not in RETRYABLE_SERVER_STATUS
                    or attempt == self._max_attempts - 1
                ):
                    raise

                LOGGER.warning(
                    "Transient Gemini server error (status=%s). Retrying in %.2fs (attempt %d/%d).",
                    status_code,
                    delay,
                    attempt + 1,
                    self._max_attempts,
                )
                await asyncio.sleep(delay)
                delay = min(delay * 2, self._max_delay)
                continue
            except Exception as exc:
                if attempt == self._max_attempts - 1:
                    raise
                LOGGER.warning(
                    "Unexpected error calling Gemini (%s). Retrying in %.2fs (attempt %d/%d).",
                    exc,
                    delay,
                    attempt + 1,
                    self._max_attempts,
                )
                await asyncio.sleep(delay)
                delay = min(delay * 2, self._max_delay)

        raise RuntimeError("Gemini request failed after retries.")

    def _build_config(self, include_safety: bool) -> types.GenerateContentConfig:
        config_kwargs: dict[str, Any] = {
            "system_instruction": self._settings.system_prompt,
            "tools": [
                types.Tool(
                    computer_use=types.ComputerUse(
                        environment=types.Environment.ENVIRONMENT_BROWSER,
                    )
                )
            ],
        }
        if include_safety and self._settings.safety_override:
            config_kwargs["safety_settings"] = list(self._settings.safety_override)
        return types.GenerateContentConfig(**config_kwargs)

    async def _call_model(
        self,
        config: types.GenerateContentConfig,
    ) -> types.GenerateContentResponse:
        return await asyncio.to_thread(
            lambda: self._client.models.generate_content(
                model=self._settings.model_name,
                contents=cast(Any, self._history.contents),
                config=config,
            )
        )

    @staticmethod
    def _should_disable_safety(exc: Exception) -> bool:
        message = str(exc).lower()
        status_code = getattr(exc, "status_code", None)
        if status_code in (400, 500) and "safety" in message:
            return True
        if "safety_settings" in message or "harm block" in message:
            return True
        return False

    def _collect_diagnostics(self, response: types.GenerateContentResponse) -> List[str]:
        diagnostics: List[str] = []

        if response.prompt_feedback:
            feedback = response.prompt_feedback
            if feedback.block_reason:
                diagnostics.append(f"block_reason={feedback.block_reason}")
            if feedback.block_reason_message:
                diagnostics.append(f"block_message={feedback.block_reason_message}")
            ratings = feedback.safety_ratings or []
            if ratings:
                rating_summaries = []
                for rating in ratings:
                    summary_bits: List[str] = [rating.category or "unknown"]
                    if rating.blocked:
                        summary_bits.append("blocked")
                    if rating.probability:
                        summary_bits.append(f"prob={rating.probability}")
                    if rating.severity:
                        summary_bits.append(f"severity={rating.severity}")
                    rating_summaries.append("/".join(summary_bits))
                diagnostics.append("safety=" + "; ".join(rating_summaries))

        if response.usage_metadata:
            usage = response.usage_metadata
            diagnostics.append(
                f"prompt_tokens={usage.prompt_token_count or 0}, total_tokens={usage.total_token_count or 0}"
            )

        if response.response_id:
            diagnostics.append(f"response_id={response.response_id}")

        if not diagnostics:
            diagnostics.append("no additional diagnostics provided")

        return diagnostics
