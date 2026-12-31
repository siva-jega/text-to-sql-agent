"""Build fake model replies, so agent tests never call a real model."""

import json

from openrouter.components import ChatResult


def reply(reason: str = "stop", **message: object) -> ChatResult:
    """Build a complete SDK response with token counts."""
    return ChatResult.model_validate(
        {
            "id": "test",
            "created": 0,
            "model": "test",
            "object": "chat.completion",
            "system_fingerprint": None,
            "choices": [
                {"index": 0, "finish_reason": reason, "message": {"role": "assistant", **message}}
            ],
            "usage": {"prompt_tokens": 3, "completion_tokens": 2, "total_tokens": 5},
        }
    )


def tool_reply(*calls: tuple[str, object]) -> ChatResult:
    """Build a reply that calls tools. Each call is (tool name, arguments)."""
    return reply(
        "tool_calls",
        tool_calls=[
            {
                "id": f"call-{i}",
                "type": "function",
                "function": {"name": name, "arguments": json.dumps(arguments)},
            }
            for i, (name, arguments) in enumerate(calls)
        ],
    )
