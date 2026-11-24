"""Multi-player fields, ownership and LP attribution."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from ..data.stronghold_data import load_stronghold_data
from ..schemas.common import GridPosition
from .deterministic import DeterministicBattleSimulator
from .scenario import SimScenario
from .wave_scenario import build_wave_scenario


@dataclass
class FieldSpec:
    player_id: str
    placements: list[tuple[str, GridPosition, str]] = field(default_factory=list)
    half: str = "L"
    life: int = 28


@dataclass
class FieldResult:
    player_id: str
    half: str
    life_before: int
    leaks: dict[str, int]
    leak_damage: int
    lp_loss: int
    life_after: int
    scenario: SimScenario
    result: object


@dataclass
class MultiplayerRoundResult:
    fields: dict[str, FieldResult]
    composition: tuple[str, ...]
    perfect_players: tuple[str, ...]
    leakers: tuple[str, ...]

    @property
    def team_lp(self) -> int:
        return sum(field.life_after for field in self.fields.values())

    def leaks_by_player(self) -> dict[str, int]:
        return {player_id: sum(field.leaks.values()) for player_id, field in self.fields.items()}


def assign_halves(players: list[FieldSpec]) -> None:
    for index, player in enumerate(players):
        player.half = "L" if index % 2 == 0 else "R"


class MultiplayerRound:
    """Runs one field per player over the same shared composition."""

    def __init__(
        self,
        data_dir: str | Path | None = None,
        *,
        wave_id: str = "",
        match_seed: int | None = None,
        round_number: int = 1,
        mode_id: str | None = None,
        seed: int = 1,
        solo: bool = False,
    ) -> None:
        self.data = load_stronghold_data(data_dir)
        self.wave_id = wave_id
        self.match_seed = match_seed
        self.round_number = round_number
        self.mode_id = mode_id
        self.seed = seed
        self.solo = solo

    def build_scenarios(self, players: list[FieldSpec]) -> dict[str, SimScenario]:
        scenarios: dict[str, SimScenario] = {}
        for player in players:
            scenario = build_wave_scenario(
                self.data.root,
                wave_id=self.wave_id,
                placements=player.placements,
                mode_id=self.mode_id,
                round_number=self.round_number,
                life=player.life,
                match_seed=self.match_seed,
                solo=self.solo,
                owner_player_id=player.player_id,
            )
            scenario.scenario_id = f"{scenario.scenario_id}-{player.player_id}"
            scenarios[player.player_id] = scenario
        self._validate_composition(scenarios)
        return scenarios

    def _validate_composition(self, scenarios: dict[str, SimScenario]) -> None:
        signatures = {
            tuple((enemy.enemy_id, enemy.spawn_at_s, enemy.count) for enemy in scenario.enemies)
            for scenario in scenarios.values()
        }
        if len(signatures) > 1:
            raise ValueError("multiplayer fields must share one composition")

    def run(self, players: list[FieldSpec]) -> MultiplayerRoundResult:
        if len(players) < 2:
            raise ValueError("multiplayer rounds need at least two players")
        assign_halves(players)
        scenarios = self.build_scenarios(players)
        fields: dict[str, FieldResult] = {}
        composition: tuple[str, ...] = ()
        for index, player in enumerate(players):
            scenario = scenarios[player.player_id]
            if not composition:
                composition = tuple(enemy.enemy_id for enemy in scenario.enemies)
            result = DeterministicBattleSimulator().simulate_scenario(
                scenario,
                seed=self.seed + index,
            )
            leak_counts: Counter[str] = Counter()
            for event in result.leaks:
                leak_counts[event.enemy_id] += event.count
            leak_damage = result.hp_lost
            lp_loss = min(10, max(0, leak_damage))
            fields[player.player_id] = FieldResult(
                player_id=player.player_id,
                half=player.half,
                life_before=player.life,
                leaks=dict(leak_counts),
                leak_damage=leak_damage,
                lp_loss=lp_loss,
                life_after=max(0, player.life - lp_loss),
                scenario=scenario,
                result=result,
            )
        perfect = tuple(
            player_id for player_id, field in fields.items() if sum(field.leaks.values()) == 0
        )
        leakers = tuple(
            player_id for player_id, field in fields.items() if sum(field.leaks.values()) > 0
        )
        return MultiplayerRoundResult(
            fields=fields,
            composition=composition,
            perfect_players=perfect,
            leakers=leakers,
        )
