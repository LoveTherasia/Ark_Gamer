"""Per-player result rows, titles, trophies, rewards and replay frames."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

STAT_OF = {
    "lp": lambda player: player.lp,
    "damage": lambda player: player.damage_dealt,
    "kills": lambda player: getattr(player, "kills", 0),
    "perfectRounds": lambda player: getattr(player, "perfect_rounds", 0),
    "rounds": lambda player: player.rounds_survived,
    "gold": lambda player: getattr(player, "gold_spent", 0),
}


@dataclass
class ReplayRecorder:
    every: int = 3
    tick: int = 0
    frames: list[dict[str, Any]] = field(default_factory=list)

    def record(self, match: Any) -> None:
        self.tick += 1
        if self.tick % max(1, self.every) != 0:
            return
        self.frames.append(
            {
                "tick": self.tick,
                "time": round(float(match.now), 3),
                "phase": match.phase.value,
                "round": match.round,
                "players": [
                    {
                        "playerId": player.player_id,
                        "lp": player.lp,
                        "alive": player.alive,
                        "funds": int(player.funds),
                    }
                    for player in match.players
                ],
            }
        )


def _title_for(
    data: Any,
    players: list[Any],
    victory: bool,
) -> dict[str, str]:
    config = data.config or {}
    titles = config.get("titles") or []
    assigned: dict[str, str] = {}
    for title in titles:
        if not isinstance(title, dict):
            continue
        stat = title.get("stat")
        if stat not in STAT_OF or (title.get("onlyOnWin") and not victory):
            continue
        candidates = [
            player
            for player in players
            if STAT_OF[stat](player) > 0 and (title.get("rule") != "min" or player.alive)
        ]
        if not candidates:
            continue
        reverse = title.get("rule") != "min"
        candidates.sort(
            key=lambda player: (STAT_OF[stat](player), player.player_id),
            reverse=reverse,
        )
        name = str(title.get("name") or title.get("titleId") or stat)
        for player in candidates:
            if player.player_id not in assigned:
                assigned[player.player_id] = name
                break
    return assigned


def _trophies_for(data: Any, rounds_passed: int, *, solo: bool) -> int:
    config = data.config or {}
    trophies = config.get("trophies") or {}
    if solo or not isinstance(trophies, dict):
        return 0
    rows = trophies.get("byRoundsPassed")
    if not isinstance(rows, list):
        return 0
    for row in rows:
        if not isinstance(row, dict):
            continue
        maximum = row.get("maxRound")
        if isinstance(maximum, (int, float)) and rounds_passed <= maximum:
            value = row.get("NORMAL") or row.get("HARD") or row.get("ABYSS") or 0
            return int(value)
    return 0


def _reward_for(data: Any, rounds_passed: int) -> int:
    config = data.config or {}
    rewards = config.get("rewards") or {}
    rows = rewards.get("baseByRoundsPassed") if isinstance(rewards, dict) else None
    if not isinstance(rows, list):
        return 0
    applicable = [
        row
        for row in rows
        if isinstance(row, dict)
        and isinstance(row.get("round"), int)
        and rounds_passed >= int(row["round"])
    ]
    if not applicable:
        return 0
    row = max(applicable, key=lambda item: int(item["round"]))
    base = row.get("reward") or row.get("value") or 0
    return int(base) if isinstance(base, (int, float)) else 0


def build_match_result(
    data: Any,
    match: Any,
    *,
    victory: bool | None = None,
    hidden_reached: bool = False,
    hidden_cleared: bool = False,
    reason: str = "completed",
) -> dict[str, Any]:
    mode = (data.config.get("modes") or {}).get(match.mode_id) or {}
    boss_round = int(mode.get("bossRound") or 0)
    hidden_round = int(mode.get("hiddenRound") or 0)
    if victory is None:
        alive = any(player.alive for player in match.players)
        victory = alive and match.boss_hp <= 0 if match.boss_max else alive
    team_rounds = (
        boss_round + (1 if hidden_cleared else 0)
        if victory
        else max(0, min(match.round, boss_round or match.round) - 1)
    )
    titles = _title_for(data, [player for player in match.players if player.alive], victory)
    rows: list[dict[str, Any]] = []
    for player in match.players:
        rounds_passed = max(0, player.rounds_survived) if not player.alive else team_rounds
        rows.append(
            {
                "playerId": player.player_id,
                "alive": player.alive,
                "victory": bool(victory and player.alive),
                "roundsPassed": rounds_passed,
                "lp": max(0, player.lp),
                "damage": player.damage_dealt,
                "leaks": player.leaks,
                "band": player.band_id,
                "title": titles.get(player.player_id),
                "trophies": _trophies_for(data, rounds_passed, solo=match.solo),
                "reward": _reward_for(data, rounds_passed),
            }
        )
    ranked = sorted(
        rows,
        key=lambda row: (row["alive"], row["lp"], row["damage"]),
        reverse=True,
    )
    for index, row in enumerate(ranked, start=1):
        row["rank"] = index
    return {
        "t": "m.result",
        "seed": match.seed,
        "version": data.version.version_id,
        "mode": match.mode_id,
        "stage": match.stage_id,
        "boss": {
            "round": boss_round,
            "hiddenRound": hidden_round,
            "hp": match.boss_hp,
            "max": match.boss_max,
        },
        "victory": bool(victory),
        "roundsPassed": team_rounds,
        "hiddenReached": hidden_reached,
        "hiddenCleared": hidden_cleared,
        "reason": reason,
        "players": rows,
        "replay": {
            "replayId": getattr(match, "replay_id", ""),
            "seed": match.seed,
            "frames": list(getattr(match, "replay_frames", [])),
            "events": list(getattr(match, "replay_events", [])),
        },
    }
