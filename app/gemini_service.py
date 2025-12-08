from __future__ import annotations

import asyncio
import logging
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, List, Optional, Sequence, cast

from google import genai
from google.genai import errors, types

from .config import (
    AgentSettings,
    GEMINI_CALL_TIMEOUT,
    VIDEO_UPLOAD_POLL_TIMEOUT,
    VIDEO_UPLOAD_POLL_INTERVAL,
)
from .history import ConversationHistory, log_response_summary

LOGGER = logging.getLogger(__name__)

DEFAULT_MAX_ATTEMPTS = 3
DEFAULT_BASE_DELAY = 0.5
DEFAULT_MAX_DELAY = 4.0
RETRYABLE_SERVER_STATUS = {408, 429, 502, 503, 504, None}
BLOCKING_FINISH_REASONS = {"PROHIBITED_CONTENT", "SAFETY"}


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
        self._log_system_prompt()

    @property
    def history(self) -> ConversationHistory:
        return self._history

    def _log_system_prompt(self) -> None:
        """Log the exact system prompt used for Gemini (no trimming)."""
        prompt = self._settings.system_prompt
        LOGGER.debug("Gemini system prompt (len=%d):\n%s", len(prompt), prompt)

    async def record_user_turn(
        self,
        text: str,
        screenshot_bytes: bytes,
        video_bytes: Optional[bytes] = None,
        video_mime_type: Optional[str] = None,
    ) -> None:
        # Upload video to Files API if provided (inline video causes timeouts)
        video_file: Optional[types.File] = None
        if video_bytes:
            video_file = await self._upload_video(video_bytes, mime_type=video_mime_type)

        # Add current turn (with annotated screenshot)
        self._history.add_user_turn(text, screenshot_bytes, video_file)

    async def upload_video(self, video_data: bytes, mime_type: Optional[str] = None) -> Optional[types.File]:
        """Public helper for uploading a recorded clip via the Files API."""
        return await self._upload_video(video_data, mime_type=mime_type)

    async def _upload_video(self, video_data: bytes, mime_type: Optional[str] = None) -> Optional[types.File]:
        """Upload video to Gemini Files API and return file reference without blocking the event loop."""
        try:
            # Write to temp file (Files API needs a file path)
            def _write_tempfile(data: bytes, suffix: str) -> str:
                with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as f:
                    f.write(data)
                    return f.name

            suffix = ".mp4" if mime_type == "video/mp4" else ".webm"
            temp_path = await asyncio.to_thread(_write_tempfile, video_data, suffix)

            # Upload to Files API in a worker thread to avoid blocking
            LOGGER.info("Uploading video (%d bytes) to Files API...", len(video_data))
            uploaded_file = await asyncio.to_thread(self._client.files.upload, file=temp_path)
            LOGGER.info(
                "Video uploaded: %s (uri=%s), waiting for ACTIVE state...",
                uploaded_file.name,
                uploaded_file.uri,
            )

            # Clean up temp file
            await asyncio.to_thread(Path(temp_path).unlink, missing_ok=True)

            # Poll for file to become ACTIVE using monotonic time for accuracy
            loop = asyncio.get_event_loop()
            start_time = loop.time()
            while (loop.time() - start_time) < VIDEO_UPLOAD_POLL_TIMEOUT:
                file_info = await asyncio.to_thread(self._client.files.get, name=uploaded_file.name)
                state = getattr(file_info, "state", None)
                if state == "ACTIVE":
                    LOGGER.info("Video file %s is now ACTIVE", uploaded_file.name)
                    return file_info
                if state == "FAILED":
                    LOGGER.warning("Video file %s processing FAILED", uploaded_file.name)
                    return None
                await asyncio.sleep(VIDEO_UPLOAD_POLL_INTERVAL)

            LOGGER.warning(
                "Video file %s did not become ACTIVE within %ds",
                uploaded_file.name,
                VIDEO_UPLOAD_POLL_TIMEOUT,
            )
            return None
        except Exception as exc:
            LOGGER.warning("Failed to upload video to Files API: %s", exc)
            return None

    def record_candidate(self, candidate: types.Candidate) -> None:
        self._history.add_candidate(candidate)

    def record_function_responses(
        self,
        responses: Sequence[types.FunctionResponse],
    ) -> None:
        """Record function responses."""
        self._history.append_function_responses(responses)

    async def generate_response(self, include_safety_override: bool) -> GeminiResponse:
        # Log full context before each API call
        self._history.log_request_summary()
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
        temperature_override: Optional[float] = None
        thinking_override: Optional[str] = None

        for attempt in range(self._max_attempts):
            config = self._build_config(
                safety_enabled,
                temperature=temperature_override,
                thinking_level_override=thinking_override,
            )
            try:
                response = await self._call_model(config)
                if self._is_blocked_response(response):
                    block_reason, block_message = self._get_block_reason(response)
                    reason = block_reason or "unknown"
                    if attempt < self._max_attempts - 1:
                        temperature_override = 1.5
                        thinking_override = "low"
                        if safety_enabled:
                            LOGGER.info("Disabling custom safety settings after block to retry with defaults.")
                            safety_enabled = False
                        LOGGER.warning(
                            "Gemini blocked the request (reason=%s%s). Retrying in %.2fs (attempt %d/%d).",
                            reason,
                            f", message={block_message}" if block_message else "",
                            delay,
                            attempt + 1,
                            self._max_attempts,
                        )
                        await asyncio.sleep(delay)
                        delay = min(delay * 2, self._max_delay)
                        continue

                    LOGGER.warning(
                        "Gemini blocked the request after %d attempts (reason=%s%s). Returning last response.",
                        self._max_attempts,
                        reason,
                        f", message={block_message}" if block_message else "",
                    )
                else:
                    if temperature_override is not None or thinking_override is not None:
                        LOGGER.info("Gemini request succeeded after block; restoring default generation settings.")
                        temperature_override = None
                        thinking_override = None
                return response, config, safety_enabled
            except errors.ClientError as exc:
                if safety_enabled and self._should_disable_safety(exc):
                    LOGGER.warning(
                        "Safety override rejected by API (%s). Retrying without custom thresholds.",
                        exc,
                    )
                    safety_enabled = False
                    continue

                # Handle 429 rate limit errors with auto-retry
                status_code = getattr(exc, "code", None)
                if status_code == 429 and attempt < self._max_attempts - 1:
                    retry_delay = self._parse_retry_delay(str(exc)) or delay
                    LOGGER.warning(
                        "Rate limited (429). Retrying in %.2fs (attempt %d/%d).",
                        retry_delay,
                        attempt + 1,
                        self._max_attempts,
                    )
                    await asyncio.sleep(retry_delay)
                    delay = min(delay * 2, self._max_delay)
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

                status_code = getattr(exc, "code", None)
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

    def _build_config(
        self,
        include_safety: bool,
        *,
        temperature: Optional[float] = None,
        thinking_level_override: Optional[str] = None,
    ) -> types.GenerateContentConfig:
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
        if temperature is not None:
            config_kwargs["temperature"] = temperature
        if include_safety and self._settings.safety_override:
            config_kwargs["safety_settings"] = list(self._settings.safety_override)
        return types.GenerateContentConfig(**config_kwargs)

    async def _call_model(
        self,
        config: types.GenerateContentConfig,
    ) -> types.GenerateContentResponse:
        LOGGER.info("Calling model %s...", self._settings.model_name)

        try:
            result = await asyncio.wait_for(
                asyncio.to_thread(
                    lambda: self._client.models.generate_content(
                        model=self._settings.model_name,
                        contents=cast(Any, self._history.contents),
                        config=config,
                    )
                ),
                timeout=GEMINI_CALL_TIMEOUT,
            )
            self._log_usage(result)
            return result
        except asyncio.TimeoutError:
            LOGGER.error("Gemini API call timed out after %d seconds", GEMINI_CALL_TIMEOUT)
            raise RuntimeError(f"Gemini API call timed out after {GEMINI_CALL_TIMEOUT} seconds")


    def _log_usage(self, response: types.GenerateContentResponse) -> None:
        """Log token usage from response."""
        usage = response.usage_metadata
        if not usage:
            LOGGER.info("Response received (no usage metadata)")
            return

        # Debug: log raw usage metadata
        try:
            LOGGER.debug("Raw usage_metadata: %s", usage.model_dump() if hasattr(usage, 'model_dump') else vars(usage))
        except Exception:
            pass

        prompt_tokens = usage.prompt_token_count or 0
        candidates_tokens = usage.candidates_token_count or 0
        thoughts_tokens = getattr(usage, "thoughts_token_count", None) or 0
        tool_use_tokens = getattr(usage, "tool_use_prompt_token_count", None) or 0
        total_tokens = usage.total_token_count or 0

        LOGGER.info(
            "Tokens: prompt=%d, output=%d, thoughts=%d, tool_use=%d, total=%d",
            prompt_tokens,
            candidates_tokens,
            thoughts_tokens,
            tool_use_tokens,
            total_tokens,
        )

    @staticmethod
    def _should_disable_safety(exc: Exception) -> bool:
        message = str(exc).lower()
        status_code = getattr(exc, "code", None)
        if status_code in (400, 500) and "safety" in message:
            return True
        if "safety_settings" in message or "harm block" in message:
            return True
        return False

    @staticmethod
    def _is_blocked_response(response: types.GenerateContentResponse) -> bool:
        reason, _ = GeminiService._get_block_reason(response)
        return bool(reason)

    @staticmethod
    def _get_block_reason(
        response: types.GenerateContentResponse,
    ) -> tuple[Optional[str], Optional[str]]:
        prompt_feedback = getattr(response, "prompt_feedback", None)
        if prompt_feedback and getattr(prompt_feedback, "block_reason", None):
            return prompt_feedback.block_reason, getattr(prompt_feedback, "block_reason_message", None)

        for idx, candidate in enumerate(getattr(response, "candidates", None) or []):
            finish_reason = getattr(candidate, "finish_reason", None)
            if not finish_reason:
                continue

            finish_str = str(finish_reason)
            normalized = getattr(finish_reason, "value", None) or getattr(finish_reason, "name", None) or finish_str
            normalized = str(normalized)
            if normalized.startswith("FinishReason."):
                normalized = normalized.split(".", 1)[1]

            if normalized in BLOCKING_FINISH_REASONS or finish_str in BLOCKING_FINISH_REASONS:
                return f"{finish_str} (candidate#{idx})", None

        return None, None

    @staticmethod
    def _parse_retry_delay(error_message: str) -> Optional[float]:
        """Parse retry delay from API error message.

        Looks for patterns like:
        - "Please retry in 13.713925142s."
        - "'retryDelay': '13s'"
        """
        # Try "Please retry in Xs" pattern
        match = re.search(r"retry in (\d+\.?\d*)s", error_message, re.IGNORECASE)
        if match:
            return float(match.group(1))

        # Try retryDelay JSON pattern
        match = re.search(r"retryDelay['\"]:\s*['\"](\d+)s['\"]", error_message)
        if match:
            return float(match.group(1))

        return None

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

        finish_reasons: List[str] = []
        for idx, cand in enumerate(getattr(response, "candidates", None) or []):
            finish_reason = getattr(cand, "finish_reason", None)
            if finish_reason:
                finish_reasons.append(f"cand#{idx}:{finish_reason}")
        if finish_reasons:
            diagnostics.append("finish_reasons=" + "; ".join(finish_reasons))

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
