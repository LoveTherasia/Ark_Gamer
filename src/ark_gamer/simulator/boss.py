"""Boss parts, shared HP pool, pairing and Final Assault / Hidden Core."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from ..data.stronghold_data import load_stronghold_data
from ..simulator.enemy_generator import Rng, derive_seed
from .deterministic import DeterministicBattleSimulator
from .multiplayer import FieldSpec
from .wave_scenario import build_wave_scenario


@dataclass
class BossPool:
    boss_id: str
    max_hp: float
    hp: float
    damage_by_player: dict[str, float] = field(default_factory=dict)

    @property
    def dead(self) -> bool:
        return self.hp <= 0

    def add_damage(self, amount: float, player_id: str = "") -> float:
        applied = min(max(0.0, amount), self.hp)
        self.hp -= applied
        if player_id:
            self.damage_by_player[player_id] = self.damage_by_player.get(player_id, 0.0) + applied
        return applied


@dataclass
class BossFieldResult:
    player_id: str
    damage: float
    leaks: dict[str, int]
    lp_loss: int
    life_after: int
    result: object


@dataclass
class BossEncounterResult:
    pool: BossPool
    pairs: tuple[tuple[str, ...], ...]
    fields: dict[str, BossFieldResult]
    overtime: bool = False

    @property
    def victory(self) -> bool:
        return self.pool.dead


def boss_max_hp(data, mode_id: str, boss_id: str) -> float:
    raw = data.bosses.get(boss_id) or {}
    by_mode = raw.get("bloodByMode") if isinstance(raw, dict) else None
    if isinstance(by_mode, dict) and isinstance(by_mode.get(mode_id), (int, float)):
        return float(by_mode[mode_id])
    blood = raw.get("bloodPoint") if isinstance(raw, dict) else None
    if isinstance(blood, dict):
        for key in ("NORMAL", "HARD", "ABYSS", "FUNNY"):
            if isinstance(blood.get(key), (int, float)):
                return float(blood[key])
    return 100000.0


def pair_players(player_ids: list[str], *, seed: int = 1) -> tuple[tuple[str, ...], ...]:
    order = list(player_ids)
    Rng(derive_seed(seed, "boss:pair")).shuffle(order)
    pairs: list[tuple[str, ...]] = []
    for index in range(0, len(order), 2):
        pairs.append(tuple(order[index : index + 2]))
    return tuple(pairs)


class BossEncounter:
    def __init__(
        self,
        data_dir: str | Path | None = None,
        *,
        match_seed: int,
        round_number: int,
        mode_id: str | None = None,
        solo: bool = False,
        seed: int = 1,
        boss_id: str | None = None,
    ) -> None:
        from ..data.versions import resolve_mode_id
        from ..simulator.enemy_generator import setup_match_waves

        self.data = load_stronghold_data(data_dir)
        self.match_seed = match_seed
        self.round_number = round_number
        self.solo = solo
        self.seed = seed
        self.boss_id = boss_id
        self.mode_id = resolve_mode_id(
            self.data.config,
            mode_id,
            version=self.data.version,
        )
        mode = (self.data.config.get("modes") or {}).get(self.mode_id) or {}
        setup = setup_match_waves(
            self.data,
            match_seed,
            mode_id=self.mode_id,
            solo=solo,
        )
        if self.boss_id is None:
            if round_number == mode.get("hiddenRound"):
                self.boss_id = setup.hidden_boss_id
            else:
                self.boss_id = setup.boss_id
        assert self.boss_id is not None
        boss_raw = self.data.bosses.get(self.boss_id) or {}
        templates = boss_raw.get("templates") if isinstance(boss_raw, dict) else None
        entry = templates.get(self.mode_id) if isinstance(templates, dict) else None
        self.boss_wave_id = str((entry or {}).get("template") or "")
        self.pool = BossPool(
            boss_id=self.boss_id,
            max_hp=boss_max_hp(self.data, self.mode_id or "", self.boss_id),
            hp=boss_max_hp(self.data, self.mode_id or "", self.boss_id),
        )

    def run(self, players: list[FieldSpec]) -> BossEncounterResult:
        pairs = pair_players([player.player_id for player in players], seed=self.seed)
        fields: dict[str, BossFieldResult] = {}
        for index, player in enumerate(players):
            scenario = build_wave_scenario(
                self.data.root,
                wave_id=self.boss_wave_id,
                placements=player.placements,
                mode_id=self.mode_id,
                round_number=self.round_number,
                life=player.life,
                # A named boss must use its own template wave; the generated
                # normal wave would otherwise override the template and can be a
                # different boss (or no boss at all).
                match_seed=None if self.boss_wave_id else self.match_seed,
                solo=self.solo,
                owner_player_id=player.player_id,
            )
            owner_player_id = player.player_id

            def damage_sink(
                pool_id: str,
                amount: float,
                owner: str,
                owner_player_id: str = owner_player_id,
            ) -> None:
                self.pool.add_damage(amount, owner or owner_player_id)

            result = DeterministicBattleSimulator().simulate_scenario(
                scenario,
                seed=self.seed + index,
                shared_damage_sink=damage_sink,
            )
            leaks: dict[str, int] = {}
            for event in result.leaks:
                leaks[event.enemy_id] = leaks.get(event.enemy_id, 0) + event.count
            damage = float(result.boss_damage)
            self.pool.add_damage(damage, player.player_id)
            fields[player.player_id] = BossFieldResult(
                player_id=player.player_id,
                damage=damage,
                leaks=leaks,
                lp_loss=min(10, max(0, result.hp_lost)),
                life_after=max(0, player.life - min(10, max(0, result.hp_lost))),
                result=result,
            )
        return BossEncounterResult(
            pool=self.pool,
            pairs=pairs,
            fields=fields,
        )
