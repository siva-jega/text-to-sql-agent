"""The agent loop must survive the awkward replies that real models send."""

from collections.abc import Sequence
from contextlib import closing
from unittest.mock import patch

from openrouter.chat import Chat
from openrouter.components import ChatResult, ChatToolMessage

from framework.agent import Agent, AgentEvent, EventType, Tool
from framework.llm import OpenRouterConfig
from framework.xray import XRay, summarize
from tests.helpers import reply, tool_reply

ECHO = Tool(name="echo", description="", parameters={}, function=lambda text="": text)
SUBMIT = Tool(
    name="submit_answer",
    description="",
    parameters={},
    function=lambda query: f"ANSWER_SUBMITTED:{query}",
)


def run(
    replies: list[ChatResult], max_iterations: int = 10, extra: Sequence[Tool] = ()
) -> tuple[Agent, list[AgentEvent]]:
    """Run the agent against scripted replies."""
    config = OpenRouterConfig(api_key="test", max_iterations=max_iterations)
    agent = Agent(config, {tool.name: tool for tool in (ECHO, SUBMIT, *extra)})
    with closing(agent.client), patch.object(Chat, "send", side_effect=replies):
        return agent, list(agent.run("question"))


def test_every_tool_call_gets_an_answer_even_after_submission() -> None:
    agent, events = run(
        [tool_reply(("submit_answer", {"query": "SELECT 1"}), ("echo", {"text": "late"}))]
    )
    answered = {
        m.tool_call_id for m in agent.conversation.messages if isinstance(m, ChatToolMessage)
    }
    assert answered == {"call-0", "call-1"}
    assert events[-1].type == EventType.AGENT_COMPLETE


def test_odd_tool_arguments_become_messages_not_crashes() -> None:
    _, events = run(
        [
            tool_reply(("echo", ["not", "an", "object"]), ("echo", {"text": 7}), ("echo", None)),
            tool_reply(("submit_answer", {"query": "SELECT 1"})),
        ]
    )
    results = [e.data["result"] for e in events if e.type == EventType.TOOL_EXECUTION_END]
    assert "must be a JSON object" in results[0]
    assert results[1:3] == ["7", ""]
    assert events[-1].type == EventType.AGENT_COMPLETE


def test_plain_text_answer_is_nudged_towards_submit() -> None:
    _, events = run(
        [
            reply(content="The answer is 42."),
            tool_reply(("submit_answer", {"query": "SELECT 42"})),
        ]
    )
    assert [e.type for e in events].count(EventType.NUDGE) == 1
    assert events[-1].data["reason"] == "answer_submitted"


def test_nudging_stops_so_a_stubborn_model_cannot_loop_forever() -> None:
    _, events = run([reply(content="No.")] * 10)
    assert [e.type for e in events].count(EventType.NUDGE) == 2
    assert events[-1].data["response"] == "No."


def test_model_is_warned_before_it_runs_out_of_turns() -> None:
    agent, events = run([tool_reply(("echo", {"text": "hi"}))] * 4, max_iterations=4)
    warnings = [
        str(m.content)
        for m in agent.conversation.messages
        if isinstance(m, ChatToolMessage) and "turns left" in str(m.content)
    ]
    assert len(warnings) == 3
    assert "3 turns left" in warnings[0]
    assert events[-1].type == EventType.AGENT_ERROR


def test_first_unchecked_answer_is_reviewed_once() -> None:
    seen: list[tuple[str, str]] = []

    def fake_xray(query: str, question: str) -> str:
        seen.append((query, question))
        return "CHECK: something"

    review = Tool(name="xray_sql", description="", parameters={}, function=fake_xray)
    submit = ("submit_answer", {"query": "SELECT 1"})
    _, events = run([tool_reply(submit), tool_reply(submit)], extra=[review])
    results = [e.data["result"] for e in events if e.type == EventType.TOOL_EXECUTION_END]
    assert results[0].startswith("Not submitted yet") and "CHECK: something" in results[0]
    assert results[1] == "ANSWER_SUBMITTED:SELECT 1"
    assert seen == [("SELECT 1", "question")]


def test_no_review_when_the_agent_already_ran_the_xray() -> None:
    review = Tool(name="xray_sql", description="", parameters={}, function=lambda **_: "ok")
    _, events = run(
        [
            tool_reply(("xray_sql", {"query": "SELECT 1", "question": "q"})),
            tool_reply(("submit_answer", {"query": "SELECT 1"})),
        ],
        extra=[review],
    )
    assert events[-1].data["reason"] == "answer_submitted"


def test_a_failed_xray_does_not_count_as_a_review() -> None:
    failed = summarize(XRay("SELECT nope", error="no such column"))
    review = Tool(name="xray_sql", description="", parameters={}, function=lambda **_: failed)
    submit = ("submit_answer", {"query": "SELECT 1"})
    _, events = run(
        [
            tool_reply(("xray_sql", {"query": "SELECT nope"})),
            tool_reply(submit),
            tool_reply(submit),
        ],
        extra=[review],
    )
    results = [e.data["result"] for e in events if e.type == EventType.TOOL_EXECUTION_END]
    assert results[1].startswith("Not submitted yet")
    assert results[2].startswith("ANSWER_SUBMITTED")
