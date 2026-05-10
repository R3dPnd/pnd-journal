from dataclasses import dataclass
from typing import Any, Callable


@dataclass(frozen=True)
class ModelTurn:
    text: str | None
    tool_calls: list[dict[str, Any]]  # name, arguments, stable id — shape depends on SDK


MAX_STEPS = 12  # tune per latency/cost SLA; Learning objective: never unbounded iteration


def run_bounded_react(
    *,
    invoke_model: Callable[[list[dict[str, Any]]], ModelTurn],
    run_tool: Callable[[dict[str, Any]], Any],
    messages: list[dict[str, Any]],
    append_assistant_turn: Callable[[list[dict[str, Any]], ModelTurn], None],
    append_tool_results: Callable[[list[dict[str, Any]], list[dict[str, Any]], list[Any]], None],
    max_steps: int = MAX_STEPS,
) -> tuple[str | None, int]:
    """Returns (final_text_or_none_if_aborted, steps_used)."""

    for step_idx in range(max_steps):
        turn = invoke_model(messages)
        append_assistant_turn(messages, turn)

        # Terminal: model produced user-facing completion without invoking tools.
        if not turn.tool_calls and turn.text is not None and turn.text.strip():
            return turn.text, step_idx + 1

        if not turn.tool_calls:
            # Non-terminal empty turn — avoid spinning; treat as model error / bad stop.
            break

        tool_inputs = []
        observations: list[Any] = []
        for call in turn.tool_calls:
            tool_inputs.append(call)
            observations.append(run_tool(call))
        append_tool_results(messages, tool_inputs, observations)
        # Optional: duplicate (name, canonical_args) detector here — see §1.5.

    raise RuntimeError(
        f"Max steps exceeded (limit={max_steps}) — escalate to human review "
        "or return last partial state safely."
    )