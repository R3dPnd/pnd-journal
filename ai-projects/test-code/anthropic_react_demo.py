"""
Minimal bounded ReAct loop against the Anthropic Messages API.

Setup (PowerShell):
  pip install -r requirements.txt
  $env:ANTHROPIC_API_KEY = "<your key>"   # from https://console.anthropic.com/
  python anthropic_react_demo.py

Optional:
  $env:ANTHROPIC_MODEL = "claude-sonnet-4-20250514"
"""

from __future__ import annotations

import json
import os
import sys
from typing import Any

from anthropic import Anthropic
from anthropic.types import Message, TextBlock, ToolUseBlock

from react import MAX_STEPS, ModelTurn, run_bounded_react

# Keep tool surface tiny so the transcript stays easy to read in interviews / notes.
TOOLS: list[dict[str, Any]] = [
    {
        "name": "multiply",
        "description": "Return the product of two numbers.",
        "input_schema": {
            "type": "object",
            "properties": {
                "a": {"type": "number"},
                "b": {"type": "number"},
            },
            "required": ["a", "b"],
        },
    },
]


def _response_to_turn(msg: Message) -> ModelTurn:
    text_chunks: list[str] = []
    tool_calls: list[dict[str, Any]] = []
    for block in msg.content:
        if isinstance(block, TextBlock):
            text_chunks.append(block.text)
        elif isinstance(block, ToolUseBlock):
            tool_calls.append(
                {
                    "id": block.id,
                    "name": block.name,
                    "input": block.input,
                }
            )
    text = "\n".join(text_chunks).strip() or None
    return ModelTurn(text=text, tool_calls=tool_calls)


def _assistant_content_from_turn(turn: ModelTurn) -> list[dict[str, Any]]:
    blocks: list[dict[str, Any]] = []
    if turn.text:
        blocks.append({"type": "text", "text": turn.text})
    for tc in turn.tool_calls:
        blocks.append(
            {
                "type": "tool_use",
                "id": tc["id"],
                "name": tc["name"],
                "input": tc["input"],
            }
        )
    return blocks


def run_demo(*, prompt: str, max_steps: int = MAX_STEPS) -> None:
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        print(
            "Missing ANTHROPIC_API_KEY. Create a key at https://console.anthropic.com/",
            file=sys.stderr,
        )
        sys.exit(1)

    model = os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-4-20250514")
    client = Anthropic(api_key=api_key)

    messages: list[dict[str, Any]] = [{"role": "user", "content": prompt}]

    def invoke_model(msgs: list[dict[str, Any]]) -> ModelTurn:
        msg = client.messages.create(
            model=model,
            max_tokens=1024,
            system=(
                "You are a concise assistant. When arithmetic is requested, "
                "call multiply once with the operands, then answer in plain language."
            ),
            messages=msgs,
            tools=TOOLS,
        )
        return _response_to_turn(msg)

    def run_tool(call: dict[str, Any]) -> Any:
        name = call["name"]
        args = call["input"]
        if name == "multiply":
            a = float(args["a"])
            b = float(args["b"])
            return {"product": a * b}
        raise ValueError(f"unknown tool {name}")

    def append_assistant_turn(msgs: list[dict[str, Any]], turn: ModelTurn) -> None:
        content = _assistant_content_from_turn(turn)
        if not content:
            content = [{"type": "text", "text": ""}]
        msgs.append({"role": "assistant", "content": content})

    def append_tool_results(
        msgs: list[dict[str, Any]],
        tool_inputs: list[dict[str, Any]],
        observations: list[Any],
    ) -> None:
        content_blocks: list[dict[str, Any]] = []
        for call, obs in zip(tool_inputs, observations):
            content_blocks.append(
                {
                    "type": "tool_result",
                    "tool_use_id": call["id"],
                    "content": json.dumps(obs),
                }
            )
        msgs.append({"role": "user", "content": content_blocks})

    answer, steps = run_bounded_react(
        invoke_model=invoke_model,
        run_tool=run_tool,
        messages=messages,
        append_assistant_turn=append_assistant_turn,
        append_tool_results=append_tool_results,
        max_steps=max_steps,
    )
    print(f"(bounded loop finished in {steps} model step(s))")
    print(answer)


if __name__ == "__main__":
    user_prompt = os.environ.get(
        "USER_PROMPT",
        "Compute 17 * 23 using the multiply tool once, then state the answer.",
    )
    run_demo(prompt=user_prompt)
