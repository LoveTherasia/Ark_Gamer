"""Walk one real 0.4.x co-op room through stronghold-mcp with two clients.

This is a manual end-to-end check, not a unit test.  It needs the bundled
Stronghold-Protocol server running with a version that supports co-op and the
bundled stronghold-mcp checkout.  Example::

    $env:SP_VERSIONS="act3autochess@V3_1"
    $env:SP_VERSION_DEFAULT="act3autochess@V3_1"
    node .external/Stronghold-Protocol-042/server/index.js
    python scripts/verify_coop_flow.py --url ws://127.0.0.1:3000/ws

The flow: host room.create(coop) -> guest room.join(code) ->
room.contentReady x2 -> room.ready x2 -> room.start -> INFO_CHECK ->
BAND_DRAFT -> CUSTOM_CHECK -> BATTLE_CHECK -> R1 PREP/COMBAT/SETTLE ->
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


def reply_ok(response: dict[str, Any]) -> bool:
    return (response.get("reply") or {}).get("t") == "ok"


async def observe(transport: McpToolTransport) -> dict[str, Any]:
    return await transport.call_tool("stronghold_observe", {"detail": "full"})


async def find_room_code(transport: McpToolTransport) -> str | None:
    for _ in range(10):
        await asyncio.sleep(0.5)
        observed = await observe(transport)
        code = (observed.get("room") or {}).get("code")
        if isinstance(code, str) and code:
            return code
    return None


def choose_band(observed: dict[str, Any], data: Any, mode_id: str) -> str | None:
    draft = observed.get("band_draft") or {}
    if not draft.get("my_turn"):
        return None
    options = draft.get("options") or draft.get("bands") or []
    for row in options:
        if isinstance(row, dict) and not row.get("taken_by"):
            band_id = row.get("id")
            if isinstance(band_id, str) and band_id:
                return band_id
    choices = band_ids(data, mode_id)
    return choices[0] if choices else None


async def play_prep(
    transport: McpToolTransport,
    observed: dict[str, Any],
) -> None:
    field = observed.get("field") or {}
    deploy = field.get("deploy_melee") or []
    bought = await call(transport, "g.buy", {"slot": 0})
    if reply_ok(bought) and deploy:
        await asyncio.sleep(0.3)
        fresh = await observe(transport)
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


async def drive_player(
    transport: McpToolTransport,
    *,
    data: Any,
    mode_id: str,
    done: set[tuple[str, int]],
    observed: dict[str, Any],
) -> None:
    phase = str(observed.get("phase") or "")
    round_number = int(observed.get("round") or 0)
    key = (phase, round_number)
    if phase == "INFO_CHECK" and key not in done:
        done.add(key)
        await call(transport, "g.infoReady")
    elif phase == "BAND_DRAFT":
        band_id = choose_band(observed, data, mode_id)
        if band_id:
            await call(transport, "g.band", {"bandId": band_id})
    elif phase == "CUSTOM_CHECK" and key not in done:
        done.add(key)
        try:
            await call(transport, "g.diyBring", diy_bring_payload())
        except StrongholdTransportError as exc:
            if "Invalid option" in str(exc):
                raise SystemExit(
                    "FAIL: bundled stronghold-mcp does not declare g.diyBring; "
                    "update the bridge or disable CUSTOM_CHECK."
                ) from exc
            raise
    elif phase == "PREP" and key not in done:
        done.add(key)
        await play_prep(transport, observed)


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
    host_done: set[tuple[str, int]] = set()
    guest_done: set[tuple[str, int]] = set()

    async with (
        McpToolTransport("node", [str(DEFAULT_MCP)], env=env, timeout_s=120.0) as host,
        McpToolTransport("node", [str(DEFAULT_MCP)], env=env, timeout_s=120.0) as guest,
    ):
        prefix = args.name[:6]
        host_welcome = await host.call_tool("stronghold_connect", {"name": f"{prefix}-host"})
        guest_welcome = await guest.call_tool("stronghold_connect", {"name": f"{prefix}-guest"})
        cs = version_content_cs(host_welcome, args.version)
        if cs is None:
            print(f"FAIL: the server did not offer version {args.version}")
            return 1
        summary["host"] = host_welcome.get("playerId")
        summary["guest"] = guest_welcome.get("playerId")
        print(f"[connect] host={summary['host']} guest={summary['guest']} cs={cs[:16]}")

        created = await call(
            host,
            "room.create",
            room_create_payload(
                mode="coop",
                difficulty=args.difficulty,
                version=args.version,
                mode_id=args.mode_id,
            ),
        )
        if not reply_ok(created):
            print("FAIL: room.create", json.dumps(created, ensure_ascii=False))
            return 1
        code = await find_room_code(host)
        if not code:
            print("FAIL: room.create did not expose a room code")
            return 1
        summary["room"] = code
        print(f"[room] {code} created")

        joined = await call(guest, "room.join", {"code": code})
        if not reply_ok(joined):
            print("FAIL: room.join", json.dumps(joined, ensure_ascii=False))
            return 1
        print(f"[room] guest joined {code}")

        for name, transport in (("host", host), ("guest", guest)):
            ready = await call(transport, "room.contentReady", content_ready_payload(cs))
            if not reply_ok(ready):
                print(f"FAIL: room.contentReady ({name})", json.dumps(ready, ensure_ascii=False))
                return 1
        for name, transport in (("host", host), ("guest", guest)):
            ready = await call(transport, "room.ready", {"ready": True})
            if not reply_ok(ready):
                print(f"FAIL: room.ready ({name})", json.dumps(ready, ensure_ascii=False))
                return 1
        print("[room] both seats ready")
        started = await call(host, "room.start")
        if not reply_ok(started):
            print("FAIL: room.start", json.dumps(started, ensure_ascii=False))
            return 1
        print("[room] match started")

        deadline = asyncio.get_running_loop().time() + args.timeout
        while asyncio.get_running_loop().time() < deadline:
            await asyncio.sleep(1.0)
            host_obs, guest_obs = await asyncio.gather(observe(host), observe(guest))
            phase = str(host_obs.get("phase") or "")
            round_number = int(host_obs.get("round") or 0)
            if not phases or phases[-1] != phase:
                phases.append(phase)
                print(f"[phase] {phase} round={round_number}")
            if phase == "RESULT":
                summary.update(ok=True, round=round_number, reason="result")
                break
            if phase in {"SETTLE", "ROUND_START", "PREP"} and round_number >= 2:
                host_me = host_obs.get("me") or {}
                guest_me = guest_obs.get("me") or {}
                summary.update(
                    ok=True,
                    round=round_number,
                    reason="round-completed",
                    host_lp=host_me.get("lp"),
                    guest_lp=guest_me.get("lp"),
                    host_stats=host_me.get("stats"),
                    guest_stats=guest_me.get("stats"),
                )
                break
            try:
                await asyncio.gather(
                    drive_player(
                        host,
                        data=data,
                        mode_id=args.mode_id,
                        done=host_done,
                        observed=host_obs,
                    ),
                    drive_player(
                        guest,
                        data=data,
                        mode_id=args.mode_id,
                        done=guest_done,
                        observed=guest_obs,
                    ),
                )
            except StrongholdTransportError as exc:
                print(f"[warn] action failed: {exc}")
        await asyncio.gather(
            host.call_tool("stronghold_disconnect", {}),
            guest.call_tool("stronghold_disconnect", {}),
        )

    print(json.dumps(summary, ensure_ascii=False, indent=2))
    if not summary["ok"]:
        print("FAIL: the co-op flow did not complete a round within the timeout")
        return 1
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="ws://127.0.0.1:3000/ws")
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA)
    parser.add_argument("--version", default="act3autochess@V3_1_1")
    parser.add_argument("--mode-id", default="mode_multi_normal")
    parser.add_argument("--difficulty", default="NORMAL")
    parser.add_argument("--name", default="Coop")
    parser.add_argument("--timeout", type=float, default=240.0)
    return asyncio.run(run(parser.parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())
