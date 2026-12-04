"""Foreground JSON-lines exchange with the host that owns the product and its tools."""
from __future__ import annotations

import json
from pathlib import Path
import sys

from .contracts import require_packet
from .engine import run
from .io import ContractError, digest, parse_json, within
from .iteration import next_action


def continue_with_host(state: dict, checkpoint: Path, reserved: set[Path], *,
                       pause_after: str | None, max_steps: int) -> dict:
    """Release all product locks while the host collects or authors fresh evidence."""
    while True:
        request = next_action(state)
        action, number = request["action"], request["round_number"]
        if action not in {"prepare_round", "collect_replay"}:
            return state
        if state["status"] == "failed" and not state.get("auto_iterate"):
            return state
        last_event = state["events"][-1]["hash"]
        request_id = digest([state["run_id"], last_event, action, number])
        print(json.dumps({"type": "request", "request_id": request_id, **request}, ensure_ascii=False), flush=True)
        raw = sys.stdin.buffer.readline(8 * 1024 * 1024 + 1)
        if not raw:
            return state
        if len(raw) > 8 * 1024 * 1024:
            raise ContractError("Host response exceeds 8 MiB")
        reply = parse_json(raw)
        if not isinstance(reply, dict) or set(reply) != {"request_id", "packet"} or reply["request_id"] != request_id:
            raise ContractError("Host response must bind the requested packet to the current request_id")
        packet = reply["packet"]
        require_packet(packet)
        root = Path(state["evidence_root"])
        if any(within(root, artifact["path"]) in reserved for artifact in packet["artifacts"]):
            raise ContractError("Host evidence collides with a protected input or output")
        if len(packet["rounds"]) < number:
            raise ContractError(f"Host response must supply round {number}")
        if action == "collect_replay":
            round_id = packet["rounds"][number - 1]["id"]
            if not any(row["round_id"] == round_id for row in packet["replays"]):
                raise ContractError(f"Host response must supply replay evidence for round {number}")
        state = run(packet, checkpoint, pause_after=pause_after, max_steps=max_steps, expected_event=last_event)
