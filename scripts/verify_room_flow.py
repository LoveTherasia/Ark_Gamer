"""Walk one real 0.4.0 regulation room flow through stronghold-mcp.

This is a manual end-to-end check, not a unit test: it needs the bundled
Stronghold-Protocol server running with the version enabled and the bundled
stronghold-mcp checkout.  Example::

    node .external/Stronghold-Protocol-042/server/index.js  # with SP_VERSIONS=...
    python scripts/verify_room_flow.py --url ws://127.0.0.1:3000/ws

The flow: room.create(version) -> room.contentReady(cs) -> ready -> start ->
INFO_CHECK -> BAND_DRAFT -> CUSTOM_CHECK -> PREP -> COMBAT -> SETTLE ->
ROUND_START(2).  The bundled battle runner declines version content sets and
the server resolves that field at its result deadline; the script waits for it.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from ark_gamer.data import load_stronghold_data  # noqa: E402
from ark_gamer.errors import StrongholdTransportError  # noqa: E402
from ark_gamer.meta.bands import band_ids  # noqa: E402
from ark_gamer.sandbox.mcp_protocol import (  # noqa: E402
    content_ready_payload,
    diy_bring_payload,
    room_create_payload,
    version_content_cs,
)
from ark_gamer.sandbox.mcp_transport import McpToolTransport  # noqa: E402

DEFAULT_DATA = (
    ROOT / ".external" / "Stronghold-Protocol" / "data" / "versions" / "act3autochess-v3_1_1"
)
DEFAULT_MCP = ROOT / ".external" / "stronghold-mcp" / "mcp" / "index.js"
SIM_ROOT = ROOT / ".external" / "Stronghold-Protocol-042"


async def call(
    transport: McpToolTransport,
    action: str,
    fields: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return await transport.call_tool(
        "stronghold_action",
        {
            "type": action,
            "fields": fields or {},
            "waitForReply": True,
        },
    )


async def run(args: argparse.Namespace) -> int:
    if not args.data_dir.exists() or not DEFAULT_MCP.exists():
        print("SKIP: .external Stronghold-Protocol / stronghold-mcp is not installed")
        return 2
    data = load_stronghold_data(args.data_dir)
    env = {
        "STRONGHOLD_WS_URL": args.url,
        "STRONGHOLD_DATA_DIR": str(args.data_dir),
        "STRONGHOLD_SIM_ROOT": str(SIM_ROOT),
        "STRONGHOLD_LOCAL_BATTLE": "1",
    }
    phases: list[str] = []
    summary: dict[str, Any] = {"ok": False, "phases": phases}
    async with McpToolTransport("node", [str(DEFAULT_MCP)], env=env, timeout_s=120.0) as transport:
        welcome = await transport.call_tool("stronghold_connect", {"name": args.name})
        cs = version_content_cs(welcome, args.version)
        if cs is None:
            print(f"FAIL: the server did not offer version {args.version}")
            return 1
        summary["player"] = welcome.get("playerId")

        created = await call(
            transport,
            "room.create",
            room_create_payload(
                mode="solo",
                difficulty=args.difficulty,
                version=args.version,
                mode_id=args.mode_id,
                solo_unlimited=True,
            ),
        )
        if created.get("reply", {}).get("t") != "ok":
            print("FAIL: room.create", json.dumps(created, ensure_ascii=False))
            return 1
        await call(transport, "room.contentReady", content_ready_payload(cs))
        await call(transport, "room.ready", {"ready": True})
        started = await call(transport, "room.start")
        if started.get("reply", {}).get("t") != "ok":
            print("FAIL: room.start", json.dumps(started, ensure_ascii=False))
            return 1

        done: set[tuple[str, int]] = set()
        deadline = asyncio.get_running_loop().time() + args.timeout
        while asyncio.get_running_loop().time() < deadline:
            await asyncio.sleep(1.0)
            observed = await transport.call_tool("stronghold_observe", {"detail": "full"})
            phase = str(observed.get("phase") or "")
            round_number = int(observed.get("round") or 0)
            if not phases or phases[-1] != phase:
                phases.append(phase)
                print(f"[phase] {phase} round={round_number}")
            if phase == "RESULT":
                summary.update(ok=True, round=round_number, reason="result")
                break
            if phase in {"SETTLE", "ROUND_START", "PREP"} and round_number >= 2:
                me = observed.get("me") or {}
                summary.update(
                    ok=True,
                    round=round_number,
                    reason="round-completed",
                    lp=me.get("lp"),
                    stats=me.get("stats"),
                )
                break
            key = (phase, round_number)
            if phase == "INFO_CHECK" and key not in done:
                done.add(key)
                await call(transport, "g.infoReady")
            elif phase == "BAND_DRAFT":
                draft = observed.get("band_draft") or {}
                if draft.get("my_turn"):
                    options = draft.get("options") or draft.get("bands") or []
                    choice = next(
                        (
                            row
                            for row in options
                            if isinstance(row, dict) and not row.get("taken_by")
                        ),
                        None,
                    )
                    band_id = choice.get("id") if choice else None
                    if not band_id:
                        choices = band_ids(data, args.mode_id)
                        band_id = choices[0] if choices else None
                    if band_id:
                        await call(transport, "g.band", {"bandId": band_id})
                        summary["band"] = band_id
            elif phase == "CUSTOM_CHECK" and key not in done:
                done.add(key)
                try:
                    await call(transport, "g.diyBring", diy_bring_payload())
                except StrongholdTransportError as exc:
                    if "Invalid option" in str(exc):
                        print(
                            "FAIL: bundled stronghold-mcp does not declare g.diyBring; "
                            "update the bridge or disable CUSTOM_CHECK."
                        )
                        return 3
                    raise
            elif phase == "PREP" and key not in done:
                done.add(key)
                deploy = (observed.get("field") or {}).get("deploy_melee") or []
                bought = await call(transport, "g.buy", {"slot": 0})
                if bought.get("reply", {}).get("t") == "ok" and deploy:
                    await asyncio.sleep(0.3)
                    fresh = await transport.call_tool("stronghold_observe", {"detail": "full"})
                    hand = fresh.get("hand") or []
                    if hand:
                        row, col = deploy[0]
                        await call(
                            transport,
                            "g.move",
                            {
                                "uid": hand[0].get("uid"),
                                "to": {"area": "board", "row": row, "col": col},
                            },
                        )
                await call(transport, "g.ready", {"ready": True})
        await transport.call_tool("stronghold_disconnect", {})

    print(json.dumps(summary, ensure_ascii=False, indent=2))
    if not summary["ok"]:
        print("FAIL: the flow did not complete a round within the timeout")
        return 1
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="ws://127.0.0.1:3000/ws")
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA)
    parser.add_argument("--version", default="act3autochess@V3_1_1")
    parser.add_argument("--mode-id", default="mode_single_5")
    parser.add_argument("--difficulty", default="NORMAL")
    parser.add_argument("--name", default="RoomFlow")
    parser.add_argument("--timeout", type=float, default=180.0)
    return asyncio.run(run(parser.parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())
