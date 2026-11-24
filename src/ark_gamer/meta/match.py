"""Deterministic match state machine and meta drafts.

This is the Python counterpart of the server's ``Match`` phase flow, reduced to
the rules that affect planning: phases, timers, strategy draft, 机变 draft,
prep readiness, combat settlement and result rows.  The actual battle remains
in :mod:`ark_gamer.simulator`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from ..data.stronghold_data import StrongholdData
from ..data.versions import resolve_mode_id
from ..simulator.enemy_generator import Bounty, Rng, derive_seed, setup_match_waves
from .bands import BandCommandState, BandCommandSystem, band_ids, start_lp
from .drafts import (
    SpCard,
    SpDraft,
    bounty_draft_cards,
    generate_sp_draft,
    shop_draft_cards,
    tactic_draft_cards,
)


class MatchPhase(StrEnum):
    LOBBY = "LOBBY"
    INFO_CHECK = "INFO_CHECK"
    BAND_DRAFT = "BAND_DRAFT"
    CUSTOM_CHECK = "CUSTOM_CHECK"
    BATTLE_CHECK = "BATTLE_CHECK"
    ROUND_START = "ROUND_START"
    SP_DRAFT = "SP_DRAFT"
    PREP = "PREP"
    COMBAT = "COMBAT"
    UNITE = "UNITE"
    FINAL_ASSAULT = "FINAL_ASSAULT"
    HIDDEN_CORE = "HIDDEN_CORE"
    SETTLE = "SETTLE"
    RESULT = "RESULT"


@dataclass
class MatchPlayer:
    player_id: str
    name: str = ""
    is_bot: bool = False
    alive: bool = True
    lp: int = 0
    funds: float = 0.0
    band_id: str = ""
    info_ready: bool = False
    ready: bool = False
    status: str = "deciding"
    bounties: list[Bounty] = field(default_factory=list)
    items: list[str] = field(default_factory=list)
    chess: list[str] = field(default_factory=list)
    bond_layers: dict[str, int] = field(default_factory=dict)
    effects: list[str] = field(default_factory=list)
    free_refreshes: int = 0
    golden_equips: int = 0
    golden_chars: int = 0
    device_overrides: dict[str, bool] = field(default_factory=dict)
    operators: dict[int, str] = field(default_factory=dict)
    shop_slots: list[int] = field(default_factory=list)
    deployable_tiles: set[tuple[int, int]] = field(default_factory=set)
    picks: dict[str, int] = field(default_factory=dict)
    rounds_survived: int = 0
    damage_dealt: float = 0.0
    leaks: int = 0
    perfect: bool = False
    command: BandCommandState = field(default_factory=BandCommandState)
    personal_choice: dict[str, Any] | None = None

    def bounty_cards(self) -> list[Bounty]:
        return [bounty for bounty in self.bounties if bounty.rounds > 0]


@dataclass
class CombatResult:
    player_id: str
    leaks: int = 0
    damage_dealt: float = 0.0
    perfect: bool = False


class MatchSimulator:
    """A single deterministic match, from INFO_CHECK to RESULT."""

    def __init__(
        self,
        data: StrongholdData,
        *,
        mode_id: str | None = None,
        seed: int = 1,
        players: list[MatchPlayer] | tuple[MatchPlayer, ...] = (),
        solo: bool | None = None,
        timer_scale: float = 1.0,
    ) -> None:
        self.data = data
        self.mode_id = resolve_mode_id(data.config, mode_id, version=data.version)
        self.mode = data.config.get("modes", {}).get(self.mode_id) or {}
        self.seed = int(seed) & 0xFFFFFFFF
        self.players = [player for player in players]
        self.timer_scale = max(0.01, float(timer_scale))
        human_count = sum(1 for player in self.players if not player.is_bot)
        self.solo = bool(solo) if solo is not None else human_count <= 1
        self.solo_untimed = human_count <= 1
        self.phase = MatchPhase.LOBBY
        self.round = 0
        self.now = 0.0
        self.deadline = 0.0
        self.paused = False
        self.team_lp = 0
        self.boss_hp = 0
        self.boss_max = 0
        self.result: list[dict[str, Any]] = []
        self.wave_template_id: str | None = None
        self.stage_id: str | None = None
        self.sp_draft: SpDraft | None = None
        self.sp_order: list[str] = []
        self.sp_turn = 0
        self.sp_taken: dict[int, str] = {}
        self.band_order: list[str] = []
        self.band_turn = 0
        self.band_skips: dict[str, int] = {}
        self.band_focus: dict[str, str] = {}
        self.unite_plan: dict[str, list[str]] | None = None
        self.commands = BandCommandSystem(data)
        self._seed_rng = Rng(derive_seed(self.seed, "match"))
        self._band_rng = Rng(derive_seed(self.seed, "band:draft"))
        self._sp_rng = Rng(derive_seed(self.seed, "sp:draft"))
        self._setup = setup_match_waves(
            data,
            self.seed,
            mode_id=self.mode_id,
            solo=self.solo,
        )
        self.stage_id = self._setup.stage_id
        self.last_round = max(
            int(self.mode.get("lastRound") or 15),
            int(self.mode.get("hiddenRound") or 0),
        )
        self.boss_round = int(self.mode.get("bossRound") or 0)
        self.hidden_round = int(self.mode.get("hiddenRound") or 0)
        self.sp_rounds = {int(value) for value in self.mode.get("spRounds") or []}
        self.timers = data.config.get("timers") or {}

    # ------------------------------------------------------------------ helpers
    def _timed(self) -> bool:
        return not self.solo_untimed

    def _set_deadline(self, seconds: float | None) -> None:
        if seconds is None or seconds <= 0 or not self._timed():
            self.deadline = 0.0
        else:
            self.deadline = self.now + seconds * self.timer_scale

    def player(self, player_id: str) -> MatchPlayer:
        for player in self.players:
            if player.player_id == player_id:
                return player
        raise KeyError(player_id)

    def alive_players(self) -> list[MatchPlayer]:
        return [player for player in self.players if player.alive]

    def _all_ready(self, flag: str) -> bool:
        alive = self.alive_players()
        return bool(alive) and all(bool(getattr(player, flag)) for player in alive)

    def _band_turn_player(self) -> MatchPlayer | None:
        while self.band_turn < len(self.band_order):
            player = self.player(self.band_order[self.band_turn])
            if player.alive and player.band_id:
                self.band_turn += 1
                continue
            return player if player.alive else None
        return None

    def _sp_turn_player(self) -> MatchPlayer | None:
        while self.sp_turn < len(self.sp_order):
            player = self.player(self.sp_order[self.sp_turn])
            if not player.alive:
                self.sp_turn += 1
                continue
            return player
        return None

    # ------------------------------------------------------------------ phases
    def start(self) -> None:
        self.phase = MatchPhase.INFO_CHECK
        for player in self.players:
            player.info_ready = player.is_bot
            player.status = "ready" if player.info_ready else "deciding"
        self._set_deadline(float(self.timers.get("infoCheck") or 25))
        self._after_info_check()

    def _after_info_check(self) -> None:
        if self.phase is not MatchPhase.INFO_CHECK:
            return
        if self._all_ready("info_ready"):
            self.enter_band_draft()

    def confirm_info(self, player_id: str) -> bool:
        if self.phase is not MatchPhase.INFO_CHECK:
            return False
        player = self.player(player_id)
        if not player.alive:
            return False
        player.info_ready = True
        player.status = "ready"
        self._after_info_check()
        return True

    def enter_band_draft(self) -> None:
        if self.phase not in {MatchPhase.INFO_CHECK, MatchPhase.LOBBY}:
            return
        self.phase = MatchPhase.BAND_DRAFT
        order = [player.player_id for player in self.alive_players()]
        if not self.solo:
            self._band_rng.shuffle(order)
        self.band_order = order
        self.band_turn = 0
        skips = (
            0
            if self.solo
            else int((self.data.config.get("bandDraft") or {}).get("skipsPerPlayer") or 1)
        )
        self.band_skips = {player_id: skips for player_id in order}
        self.band_focus.clear()
        self._start_band_turn()

    def _start_band_turn(self) -> None:
        if self.band_turn >= len(self.band_order):
            self.finish_band_draft()
            return
        player = self.player(self.band_order[self.band_turn])
        if not player.alive or player.band_id:
            self.band_turn += 1
            self._start_band_turn()
            return
        player.status = "deciding"
        self._set_deadline(float(self.timers.get("bandTurn") or 50) if self._timed() else None)

    def focus_band(self, player_id: str, band_id: str | None) -> bool:
        if self.phase is not MatchPhase.BAND_DRAFT:
            return False
        player = self.player(player_id)
        if player.band_id:
            return False
        if band_id is None:
            self.band_focus.pop(player_id, None)
            return True
        if not self._band_allowed(band_id):
            return False
        self.band_focus[player_id] = band_id
        return True

    def _band_allowed(self, band_id: str) -> bool:
        from .bands import band_allowed

        return band_allowed(self.data, band_id, self.mode_id)

    def _band_taken(self, band_id: str, player_id: str) -> bool:
        return any(
            player.player_id != player_id and player.band_id == band_id for player in self.players
        )

    def _default_band(self, player_id: str) -> str:
        default = str(
            (self.data.config.get("bandDraft") or {}).get("timeoutBandId") or "band_bldsk"
        )
        if self._band_allowed(default) and not self._band_taken(default, player_id):
            return default
        return next(
            (
                band_id
                for band_id in band_ids(self.data, self.mode_id)
                if not self._band_taken(band_id, player_id)
            ),
            default,
        )

    def _timeout_band(self, player_id: str) -> str:
        focus = self.band_focus.get(player_id)
        if focus and self._band_allowed(focus) and not self._band_taken(focus, player_id):
            return focus
        return self._default_band(player_id)

    def pick_band(self, player_id: str, band_id: str) -> bool:
        if self.phase is not MatchPhase.BAND_DRAFT:
            return False
        player = self.player(player_id)
        if not player.alive or player.band_id:
            return False
        current = self._current_band_player()
        if current is None or current.player_id != player_id:
            return False
        if not self._band_allowed(band_id) or self._band_taken(band_id, player_id):
            return False
        self._apply_band(player, band_id)
        return True

    def _current_band_player(self) -> MatchPlayer | None:
        for index in range(self.band_turn, len(self.band_order)):
            player = self.player(self.band_order[index])
            if player.alive and not player.band_id:
                return player
        return None

    def _apply_band(self, player: MatchPlayer, band_id: str) -> None:
        player.band_id = band_id
        player.lp = start_lp(self.data, band_id)
        player.status = "picked"
        self.commands.start(player.command, band_id)
        if self.band_turn < len(self.band_order):
            self.band_turn += 1
        self._start_band_turn()

    def skip_band(self, player_id: str) -> bool:
        if self.phase is not MatchPhase.BAND_DRAFT or self.solo:
            return False
        player = self.player(player_id)
        if player.band_id or self.band_skips.get(player_id, 0) <= 0:
            return False
        if self._current_band_player() is not player:
            return False
        if len(self.band_order) - self.band_turn <= 1:
            return False
        self.band_skips[player_id] -= 1
        self.band_order.pop(self.band_turn)
        self.band_order.append(player_id)
        self._start_band_turn()
        return True

    def finish_band_draft(self) -> None:
        if self.phase is not MatchPhase.BAND_DRAFT:
            return
        for player in self.alive_players():
            if not player.band_id:
                band_id = self._default_band(player.player_id)
                player.band_id = band_id
                player.lp = start_lp(self.data, band_id)
                player.status = "picked"
                self.commands.start(player.command, band_id)
        self.phase = MatchPhase.BATTLE_CHECK
        self._set_deadline(float(self.timers.get("battleCheck") or 3))
        if not self._timed():
            self.after_battle_check()

    def after_battle_check(self) -> None:
        if self.phase is MatchPhase.BATTLE_CHECK:
            self.start_round(1)

    def start_round(self, round_number: int) -> None:
        self.phase = MatchPhase.ROUND_START
        self.round = round_number
        self.wave_template_id = None
        self.sp_draft = None
        self.sp_taken.clear()
        self.team_lp = sum(player.lp for player in self.players)
        row = (self.mode.get("rounds") or {}).get(str(round_number)) or {}
        is_boss = round_number in {self.boss_round, self.hidden_round}
        if is_boss:
            self.phase = (
                MatchPhase.HIDDEN_CORE
                if round_number == self.hidden_round and round_number != self.boss_round
                else MatchPhase.FINAL_ASSAULT
            )
            self.boss_max = int(row.get("levelMaxPlayTime") or 120)
            self.boss_hp = self.boss_max
        for player in self.alive_players():
            player.ready = False
            player.status = "acting"
            player.rounds_survived = max(player.rounds_survived, round_number - 1)
            self.commands.begin_prep(player.command, round_number)
        self._set_deadline(2.0 if not is_boss else 0.0)

    def after_round_start(self) -> None:
        if self.phase not in {
            MatchPhase.ROUND_START,
            MatchPhase.FINAL_ASSAULT,
            MatchPhase.HIDDEN_CORE,
        }:
            return
        if self.round in self.sp_rounds:
            self.enter_sp_draft()
        else:
            self.enter_prep()

    def enter_sp_draft(self) -> None:
        bond_live = {
            bond_id
            for bond_id, raw in self.data.bonds.items()
            if isinstance(raw, dict) and raw.get("active", True) is not False
        }
        draft = generate_sp_draft(
            self.data,
            self._sp_rng,
            self.mode_id,
            self.round,
            solo=self.solo,
            bond_live=bond_live,
        )
        if draft is None:
            self.enter_prep()
            return
        self.phase = MatchPhase.SP_DRAFT
        self.sp_draft = draft
        order = [player.player_id for player in self.alive_players()]
        if not self.solo:
            self._sp_rng.shuffle(order)
        self.sp_order = order
        self.sp_turn = 0
        self.sp_taken.clear()
        self._start_sp_turn()

    def _start_sp_turn(self) -> None:
        player = self._sp_turn_player()
        if player is None or not self.sp_draft:
            self.finish_sp_draft()
            return
        player.status = "deciding"
        first = self.sp_turn == 0
        seconds = float(self.timers.get("spFirst" if first else "spTurn") or (30 if first else 16))
        self._set_deadline(seconds if self._timed() else None)

    def pick_sp_card(self, player_id: str, idx: int) -> bool:
        if self.phase is not MatchPhase.SP_DRAFT or not self.sp_draft:
            return False
        player = self.player(player_id)
        current = self._sp_turn_player()
        if current is None or current.player_id != player_id:
            return False
        if player.player_id in self.sp_taken.values():
            return False
        cards = self.sp_draft.cards
        if idx < 0 or idx >= len(cards):
            return False
        if idx in self.sp_taken:
            return False
        self.sp_taken[idx] = player_id
        self._apply_sp_card(player, cards[idx])
        player.status = "picked"
        self.sp_turn += 1
        self._start_sp_turn()
        return True

    def _apply_sp_card(self, player: MatchPlayer, card: SpCard) -> None:
        recipients = [player]
        if card.data.get("team"):
            recipients = self.alive_players()
        if card.family == "bounty":
            bounty = self._bounty_from_card(player, card.data)
            if bounty is not None:
                player.bounties.append(bounty)
            return
        if card.family in {"supply", "shop"}:
            item_id = str(card.data.get("id") or card.card_id)
            if item_id:
                player.items.append(item_id)
            return
        self._apply_choice_effect(card.card_id, recipients)

    def _apply_choice_effect(self, effect_id: str, recipients: list[MatchPlayer]) -> None:
        effect = self.data.effects.get(effect_id) or {}
        buffs = [buff for buff in effect.get("buffs") or [] if isinstance(buff, dict)]
        if not buffs:
            for player in recipients:
                player.effects.append(f"choice:{effect_id}")
            return
        for buff in buffs:
            key = str(buff.get("key") or "")
            raw_bb = buff.get("bb")
            bb: dict[str, Any] = raw_bb if isinstance(raw_bb, dict) else {}
            raw_bb_str = buff.get("bbStr")
            bb_str: dict[str, Any] = raw_bb_str if isinstance(raw_bb_str, dict) else {}
            for player in recipients:
                if key == "global_special_choice_gain_coin":
                    player.funds += float(bb.get("count") or 0)
                elif key == "global_special_choice_bond_addlayer":
                    count = int(bb.get("count") or 0)
                    for bond_id in str(bb_str.get("bond_list") or "").split(","):
                        bond_id = bond_id.strip()
                        if bond_id:
                            player.bond_layers[bond_id] = player.bond_layers.get(bond_id, 0) + count
                elif key == "global_special_choice_gain_equip":
                    count = int(bb.get("count") or 0)
                    for item_id in self._item_pool(bb_str, count):
                        player.items.append(item_id)
                elif key == "global_special_choice_refresh_free":
                    player.free_refreshes += int(bb.get("count") or 0)
                elif key == "single_special_choice_gain_bond_chess":
                    bond = str(bb_str.get("bond") or "")
                    count = int(bb.get("count") or 0)
                    player.chess.extend(self._bond_chess(bond, count))
                elif key == "single_special_choice_gloden_equip_chess":
                    player.golden_equips += int(bb.get("count") or 0)
                elif key == "single_special_choice_gloden_char_chess":
                    player.golden_chars += int(bb.get("count") or 0)
                elif key == "auto_chess_change_map":
                    for alias, value in bb.items():
                        if "#" in alias:
                            player.device_overrides[alias] = bool(value)
                            player.effects.append(f"map:{alias}")
                else:
                    player.effects.append(key)

    def _item_pool(self, bb_str: dict[str, Any], count: int) -> list[str]:
        pool = bb_str.get("pool")
        pools = self.data.choices.get("pools") or {}
        rows = pools.get(pool) if isinstance(pool, str) else None
        ids: list[str] = []
        if isinstance(rows, dict):
            ids = [str(value) for value in rows.get("items") or []]
            if rows.get("weighted"):
                ids = [str(value[0]) for value in rows["weighted"] if isinstance(value, list)]
        if not ids:
            ids = [
                str(item_id) for item_id, raw in self.data.items.items() if isinstance(raw, dict)
            ]
        return ids[: max(0, count)]

    def _bond_chess(self, bond: str, count: int) -> list[str]:
        candidates = [
            str(chess_id)
            for chess_id, raw in self.data.chess.items()
            if isinstance(raw, dict) and bond in (raw.get("bonds") or [])
        ]
        return candidates[: max(0, count)]

    def _bounty_from_card(
        self,
        player: MatchPlayer,
        card: dict[str, Any],
    ) -> Bounty | None:
        enemy_key = str(card.get("enemyKey") or "")
        if not enemy_key or enemy_key not in self.data.enemies:
            return None
        rounds = int(card.get("rounds") or 1)
        if card.get("multiRound") is True or rounds >= 90:
            rounds = 2
        rounds = max(1, min(99, rounds))
        return Bounty(
            bounty_id=f"bounty:{player.player_id}:{len(player.bounties)}",
            enemy_key=enemy_key,
            count=max(1, min(20, int(card.get("count") or 1))),
            coin=max(0, int(card.get("coin") or 0)),
            payout="perfect" if card.get("payout") == "perfect" else "kill",
            owner=player.player_id,
            rounds=rounds,
        )

    def finish_sp_draft(self) -> None:
        if self.phase is not MatchPhase.SP_DRAFT:
            return
        self.enter_prep()

    def enter_prep(self) -> None:
        self.phase = MatchPhase.PREP
        row = (self.mode.get("rounds") or {}).get(str(self.round)) or {}
        seconds = row.get("prepTimeData") or row.get("prepTime") or 300
        for player in self.alive_players():
            player.ready = player.is_bot
            player.status = "ready" if player.ready else "acting"
            self.commands.begin_prep(player.command, self.round)
        self._set_deadline(float(seconds))
        self._after_prep()

    def _after_prep(self) -> None:
        if self._all_ready("ready"):
            self.end_prep()

    def set_ready(self, player_id: str, ready: bool = True) -> bool:
        if self.phase is not MatchPhase.PREP:
            return False
        player = self.player(player_id)
        if not player.alive:
            return False
        if player.personal_choice is not None and ready:
            return False
        player.ready = ready
        player.status = "ready" if ready else "acting"
        self._after_prep()
        return True

    def end_prep(self) -> None:
        if self.phase is not MatchPhase.PREP:
            return
        self.phase = MatchPhase.COMBAT
        row = (self.mode.get("rounds") or {}).get(str(self.round)) or {}
        seconds = row.get("combatTimeLimit") or row.get("levelMaxPlayTime") or 60
        for player in self.alive_players():
            player.status = "combat"
        self._set_deadline(float(seconds))

    def resolve_combat(self, results: list[CombatResult]) -> None:
        if self.phase not in {
            MatchPhase.COMBAT,
            MatchPhase.FINAL_ASSAULT,
            MatchPhase.HIDDEN_CORE,
        }:
            return
        by_player = {result.player_id: result for result in results}
        for player in self.alive_players():
            result = by_player.get(player.player_id, CombatResult(player.player_id))
            player.leaks = max(0, result.leaks)
            player.damage_dealt = max(0.0, result.damage_dealt)
            player.perfect = result.perfect
        self.enter_settle()

    def enter_settle(self) -> None:
        self.phase = MatchPhase.SETTLE
        for player in self.alive_players():
            loss = min(10, max(0, player.leaks))
            player.lp = max(0, player.lp - loss)
            if player.perfect:
                player.funds += 1
            player.bounties = [
                Bounty(
                    bounty_id=bounty.bounty_id,
                    enemy_key=bounty.enemy_key,
                    count=bounty.count,
                    coin=bounty.coin,
                    payout=bounty.payout,
                    owner=bounty.owner,
                    rounds=bounty.rounds - 1,
                )
                for bounty in player.bounties
                if bounty.rounds > 1
            ]
            if player.lp <= 0:
                player.alive = False
                player.status = "dead"
            else:
                player.status = "done"
        self.team_lp = sum(player.lp for player in self.players)
        self._set_deadline(3.0)

    def after_settle(self) -> None:
        if self.phase is not MatchPhase.SETTLE:
            return
        alive = self.alive_players()
        if not alive:
            self.finish()
            return
        if self.round >= self.last_round:
            self.finish()
            return
        self.start_round(self.round + 1)

    def finish(self) -> None:
        self.phase = MatchPhase.RESULT
        self.deadline = 0.0
        ranked = sorted(
            self.players,
            key=lambda player: (player.alive, player.lp, player.damage_dealt),
            reverse=True,
        )
        self.result = [
            {
                "player_id": player.player_id,
                "rank": index + 1,
                "alive": player.alive,
                "lp": player.lp,
                "rounds": player.rounds_survived,
                "damage": player.damage_dealt,
                "band": player.band_id,
            }
            for index, player in enumerate(ranked)
        ]
        for player in self.players:
            player.status = "done" if player.alive else "dead"

    # ------------------------------------------------------------------ timers
    def tick(self, seconds: float) -> None:
        if self.paused or self.phase in {MatchPhase.RESULT, MatchPhase.LOBBY}:
            return
        self.now += max(0.0, seconds)
        if self.deadline <= 0 or self.now + 1e-9 < self.deadline:
            return
        self.deadline = 0.0
        self._on_timeout()

    def _on_timeout(self) -> None:
        if self.phase is MatchPhase.INFO_CHECK:
            for player in self.alive_players():
                player.info_ready = True
                player.status = "ready"
            self.enter_band_draft()
        elif self.phase is MatchPhase.BAND_DRAFT:
            current = self._current_band_player()
            if current is not None:
                self._apply_band(current, self._timeout_band(current.player_id))
        elif self.phase is MatchPhase.BATTLE_CHECK:
            self.after_battle_check()
        elif self.phase is MatchPhase.ROUND_START:
            self.after_round_start()
        elif self.phase is MatchPhase.SP_DRAFT:
            current = self._sp_turn_player()
            if current is not None and self.sp_draft is not None:
                available = [
                    card.idx for card in self.sp_draft.cards if card.idx not in self.sp_taken
                ]
                if available:
                    self.pick_sp_card(current.player_id, self._sp_rng.pick(available))
                else:
                    self.finish_sp_draft()
        elif self.phase is MatchPhase.PREP:
            for player in self.alive_players():
                player.ready = True
                player.status = "ready"
            self.end_prep()
        elif self.phase is MatchPhase.COMBAT:
            self.resolve_combat(
                [CombatResult(player.player_id, leaks=0) for player in self.alive_players()]
            )
        elif self.phase is MatchPhase.SETTLE:
            self.after_settle()
        elif self.phase in {MatchPhase.FINAL_ASSAULT, MatchPhase.HIDDEN_CORE}:
            self.resolve_combat(
                [CombatResult(player.player_id, leaks=0) for player in self.alive_players()]
            )

    def pause(self, paused: bool = True) -> None:
        self.paused = paused

    # ------------------------------------------------------------------ meta drafts
    def make_bounty_draft(self, count: int | None = None) -> list[dict[str, Any]]:
        return bounty_draft_cards(
            self.data,
            self._sp_rng,
            self.round,
            count or (3 if self.solo else 6),
        )

    def make_shop_draft(self, count: int | None = None) -> list[dict[str, Any]]:
        return shop_draft_cards(
            self.data,
            self._sp_rng,
            self.round,
            count or (3 if self.solo else 6),
        )

    def make_tactic_draft(self, count: int | None = None) -> list[dict[str, Any]]:
        bond_live = {
            bond_id
            for bond_id, raw in self.data.bonds.items()
            if isinstance(raw, dict) and raw.get("active", True) is not False
        }
        return tactic_draft_cards(
            self.data,
            self._sp_rng,
            self.round,
            count or (3 if self.solo else 6),
            bond_live=bond_live,
        )

    def add_bounty(self, player_id: str, card: dict[str, Any]) -> bool:
        player = self.player(player_id)
        bounty = self._bounty_from_card(player, card)
        if bounty is None:
            return False
        player.bounties.append(bounty)
        return True

    def offer_bounty_choice(
        self,
        player_id: str,
        cards: list[dict[str, Any]],
        source_item_id: str = "",
    ) -> bool:
        if self.phase is not MatchPhase.PREP:
            return False
        player = self.player(player_id)
        if not player.alive or player.ready or player.personal_choice is not None:
            return False
        candidates = [card for card in cards if card.get("enemyKey") in self.data.enemies]
        if not candidates:
            return False
        self._sp_rng.shuffle(candidates)
        player.personal_choice = {
            "id": f"choice:{player.player_id}:{self.round}",
            "round": self.round,
            "source_item_id": source_item_id,
            "cards": candidates[:3],
        }
        return True

    def pick_personal_choice(self, player_id: str, idx: int, choice_id: str) -> bool:
        if self.phase is not MatchPhase.PREP:
            return False
        player = self.player(player_id)
        pending = player.personal_choice
        if pending is None or pending.get("id") != choice_id:
            return False
        cards = pending.get("cards") or []
        if idx < 0 or idx >= len(cards):
            return False
        if not self.add_bounty(player_id, cards[idx]):
            return False
        player.personal_choice = None
        return True

    def auto_pick_personal_choice(self, player_id: str) -> bool:
        player = self.player(player_id)
        pending = player.personal_choice
        if pending is None:
            return False
        cards = pending.get("cards") or []
        if not cards:
            return False
        idx = self._sp_rng.int(len(cards))
        return self.pick_personal_choice(player_id, idx, str(pending.get("id")))

    # ------------------------------------------------------------------ commands
    def use_command(
        self,
        player_id: str,
        effect_id: str,
        target: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        player = self.player(player_id)
        return self.commands.use(
            player.command,
            effect_id=effect_id,
            target=target,
            round_number=self.round,
            funds=player.funds,
            phase=self.phase.value,
            owned_uids=set(player.operators),
            shop_slots=player.shop_slots,
            deployable_tiles=player.deployable_tiles,
        )

    def command_view(self, player_id: str) -> dict[str, Any] | None:
        player = self.player(player_id)
        self.commands.sync(
            player.command,
            round_number=self.round,
            shop_level=1,
            gold=player.funds,
            bond_counts=player.bond_layers,
        )
        return self.commands.view(
            player.command,
            round_number=self.round,
            funds=player.funds,
            special_recruit=player.personal_choice is not None,
        )

    # ------------------------------------------------------------------ public view
    def to_public(self) -> dict[str, Any]:
        return {
            "phase": self.phase.value,
            "round": self.round,
            "deadline": round(self.deadline, 3),
            "paused": self.paused,
            "seed": self.seed,
            "mode": self.mode_id,
            "stage": self.stage_id,
            "wave": self.wave_template_id,
            "teamLp": self.team_lp,
            "bossHp": {"hp": self.boss_hp, "max": self.boss_max},
            "draft": (
                {
                    "order": self.band_order,
                    "turn": self.band_turn,
                    "picks": {
                        player.player_id: player.band_id
                        for player in self.players
                        if player.band_id
                    },
                    "skipsLeft": self.band_skips,
                }
                if self.phase is MatchPhase.BAND_DRAFT
                else None
            ),
            "sp": (
                {
                    "family": self.sp_draft.family if self.sp_draft else None,
                    "cards": [
                        {
                            "idx": card.idx,
                            "kind": card.kind,
                            "name": card.name,
                            "tier": card.tier,
                            "taken": self.sp_taken.get(card.idx),
                        }
                        for card in (self.sp_draft.cards if self.sp_draft else ())
                    ],
                    "order": self.sp_order,
                    "turn": self.sp_turn,
                }
                if self.phase is MatchPhase.SP_DRAFT
                else None
            ),
            "players": [
                {
                    "playerId": player.player_id,
                    "status": player.status,
                    "alive": player.alive,
                    "lp": player.lp,
                    "band": player.band_id,
                    "ready": player.ready,
                }
                for player in self.players
            ],
            "result": self.result,
        }
