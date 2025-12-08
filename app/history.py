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

    def add_user_turn(
        self,
        text: str,
        screenshot_bytes: bytes,
        video_file: Optional[types.File] = None,
    ) -> None:
        parts: List[Part] = [Part(text=text)]
        if screenshot_bytes:
            parts.append(Part.from_bytes(data=screenshot_bytes, mime_type="image/png"))
        # Attach video of agent's actions since last user message (via Files API)
        if video_file:
            parts.append(Part.from_uri(
                file_uri=video_file.uri,
                mime_type=video_file.mime_type or "video/webm",
            ))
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
        """Log full context window details for debugging."""
        lines = [
            "=" * 80,
            f"CONTEXT WINDOW for session {self._session_id} ({len(self._contents)} turns)",
            "=" * 80,
        ]

        for idx, content in enumerate(self._contents):
            lines.append("-" * 40)
            lines.append(f"Turn {idx} | role={content.role} | {len(content.parts or [])} parts")

            for part_idx, part in enumerate(content.parts or []):
                if getattr(part, "thought", False):
                    text = part.text or ""
                    lines.append(f"  Part {part_idx}: THOUGHT ({len(text)} chars): {text[:100].replace(chr(10), ' ')}...")
                elif getattr(part, "text", None):
                    text = part.text or ""
                    lines.append(f"  Part {part_idx}: TEXT ({len(text)} chars): {text[:200].replace(chr(10), ' ')}...")
                elif part.inline_data:
                    data_len = len(part.inline_data.data or b"")
                    lines.append(f"  Part {part_idx}: INLINE_DATA mime={part.inline_data.mime_type} size={data_len} bytes")
                elif part.function_call:
                    call = part.function_call
                    args_str = str(dict(call.args or {}))[:200]
                    lines.append(f"  Part {part_idx}: FUNCTION_CALL name={call.name} args={args_str}")
                elif part.function_response:
                    resp = part.function_response
                    # Log response dict (without binary data)
                    resp_dict = dict(resp.response or {})
                    resp_str = str(resp_dict)[:200]
                    # Count parts in function response
                    resp_parts = getattr(resp, "parts", None) or []
                    parts_info = []
                    for rp in resp_parts:
                        if hasattr(rp, "inline_data") and rp.inline_data:
                            parts_info.append(f"{rp.inline_data.mime_type}:{len(rp.inline_data.data or b'')}b")
                        elif hasattr(rp, "file_data") and rp.file_data:
                            parts_info.append(f"file:{rp.file_data.mime_type}")
                    lines.append(f"  Part {part_idx}: FUNCTION_RESPONSE name={resp.name} response={resp_str} parts=[{', '.join(parts_info)}]")
                elif part.file_data:
                    lines.append(f"  Part {part_idx}: FILE_DATA uri={part.file_data.file_uri} mime={part.file_data.mime_type}")
                else:
                    lines.append(f"  Part {part_idx}: OTHER type={type(part).__name__}")

        lines.append("=" * 80)
        LOGGER.debug("\n".join(lines))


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
