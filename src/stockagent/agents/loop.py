"""The tool loop: ask Claude, run the tools it requests, feed results back, repeat.

Written by hand (no framework) so every step is visible and testable. It stops when Claude
answers without asking for tools, or after ``max_turns`` so a confused model cannot loop forever.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any

from stockagent.config import Effort
from stockagent.llm import ClaudeClient, ClaudeError
from stockagent.mcp_client import Toolbox

MAX_TURNS = 8


@dataclass(frozen=True)
class ToolCallRecord:
    name: str
    arguments: dict[str, Any]
    result: str
    is_error: bool


@dataclass
class LoopResult:
    text: str
    model: str
    turns: int
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float | None = 0.0
    tool_calls: list[ToolCallRecord] = field(default_factory=list)


async def run_tool_loop(
    claude: ClaudeClient,
    toolbox: Toolbox,
    question: str,
    *,
    system: str,
    effort: Effort,
    max_turns: int = MAX_TURNS,
) -> LoopResult:
    messages: list[dict[str, Any]] = [{"role": "user", "content": question}]
    result = LoopResult(text="", model="", turns=0)

    for _ in range(max_turns):
        # The SDK call is blocking, so run it in a worker thread.
        turn = await asyncio.to_thread(
            claude.chat, messages, system=system, tools=toolbox.definitions, effort=effort
        )
        result.turns += 1
        result.model = turn.reply.model
        result.input_tokens += turn.reply.input_tokens
        result.output_tokens += turn.reply.output_tokens
        if turn.reply.cost_usd is None or result.cost_usd is None:
            result.cost_usd = None
        else:
            result.cost_usd += turn.reply.cost_usd

        if not turn.tool_calls:
            result.text = turn.reply.text
            return result

        # Replay Claude's turn unchanged, then answer every tool call in one user message.
        messages.append({"role": "assistant", "content": turn.content})
        outputs = await asyncio.gather(
            *(toolbox.call(c.name, c.arguments) for c in turn.tool_calls)
        )
        blocks: list[dict[str, Any]] = []
        for call, output in zip(turn.tool_calls, outputs, strict=True):
            result.tool_calls.append(
                ToolCallRecord(call.name, call.arguments, output.text, output.is_error)
            )
            blocks.append(
                {
                    "type": "tool_result",
                    "tool_use_id": call.id,
                    "content": output.text,
                    "is_error": output.is_error,
                }
            )
        messages.append({"role": "user", "content": blocks})

    raise ClaudeError(f"Stopped after {max_turns} tool turns without a final answer.")
