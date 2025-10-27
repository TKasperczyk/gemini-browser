from __future__ import annotations

import logging
from typing import List, Optional, Sequence

from google.genai import types
from google.genai.types import Content, Part

LOGGER = logging.getLogger(__name__)

MAX_HISTORY_LOG_ENTRIES = 10


class ConversationHistory:
    """Maintain the sequence of turns so retries and logging share the same context."""

    def __init__(self, session_id: str):
        self._session_id = session_id
        self._contents: List[Content] = []

    @property
    def contents(self) -> List[Content]:
        return self._contents

    def add_user_turn(self, text: str, screenshot_bytes: bytes) -> None:
        parts = [Part(text=text)]
        if screenshot_bytes:
            parts.append(Part.from_bytes(data=screenshot_bytes, mime_type="image/png"))
        self._contents.append(Content(role="user", parts=parts))

    def add_candidate(self, candidate: types.Candidate) -> None:
        if candidate.content:
            self._contents.append(candidate.content)

    def append_function_responses(self, responses: Sequence[types.FunctionResponse]) -> None:
        if not responses:
            return
        parts = [Part(function_response=resp) for resp in responses]
        self._contents.append(Content(role="user", parts=parts))

    def log_request_summary(self) -> None:
        summary_parts: List[str] = []
        total_entries = len(self._contents)
        start_index = max(0, total_entries - MAX_HISTORY_LOG_ENTRIES)
        trimmed = self._contents[start_index:]

        if start_index > 0:
            summary_parts.append(f"... ({start_index} earlier turns omitted)")

        for idx, content in enumerate(trimmed, start=start_index):
            part_descriptions: List[str] = []
            for part in content.parts or []:
                if getattr(part, "text", None):
                    text = part.text or ""
                    snippet = text[:40].replace("\n", " ")
                    part_descriptions.append(f"text:{snippet!r}")
                elif part.inline_data:
                    length = len(part.inline_data.data or b"")
                    part_descriptions.append(
                        f"inline:{part.inline_data.mime_type} len={length}"
                    )
                elif part.function_call:
                    part_descriptions.append(f"call:{part.function_call.name}")
                elif part.function_response:
                    part_descriptions.append(
                        f"function_response:{part.function_response.name}"
                    )
                else:
                    part_descriptions.append("other")
            summary_parts.append(
                f"{content.role}[{idx}]: {' | '.join(part_descriptions)}"
            )
        LOGGER.info(
            "Preparing request for session %s with history: %s",
            self._session_id,
            " || ".join(summary_parts),
        )


def log_response_summary(
    session_id: str,
    turn_index: int,
    candidates: Sequence[types.Candidate],
    prompt_feedback: Optional[types.GenerateContentResponsePromptFeedback],
) -> None:
    summary_parts: List[str] = []
    for idx, candidate in enumerate(candidates):
        content = getattr(candidate, "content", None)
        if not content or not getattr(content, "parts", None):
            summary_parts.append(f"cand#{idx}: <no content>")
            continue
        part_descriptions: List[str] = []
        for part in content.parts or []:
            if getattr(part, "text", None):
                snippet = (part.text or "")[:80].replace("\n", " ")
                part_descriptions.append(f"text:{snippet!r}")
            elif part.function_call:
                part_descriptions.append(
                    f"call:{part.function_call.name}({list((part.function_call.args or {}).keys())})"
                )
            elif part.inline_data:
                part_descriptions.append("inline_data")
            elif part.file_data:
                part_descriptions.append("file_data")
            else:
                part_descriptions.append("other_part")
        summary_parts.append(f"cand#{idx}: {' | '.join(part_descriptions)}")
    if prompt_feedback:
        feedback = prompt_feedback
        fb_summary = []
        if feedback.block_reason:
            fb_summary.append(f"block={feedback.block_reason}")
        if feedback.block_reason_message:
            fb_summary.append(f"message={feedback.block_reason_message}")
        if feedback.safety_ratings:
            ratings = ", ".join(
                f"{rating.category}:{'blocked' if rating.blocked else 'allowed'}"
                for rating in feedback.safety_ratings
            )
            fb_summary.append(f"safety=[{ratings}]")
        if fb_summary:
            summary_parts.append("feedback: " + "; ".join(fb_summary))
    LOGGER.info(
        "Session %s turn %d: %s",
        session_id,
        turn_index,
        " || ".join(summary_parts) or "no candidates",
    )
