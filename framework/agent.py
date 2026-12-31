"""Run an OpenRouter agent and report its model turns and tool calls as events."""

import json
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Any

from openrouter.components import (
    ChatAssistantMessage,
    ChatChoice,
    ChatContentText,
    ChatFunctionToolTypedDict,
    ChatMessages,
    ChatSystemMessage,
    ChatToolCall,
    ChatToolMessage,
    ChatUserMessage,
    ReasoningDetailText,
)

from framework.llm import OpenRouterClient, OpenRouterConfig, TokenUsage
from framework.prompt import build_system_prompt, starting_points

# Prefix that indicates the agent should stop (answer was submitted)
# This avoids global state - the tool result signals completion
ANSWER_SUBMITTED_PREFIX = "ANSWER_SUBMITTED:"

SUBMIT_TOOL_NAME = "submit_answer"
REVIEW_TOOL_NAME = "xray_sql"
XRAY_FAILED = "could not be X-rayed"
MAX_NUDGES = 2
TURN_WARNING = 3  # Start warning the model when this many turns remain.
_NUDGE_TEXT = (
    "Nothing has been submitted yet. Call the submit_answer tool with your final SQL query. "
    "Do not write the query or the tool call as plain text."
)

type ToolFunction = Callable[..., str]


class EventType(Enum):
    """Types of events emitted during agent execution."""

    # Generation events
    GENERATION_START = auto()
    THINKING_START = auto()
    THINKING_CHUNK = auto()
    THINKING_END = auto()
    RESPONSE_CHUNK = auto()
    GENERATION_END = auto()

    # Tool events
    TOOL_CALL_START = auto()
    TOOL_CALL_PARSED = auto()
    TOOL_EXECUTION_START = auto()
    TOOL_EXECUTION_END = auto()

    # Agent loop events
    ITERATION_START = auto()
    ITERATION_END = auto()
    NUDGE = auto()
    AGENT_COMPLETE = auto()
    AGENT_ERROR = auto()


@dataclass
class AgentEvent:
    """An event emitted during agent execution."""

    type: EventType
    data: dict[str, Any] = field(default_factory=dict)

    def __str__(self) -> str:
        """Format event for display."""
        return f"[{self.type.name}] {self.data}"


@dataclass
class Tool:
    """Represents a tool that can be called by the agent.

    Tool functions must return a string that will be shown to the LLM.
    """

    name: str
    description: str
    parameters: dict[str, Any]
    function: ToolFunction


@dataclass
class ToolCall:
    """Represents a (parsed) tool call request from the agent."""

    id: str  # Required for OpenAI-compatible API
    name: str
    arguments: dict[str, Any]
    error: str | None = None


@dataclass
class ContextCompressionSettings:
    """Settings for context compression to reduce token usage."""

    enabled: bool = False
    keep_recent: int = 3  # Number of recent tool results to keep in full
    max_chars: int = 150  # Max chars for truncated older results


@dataclass
class Conversation:
    """Represents a conversation between the agent and the user."""

    messages: list[ChatMessages] = field(default_factory=list)

    def to_api_format(
        self, compression: ContextCompressionSettings | None = None
    ) -> list[ChatMessages]:
        """Return the conversation with optional compression of earlier tool results."""
        if not compression or not compression.enabled:
            return self.messages.copy()
        return _compress_messages(self.messages, compression.keep_recent, compression.max_chars)


def _truncate_tool_result(content: str, max_chars: int) -> str:
    """Truncate a tool result to max_chars with a summary prefix."""
    if len(content) <= max_chars:
        return content

    # Extract first line as summary (often contains row/column counts)
    first_line = content.split("\n")[0]
    if len(first_line) <= max_chars - 20:
        return f"[Truncated] {first_line}"

    return f"[Truncated] {content[:max_chars - 15]}..."


def _compress_messages(
    messages: list[ChatMessages],
    keep_recent: int,
    max_chars: int,
) -> list[ChatMessages]:
    """Truncate older text results and replace duplicate results from identical tool calls."""
    tool_indices = [i for i, msg in enumerate(messages) if isinstance(msg, ChatToolMessage)]
    recent = set(tool_indices[-keep_recent:])
    result: list[ChatMessages] = []
    calls: dict[str, tuple[str, str]] = {}
    seen_results: dict[tuple[str, str], str] = {}

    for i, msg in enumerate(messages):
        if isinstance(msg, ChatAssistantMessage):
            # Match each tool result to the function and arguments that produced it.
            for call in msg.tool_calls or []:
                calls[call.id] = (call.function.name, call.function.arguments)

        if isinstance(msg, ChatToolMessage) and isinstance(msg.content, str) and msg.content:
            key = calls.get(msg.tool_call_id)
            content = msg.content
            if key is not None and seen_results.get(key) == content:
                content = "[Duplicate call - see earlier result]"
            elif i not in recent:
                content = _truncate_tool_result(content, max_chars)
            if key is not None:
                seen_results[key] = msg.content
            # Keep the full result in the original conversation.
            msg = msg.model_copy(update={"content": content})
        result.append(msg)

    return result


class Agent:
    """Run a single model with an extensible set of tools through OpenRouter."""

    def __init__(self, config: OpenRouterConfig, tools: dict[str, Tool]) -> None:
        """Start a conversation with the configured model and tools."""
        self.config = config
        self.tools: dict[str, Tool] = tools  # mapping from tool name to tool object
        self.client: OpenRouterClient = OpenRouterClient(config)
        self.conversation: Conversation = Conversation()
        self._compression = ContextCompressionSettings(
            enabled=config.compress_context,
            keep_recent=config.compress_keep_recent,
            max_chars=config.compress_max_chars,
        )
        self.reset_conversation()

    def _get_tool_definitions(self) -> list[ChatFunctionToolTypedDict]:
        """Get tool definitions in OpenAI-compatible format."""
        return [
            {
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": tool.description,
                    "parameters": tool.parameters,
                },
            }
            for tool in self.tools.values()
        ]

    def _execute_tool(self, tool_call: ToolCall) -> str:
        """Execute a tool call and return the result as a string.

        Guaranteed to return a string, swallowing exceptions.
        """
        if tool_call.error:
            return f"Error parsing arguments for tool '{tool_call.name}': {tool_call.error}"

        if tool_call.name not in self.tools:
            return f"Error: Unknown tool '{tool_call.name}'"
        tool = self.tools[tool_call.name]
        try:
            return str(tool.function(**tool_call.arguments))
        except Exception as e:
            return f"Error executing {tool_call.name}: {e}"

    def _review(self, submission: ToolCall, question: str) -> str:
        """Hold back the first unchecked answer and show the agent its X-ray instead."""
        query = submission.arguments.get("query", "")
        arguments = {"query": query, "question": question}
        report = self._execute_tool(ToolCall(submission.id, REVIEW_TOOL_NAME, arguments))
        return (
            "Not submitted yet. Review this X-ray of your query first, then call submit_answer "
            f"again with the same or a corrected query.\n\n{report}"
        )

    def _response_events(
        self, choice: ChatChoice, content: str, usage: TokenUsage
    ) -> Iterator[AgentEvent]:
        """Emit a completed turn using the event format shared by the REPL and saved traces."""
        message = choice.message
        thinking = "".join(
            part.text
            for part in message.reasoning_details or []
            if isinstance(part, ReasoningDetailText) and isinstance(part.text, str)
        )
        if not thinking and isinstance(message.reasoning, str):
            thinking = message.reasoning
        if thinking:
            yield AgentEvent(type=EventType.THINKING_START)
            yield AgentEvent(type=EventType.THINKING_CHUNK, data={"chunk": thinking})
            yield AgentEvent(type=EventType.THINKING_END)
        if content:
            yield AgentEvent(type=EventType.RESPONSE_CHUNK, data={"chunk": content})

        yield AgentEvent(
            type=EventType.GENERATION_END,
            data={
                "full_response": content,
                "tool_calls": [call.model_dump() for call in message.tool_calls or []],
                "finish_reason": choice.finish_reason,
                "usage": usage,
            },
        )

    def run(self, prompt: str) -> Iterator[AgentEvent]:
        """Run model turns and tools for the prompt, yielding events as each step completes."""
        # Add the new user message to the ongoing conversation
        hints = starting_points(prompt) if "find_tables" in self.tools else ""
        self.conversation.messages.append(ChatUserMessage(role="user", content=prompt + hints))

        # Track cumulative token usage across all iterations
        total_usage = TokenUsage()
        nudges = 0
        reviewed = False

        for iteration in range(self.config.max_iterations):
            yield AgentEvent(type=EventType.ITERATION_START, data={"iteration": iteration + 1})

            yield AgentEvent(type=EventType.GENERATION_START)
            choice, usage = self.client.chat_completion(
                self.conversation.to_api_format(self._compression),
                self._get_tool_definitions() or None,
            )
            total_usage += usage
            message = choice.message
            full_response = _response_text(message)
            yield from self._response_events(choice, full_response, usage)

            # Preserve provider-specific reasoning and tool call IDs across turns.
            self.conversation.messages.append(message)
            tool_calls = _parse_tool_calls_from_api(message.tool_calls or [])
            if not tool_calls:
                # Only submit_answer counts, so remind a model that replied with nothing, with
                # prose, or with a tool call written out as text.
                must_submit = SUBMIT_TOOL_NAME in self.tools
                if nudges < MAX_NUDGES and (must_submit or not full_response.strip()):
                    nudges += 1
                    yield AgentEvent(type=EventType.NUDGE, data={"response": full_response})
                    self.conversation.messages.append(
                        ChatUserMessage(role="user", content=_NUDGE_TEXT)
                    )
                    continue

                yield AgentEvent(
                    type=EventType.AGENT_COMPLETE,
                    data={"response": full_response, "usage": total_usage},
                )
                return

            yield AgentEvent(type=EventType.TOOL_CALL_START, data={"count": len(tool_calls)})

            for position, tool_call in enumerate(tool_calls):
                yield AgentEvent(
                    type=EventType.TOOL_CALL_PARSED,
                    data={"name": tool_call.name, "arguments": tool_call.arguments},
                )
                yield AgentEvent(
                    type=EventType.TOOL_EXECUTION_START,
                    data={"name": tool_call.name},
                )
                if tool_call.name == REVIEW_TOOL_NAME:
                    reviewed = True
                must_review = tool_call.name == SUBMIT_TOOL_NAME and not reviewed
                if must_review and REVIEW_TOOL_NAME in self.tools:
                    reviewed = True  # Only once, so a review can never block an answer.
                    tool_result = self._review(tool_call, prompt)
                else:
                    tool_result = self._execute_tool(tool_call)
                    if tool_call.name == REVIEW_TOOL_NAME and XRAY_FAILED in tool_result:
                        reviewed = False  # A query that does not run has not been checked.
                yield AgentEvent(
                    type=EventType.TOOL_EXECUTION_END,
                    data={"name": tool_call.name, "result": tool_result},
                )

                # Tell the model when time is short, on the last result of the turn.
                turns_left = self.config.max_iterations - iteration - 1
                is_last_call = position == len(tool_calls) - 1
                submitted = tool_result.startswith(ANSWER_SUBMITTED_PREFIX)
                can_submit = SUBMIT_TOOL_NAME in self.tools and not submitted
                if is_last_call and can_submit and 0 < turns_left <= TURN_WARNING:
                    tool_result += f"\n\n[{turns_left} turns left. Submit your best query now.]"

                # Add tool result message with tool_call_id
                self.conversation.messages.append(
                    ChatToolMessage(
                        role="tool",
                        content=tool_result,
                        tool_call_id=tool_call.id,
                    )
                )

                # Check if this tool signals agent completion (e.g., answer submitted)
                if submitted:
                    # The API rejects a conversation with unanswered tool calls, which would
                    # break the user's next question in the REPL.
                    for skipped in tool_calls[position + 1 :]:
                        self.conversation.messages.append(
                            ChatToolMessage(
                                role="tool",
                                content="Skipped: the answer was already submitted.",
                                tool_call_id=skipped.id,
                            )
                        )
                    yield AgentEvent(
                        type=EventType.AGENT_COMPLETE,
                        data={
                            "reason": "answer_submitted",
                            "tool": tool_call.name,
                            "usage": total_usage,
                        },
                    )
                    return

            yield AgentEvent(type=EventType.ITERATION_END, data={"iteration": iteration + 1})

        yield AgentEvent(
            type=EventType.AGENT_ERROR,
            data={"error": "Max iterations reached", "usage": total_usage},
        )

    def reset_conversation(self) -> None:
        """Reset the conversation to the initial state (with system message)."""
        self.conversation = Conversation()
        self.conversation.messages.append(
            ChatSystemMessage(role="system", content=build_system_prompt(set(self.tools)))
        )


def _response_text(message: ChatAssistantMessage) -> str:
    """Extract text from a plain or multipart assistant response."""
    if isinstance(message.content, str):
        return message.content
    if isinstance(message.content, list):
        return "".join(part.text for part in message.content if isinstance(part, ChatContentText))
    return ""


def _parse_tool_calls_from_api(tool_calls_data: list[ChatToolCall]) -> list[ToolCall]:
    """Decode function arguments and report invalid JSON to the model as a tool error."""
    tool_calls: list[ToolCall] = []

    for tc in tool_calls_data:
        try:
            # Some models send an empty string or null for a tool that needs no arguments.
            arguments = json.loads(tc.function.arguments or "{}") or {}
            error = None
            if not isinstance(arguments, dict):
                arguments = {}
                error = "Tool arguments must be a JSON object."
        except json.JSONDecodeError as e:
            # Don't print to stdout, return error in ToolCall
            arguments = {}
            error = f"Invalid JSON arguments: {e}"

        tool_calls.append(
            ToolCall(
                id=tc.id,
                name=tc.function.name,
                arguments=arguments,
                error=error,
            )
        )

    return tool_calls
