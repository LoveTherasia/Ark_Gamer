#!/usr/bin/env python3
"""Play real sandbox rounds and update a small reward-weighted policy.

Requires a running Stronghold-Protocol 0.3.3 server and stronghold-mcp checkout
under `.external/`. This is a development entry point, not a unit test.

    python scripts/sandbox_train.py --rounds 2
"""

from __future__ import annotations

import argparse
import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ark_gamer.decision.pipeline import DecisionPipeline
from ark_gamer.errors import DataValidationError
from ark_gamer.sandbox.mcp_transport import McpToolTransport
from ark_gamer.sandbox.stronghold import map_stronghold_observation, to_stronghold_action
from ark_gamer.schemas.action import EndPreparationAction
from ark_gamer.simulator.enemy_generator import seed_from_battle_id
from ark_gamer.training import ActionTypeBandit, TrainingStep, TrajectoryWriter

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MCP = ROOT / ".external" / "stronghold-mcp" / "mcp" / "index.js"
DEFAULT_DATA = ROOT / ".external" / "Stronghold-Protocol-033" / "data"
DEFAULT_SIM_ROOT = ROOT / ".external" / "Stronghold-Protocol-033"
DEFAULT_TRAJECTORY = ROOT / "data" / "processed" / "training" / "trajectory.jsonl"
DEFAULT_POLICY = ROOT / "data" / "processed" / "training" / "policy.json"


def log(message: str, log_path: Path) -> None:
    print(message, flush=True)
    with log_path.open("a", encoding="utf-8") as handle:
        handle.write(message + "\n")


def action_ok(result: dict[str, Any]) -> bool:
    if result.get("ok") is False:
        return False
    reply = result.get("reply")
    return not (isinstance(reply, dict) and reply.get("t") == "error")


async def call_action(
    transport: McpToolTransport,
    action_type: str,
    fields: dict[str, Any],
    log_path: Path,
) -> dict[str, Any]:
    result = await transport.call_tool(
        "stronghold_action",
        {"type": action_type, "fields": fields, "waitForReply": True},
    )
    log(
        f"  action {action_type} {json.dumps(fields, ensure_ascii=False)} "
        f"-> {json.dumps(result, ensure_ascii=False)[:300]}",
        log_path,
    )
    return result


async def observe(
    transport: McpToolTransport,
    log_path: Path,
    label: str,
    *,
    verbose: bool = True,
) -> tuple[dict[str, Any], Any]:
    raw = await transport.call_tool("stronghold_observe", {"detail": "full", "resync": True})
    state = map_stronghold_observation(raw)
    battle = raw.get("battle") or {}
    if verbose:
        log(
            f"  observe {label}: raw={raw.get('phase')} mapped={state.phase.value} "
            f"round={state.round} gold={state.gold} hand={len(state.hand)} "
            f"board={len(state.board_pieces)} can_ready={state.can_ready} "
            f"battle_ready={battle.get('ready')}",
            log_path,
        )
    return raw, state


async def reach_prep(
    transport: McpToolTransport,
    log_path: Path,
    timeout_s: float = 60.0,
) -> tuple[dict[str, Any], Any]:
    deadline = asyncio.get_running_loop().time() + timeout_s
    while asyncio.get_running_loop().time() < deadline:
        raw, state = await observe(transport, log_path, "reach-prep")
        if state.phase.value == "preparation":
            return raw, state
        public = (raw.get("phase") or "").upper()
        if public == "INFO_CHECK":
            await call_action(transport, "g.infoReady", {}, log_path)
        elif public == "BAND_DRAFT":
            draft = raw.get("band_draft") or {}
            options = draft.get("options") or []
            if options:
                await call_action(transport, "g.band", {"bandId": options[0]["id"]}, log_path)
            else:
                await call_action(transport, "g.bandSkip", {}, log_path)
        elif public == "SP_DRAFT":
            draft = raw.get("sp_draft") or {}
            cards = draft.get("cards") or []
            idx = int(cards[0].get("idx", 0)) if cards else 0
            await call_action(transport, "g.choice", {"idx": idx}, log_path)
        await asyncio.sleep(1.0)
    raise TimeoutError("PREP not reached")


def action_key(candidate: Any) -> str:
    return json.dumps(
        candidate.action.model_dump(mode="json"),
        sort_keys=True,
        ensure_ascii=False,
    )


async def play_prep(
    transport: McpToolTransport,
    state: Any,
    policy: ActionTypeBandit,
    log_path: Path,
    max_actions: int,
) -> tuple[dict[str, Any], Any, list[str], list[dict[str, Any]]]:
    chosen_kinds: list[str] = []
    chosen_details: list[dict[str, Any]] = []
    seen: set[str] = set()
    raw: dict[str, Any] = {}
    for _ in range(max_actions):
        pipeline = DecisionPipeline().run(state, limit=12)
        ranked = policy.rerank(pipeline.recommendations)
        candidate = next(
            (
                item
                for item in ranked
                if not isinstance(item.action, EndPreparationAction)
                and action_key(item) not in seen
            ),
            None,
        )
        if candidate is None:
            break
        seen.add(action_key(candidate))
        wire = to_stronghold_action(candidate.action)
        result = await call_action(transport, wire.type, wire.fields, log_path)
        if not action_ok(result):
            log("  action rejected; stopping prep actions", log_path)
            break
        chosen_kinds.append(candidate.action.kind)
        chosen_details.append(candidate.action.model_dump(mode="json"))
        raw, state = await observe(transport, log_path, "after-action")
        if state.phase.value != "preparation":
            break

    choice = raw.get("personal_choice")
    if choice:
        choice_id = choice.get("id")
        await call_action(
            transport,
            "g.choice",
            {"idx": 0, **({"choiceId": choice_id} if choice_id else {})},
            log_path,
        )
        raw, state = await observe(transport, log_path, "after-choice")

    ready = EndPreparationAction()
    wire = to_stronghold_action(ready)
    result = await call_action(transport, wire.type, wire.fields, log_path)
    if action_ok(result):
        chosen_kinds.append("end_preparation")
        chosen_details.append(ready.model_dump(mode="json"))
    else:
        log("  ready rejected", log_path)
    return raw, state, chosen_kinds, chosen_details


async def wait_for_next_round(
    transport: McpToolTransport,
    baseline_round: int,
    log_path: Path,
    timeout_s: float = 240.0,
) -> tuple[dict[str, Any], Any]:
    deadline = asyncio.get_running_loop().time() + timeout_s
    last_phase = None
    last_battle_id = None
    while asyncio.get_running_loop().time() < deadline:
        raw, state = await observe(transport, log_path, "combat", verbose=False)
        raw_phase = raw.get("phase")
        if raw_phase != last_phase:
            log(f"  phase -> {raw_phase}", log_path)
            last_phase = raw_phase
        battle = raw.get("battle") or {}
        last_result = battle.get("lastResult")
        if isinstance(last_result, dict):
            battle_id = last_result.get("battleId")
            if battle_id != last_battle_id:
                log(
                    "  battle: " + json.dumps(last_result, ensure_ascii=False)[:400],
                    log_path,
                )
                last_battle_id = battle_id
        if state.round > baseline_round and state.phase.value == "preparation":
            return raw, state
        if raw_phase == "RESULT":
            return raw, state
        await asyncio.sleep(1.0)
    raise TimeoutError("next round not reached")


async def run(args: argparse.Namespace) -> int:
    out_dir = ROOT / "data" / "processed" / "training"
    out_dir.mkdir(parents=True, exist_ok=True)
    log_path = out_dir / "train.log"
    log_path.write_text("", encoding="utf-8")
    trajectory = TrajectoryWriter(args.trajectory)
    policy = ActionTypeBandit.load(args.policy) if args.policy.exists() else ActionTypeBandit()
    episode = datetime.now(UTC).strftime("sandbox-%Y%m%dT%H%M%SZ")
    env = {
        "STRONGHOLD_WS_URL": args.url,
        "STRONGHOLD_NAME": args.name,
        "STRONGHOLD_MCP_TOOLS": "compact",
        "STRONGHOLD_DATA_DIR": str(args.data_dir),
        "STRONGHOLD_SIM_ROOT": str(args.sim_root),
        "STRONGHOLD_LOCAL_BATTLE": "1",
        "STRONGHOLD_BATTLE_MODE": "realtime",
    }
    log(f"episode {episode}", log_path)
    log(f"policy before: {policy.weights}", log_path)

    async with McpToolTransport("node", [str(args.mcp)], env=env, timeout_s=240.0) as transport:
        await transport.call_tool("stronghold_connect", {"name": args.name})
        create_fields: dict[str, object] = {
            "mode": "solo",
            "difficulty": args.difficulty,
        }
        if args.room_version:
            create_fields["version"] = args.room_version
        await call_action(transport, "room.create", create_fields, log_path)
        await asyncio.sleep(1.0)
        await call_action(transport, "room.start", {}, log_path)
        raw, state = await reach_prep(transport, log_path)

        for _ in range(args.rounds):
            baseline_round = state.round
            life_before = state.life
            features_before = DecisionPipeline().run(state).features
            log(
                f"round {baseline_round}: life={life_before} gold={state.gold} "
                f"board={len(state.board_pieces)}",
                log_path,
            )
            raw, state, chosen_kinds, chosen_details = await play_prep(
                transport, state, policy, log_path, args.max_actions
            )
            raw, state = await wait_for_next_round(transport, baseline_round, log_path)
            life_after = state.life
            battle = raw.get("battle") or {}
            last_result = battle.get("lastResult")
            last_result = last_result if isinstance(last_result, dict) else {}
            battle_id = str(last_result.get("battleId") or "")
            try:
                match_seed = seed_from_battle_id(battle_id) if battle_id else None
            except DataValidationError:
                match_seed = None
            killed = int(last_result.get("killed") or 0)
            total = int(last_result.get("total") or 0)
            leaks = max(0, total - killed)
            hp_lost = max(0, (life_before or 0) - (life_after or 0))
            reward = killed - leaks - 0.5 * hp_lost
            log(
                f"round {baseline_round} result: killed={killed} total={total} "
                f"leaks={leaks} hp_lost={hp_lost} reward={reward:.2f}",
                log_path,
            )
            for kind in chosen_kinds:
                policy.update(kind, reward)
            policy.save(args.policy)
            trajectory.append(
                TrainingStep(
                    episode=episode,
                    round=baseline_round,
                    state=features_before.model_dump(mode="json"),
                    action_kinds=chosen_kinds,
                    action_details=chosen_details,
                    reward=reward,
                    life_before=life_before,
                    life_after=life_after,
                    battle=last_result,
                    battle_id=battle_id,
                    match_seed=match_seed,
                )
            )
            log(f"policy after round {baseline_round}: {policy.weights}", log_path)
            if raw.get("phase") == "RESULT" or (life_after is not None and life_after <= 0):
                break

        await call_action(transport, "g.leave", {}, log_path)
        await transport.call_tool("stronghold_disconnect", {})
    log(f"trajectory: {args.trajectory}", log_path)
    log(f"policy: {args.policy}", log_path)
    return 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rounds", type=int, default=2)
    parser.add_argument("--max-actions", type=int, default=8)
    parser.add_argument("--name", default="ArkTrain")
    parser.add_argument("--difficulty", default="NORMAL")
    parser.add_argument(
        "--room-version",
        default=None,
        help="可选：房间官方版本 ID（如 act3autochess@V3_1）；0.3.3 服务器不要传。",
    )
    parser.add_argument("--url", default="ws://127.0.0.1:3000/ws")
    parser.add_argument("--mcp", type=Path, default=DEFAULT_MCP)
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA)
    parser.add_argument("--sim-root", type=Path, default=DEFAULT_SIM_ROOT)
    parser.add_argument("--trajectory", type=Path, default=DEFAULT_TRAJECTORY)
    parser.add_argument("--policy", type=Path, default=DEFAULT_POLICY)
    args = parser.parse_args()
    if args.rounds < 1:
        parser.error("--rounds must be >= 1")
    if args.max_actions < 1:
        parser.error("--max-actions must be >= 1")
    return args


if __name__ == "__main__":
    raise SystemExit(asyncio.run(run(parse_args())))
