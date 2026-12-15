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

from ..data.rules import version_rules
from ..data.stronghold_data import StrongholdData
from ..data.versions import resolve_mode_id
from ..simulator.boss import boss_max_hp, pair_players
from ..simulator.enemy_generator import Bounty, Rng, derive_seed, setup_match_waves
from .band_hooks import BandGrant, BandHooks, BandLayerGrant
from .bands import BandCommandState, BandCommandSystem, band_ids, start_lp
from .bond_hooks import BondHooks
from .bonds import BondState, BondSystem
from .bots import BotController
from .drafts import (
    SpCard,
    SpDraft,
    bounty_draft_cards,
    generate_sp_draft,
    shop_draft_cards,
    tactic_draft_cards,
)
from .economy import Economy, ShopSlot, ShopState
from .inventory import Inventory
from .items import EquipmentSystem
from .loadout import Roster
from .pool import SharedPool
from .results import ReplayRecorder, build_match_result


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
    pending_funds: float = 0.0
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
    shop: ShopState = field(default_factory=ShopState)
    band_refresh_grants: int = 0
    band_pending_grants: int = 0
    band_bought_round: int = 0
    band_gain_counts: dict[int, int] = field(default_factory=dict)
    band_bond_refreshes: int = 0
    band_bond_refresh_bond: str = ""
    band_bond_refresh_count: int = 0
    equip_discount_amount: int = 0
    equip_discount_uses: int = 0
    item_round_coins: int = 0
    item_growth: dict[int, int] = field(default_factory=dict)
    band_buy_counts: dict[str, int] = field(default_factory=dict)
    bond_layer_coins: dict[str, int] = field(default_factory=dict)
    bond_discount_tier: dict[str, int] = field(default_factory=dict)
    inventory: Inventory | None = None
    roster: Roster | None = None
    seat: int = 0
    kills: int = 0
    perfect_rounds: int = 0
    gold_spent: int = 0
    eliminated_round: int | None = None
    connected: bool = True
    last_seen: float = 0.0
    ai_takeover: bool = False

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
        self.bots = {
            player.player_id: BotController(self.seed + index, player.player_id)
            for index, player in enumerate(self.players)
        }
        human_count = sum(1 for player in self.players if not player.is_bot)
        self.solo = bool(solo) if solo is not None else human_count <= 1
        self.solo_untimed = human_count <= 1
        self.phase = MatchPhase.LOBBY
        self.round = 0
        self.now = 0.0
        self.deadline = 0.0
        self.paused = False
        self.team_lp = 0
        self.boss_hp: float = 0.0
        self.boss_max: float = 0.0
        self.boss_pairs: tuple[tuple[str, ...], ...] = ()
        self.boss_overtime = False
        self.boss_round_active = False
        self.hidden_reached = False
        self.hidden_cleared = False
        self.result: list[dict[str, Any]] = []
        self.match_result: dict[str, Any] | None = None
        self.replay = ReplayRecorder()
        self.replay_frames: list[dict[str, Any]] = []
        self.replay_events: list[dict[str, Any]] = []
        self.replay_id = f"replay-{self.seed}"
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
        self.unite_plan_object: Any = None
        self.commands = BandCommandSystem(data)
        self._band_hook_cache: dict[str, BandHooks] = {}
        self._bond_hook_cache: dict[str, BondHooks] = {}
        self._seed_rng = Rng(derive_seed(self.seed, "match"))
        self._band_rng = Rng(derive_seed(self.seed, "band:draft"))
        self._sp_rng = Rng(derive_seed(self.seed, "sp:draft"))
        self._shop_rng = Rng(derive_seed(self.seed, "shop"))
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
        self.rules = version_rules(data.config)
        self.economy = Economy(data, self.mode_id, solo=self.solo)
        self.pool = SharedPool(data, coop_multiplier=1 if self.solo else 2)
        self.bonds = BondSystem(data, mode_id=self.mode_id)
        self.items = EquipmentSystem(data)
        self.disabled_bonds: set[str] = set()
        self.bond_groups: list[list[str]] = []
        for seat, player in enumerate(self.players):
            player.seat = seat
            player.inventory = Inventory(
                data,
                equipment_size=5 if self.rules.equip_hand else 0,
            )
            player.roster = Roster(data)
            player.shop.upgrade_price = self.economy.upgrade_price_for(player.shop.level)

    # ------------------------------------------------------------------ helpers
    def record_event(self, kind: str, **payload: Any) -> dict[str, Any]:
        event = {"seq": len(self.replay_events), "kind": kind, **payload}
        self.replay_events.append(event)
        return event

    def drain_events(self, since: int = 0) -> list[dict[str, Any]]:
        return self.replay_events[max(0, since) :]

    @classmethod
    def from_room(cls, data: StrongholdData, room: Any) -> MatchSimulator:
        players = [
            MatchPlayer(
                player_id=seat.player_id,
                name=seat.name or seat.player_id,
                is_bot=seat.is_bot,
            )
            for seat in room.seats
            if not seat.spectator
        ]
        human_count = sum(1 for player in players if not player.is_bot)
        return cls(
            data,
            mode_id=room.mode_id,
            seed=room.seed,
            players=players,
            solo=human_count <= 1,
        )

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

    def set_connected(self, player_id: str, connected: bool, *, now: float | None = None) -> bool:
        player = self.player(player_id)
        current = self.now if now is None else now
        if connected and not player.connected and current - player.last_seen > 600:
            return False
        player.connected = connected
        player.last_seen = current
        if not connected and player.is_bot:
            player.ai_takeover = True
        return True

    def takeover(self, player_id: str, enabled: bool = True) -> bool:
        player = self.player(player_id)
        player.ai_takeover = enabled
        return True

    def _bot_controlled(self, player: MatchPlayer) -> bool:
        return player.is_bot or player.ai_takeover or not player.connected

    def _auto_band(self, player: MatchPlayer) -> None:
        bot = self.bots[player.player_id]
        allowed = band_ids(self.data, self.mode_id)
        taken = {
            other.band_id
            for other in self.players
            if other.player_id != player.player_id and other.band_id
        }
        band_id = bot.pick_band(self.data, taken, allowed=allowed)
        if band_id:
            self._apply_band(player, band_id)

    def _auto_sp(self, player: MatchPlayer) -> None:
        if self.sp_draft is None:
            self.finish_sp_draft()
            return
        card_idx = self.bots[player.player_id].pick_card(
            list(self.sp_draft.cards),
            set(self.sp_taken),
        )
        if card_idx is None:
            self.finish_sp_draft()
        else:
            self.pick_sp_card(player.player_id, card_idx)

    def _auto_disconnected(self) -> None:
        for player in self.alive_players():
            if not self._bot_controlled(player):
                continue
            if self.phase is MatchPhase.INFO_CHECK and not player.info_ready:
                self.confirm_info(player.player_id)
            elif self.phase is MatchPhase.BAND_DRAFT:
                current = self._current_band_player()
                if current is player:
                    self._auto_band(player)
            elif self.phase is MatchPhase.SP_DRAFT:
                current = self._sp_turn_player()
                if current is player:
                    self._auto_sp(player)
            elif self.phase is MatchPhase.PREP and not player.ready:
                self.set_ready(player.player_id)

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
        self.draw_disabled_bonds()
        for player in self.players:
            player.info_ready = player.is_bot or player.ai_takeover or not player.connected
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
        if self._bot_controlled(player):
            self._auto_band(player)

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
        is_boss = round_number in {self.boss_round, self.hidden_round}
        self.boss_round_active = is_boss
        if is_boss:
            self.phase = (
                MatchPhase.HIDDEN_CORE
                if round_number == self.hidden_round and round_number != self.boss_round
                else MatchPhase.FINAL_ASSAULT
            )
            self.hidden_reached = round_number == self.hidden_round
            boss_id = (
                self._setup.hidden_boss_id
                if round_number == self.hidden_round
                else self._setup.boss_id
            )
            self.boss_max = int(boss_max_hp(self.data, self.mode_id, boss_id or ""))
            self.boss_hp = self.boss_max
            self.boss_pairs = pair_players(
                [player.player_id for player in self.alive_players()],
                seed=self.seed,
            )
            self.boss_overtime = False
            from ..simulator.enemy_generator import build_generated_wave

            self.wave_template_id = build_generated_wave(
                self.data,
                self._setup,
                round_number,
            ).template_id
        for player in self.alive_players():
            player.ready = False
            player.status = "acting"
            player.rounds_survived = max(player.rounds_survived, round_number - 1)
            player.band_refresh_grants = 0
            player.band_pending_grants = 0
            player.band_bought_round = 0
            self.commands.begin_prep(player.command, round_number)
            hooks = self._band_hooks(player)
            income = self.economy.income(round_number)
            if hooks is not None:
                income_result = hooks.income(
                    round_number=round_number,
                    base_income=income,
                    funds=player.funds,
                )
                income = income_result.income
                for key in income_result.applied:
                    player.effects.append(f"band:{key}")
            self.economy.start_round(
                player,
                round_number,
                self.pool,
                self._shop_rng,
                income_override=income,
            )
            self.items.grow_held_values(player, self._inventory(player))
            if player.item_round_coins:
                self.add_funds(player.player_id, player.item_round_coins)
            if hooks is not None:
                self._apply_band_grants(
                    player,
                    hooks.round_start_grants(round_number, shop_level=player.shop.level),
                )
                self._apply_band_layers(
                    player,
                    hooks.round_start_layers(
                        round_number,
                        active_bonds={
                            bond_id: state.active
                            for bond_id, state in self.bond_state(player.player_id).items()
                        },
                    ),
                )
            self._settle_bond_layers(player)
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
        if self._bot_controlled(player):
            self._auto_sp(player)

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
                self.add_item(player.player_id, item_id)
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
                        self.add_item(player.player_id, item_id)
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
            player.ready = player.is_bot or player.ai_takeover or not player.connected
            player.status = "ready" if player.ready else "acting"
            self.commands.begin_prep(player.command, self.round)
        for player in self.alive_players():
            hooks = self._band_hooks(player)
            if hooks is not None:
                self._apply_band_grants(player, hooks.prep_start_grants(self.round))
            self._settle_bond_layers(player)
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
        for player in self.alive_players():
            hooks = self._band_hooks(player)
            if hooks is not None:
                self._apply_band_layers(
                    player,
                    hooks.prep_end_layers(self._inventory(player), self._shop_rng),
                )
        for player in self.alive_players():
            for bond_id, layers in self.items.prep_end_layers(
                player,
                self._inventory(player),
            ):
                self.add_bond_layers(
                    player.player_id,
                    bond_id,
                    layers,
                    require_active=True,
                )
            self._apply_deput_layers(player)
            self._settle_bond_layers(player)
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
        boss_phase = self.boss_round_active and self.phase in {
            MatchPhase.COMBAT,
            MatchPhase.FINAL_ASSAULT,
            MatchPhase.HIDDEN_CORE,
        }
        for player in self.alive_players():
            result = by_player.get(player.player_id, CombatResult(player.player_id))
            player.leaks = max(0, result.leaks)
            player.damage_dealt = max(0.0, result.damage_dealt)
            player.perfect = result.perfect
        if boss_phase:
            damage = 0.0
            for player in self.alive_players():
                boss_result = by_player.get(player.player_id)
                if boss_result is not None:
                    damage += max(0.0, boss_result.damage_dealt)
            self.boss_hp = max(0.0, self.boss_hp - damage)
            if self.boss_hp > 0:
                self.boss_overtime = True
            else:
                self.hidden_cleared = self.hidden_reached
        self.enter_settle()

    def resolve_boss_damage(self, player_id: str, amount: float) -> float:
        if not self.boss_round_active:
            return 0.0
        applied = min(max(0.0, amount), self.boss_hp)
        self.boss_hp -= applied
        player = self.player(player_id)
        player.damage_dealt += applied
        if self.boss_hp <= 0:
            self.hidden_cleared = self.hidden_reached
        return applied

    def resolve_multiplayer_round(self, round_result: Any) -> None:
        if self.phase not in {
            MatchPhase.COMBAT,
            MatchPhase.FINAL_ASSAULT,
            MatchPhase.HIDDEN_CORE,
        }:
            return
        fields = getattr(round_result, "fields", {})
        for player in self.alive_players():
            field = fields.get(player.player_id)
            if field is None:
                continue
            player.leaks = sum(field.leaks.values())
            player.damage_dealt = float(
                getattr(field.result, "damage_by_type", {}).get("phys", 0.0)
            ) + float(getattr(field.result, "damage_by_type", {}).get("arts", 0.0))
            player.perfect = player.leaks == 0
        if self.boss_round_active:
            damage = sum(
                float(getattr(field.result, "boss_damage", 0.0)) for field in fields.values()
            )
            self.boss_hp = max(0.0, self.boss_hp - damage)
            if self.boss_hp > 0:
                self.boss_overtime = True
            else:
                self.hidden_cleared = self.hidden_reached
            self.enter_settle()
            return
        leakers = tuple(getattr(round_result, "leakers", ()))
        helpers = tuple(getattr(round_result, "perfect_players", ()))
        if leakers and helpers and self.phase is MatchPhase.COMBAT:
            from ..simulator.unite import plan_unite

            self.phase = MatchPhase.UNITE
            self.unite_plan = {
                "leakers": list(leakers),
                "helpers": list(helpers),
            }
            self.unite_plan_object = plan_unite(round_result)
            return
        self.enter_settle()

    def resolve_unite(self, unite_result: Any) -> None:
        if self.phase is not MatchPhase.UNITE:
            return
        for player_id, loss in getattr(unite_result, "losses", {}).items():
            player = self.player(player_id)
            player.lp = max(0, player.lp - min(10, max(0, int(loss))))
            player.leaks = 0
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
                player.eliminated_round = self.round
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
        if self.round == self.boss_round:
            hidden = self.data.config.get("hiddenCore") or {}
            minimum = int(hidden.get("minTeamLpExclusive") or 1)
            can_hidden = (
                self.boss_hp <= 0 and self.hidden_round > self.boss_round and self.team_lp > minimum
            )
            if can_hidden:
                self.start_round(self.hidden_round)
            else:
                self.finish()
            return
        if self.round == self.hidden_round:
            self.finish()
            return
        if self.round >= self.last_round:
            self.finish()
            return
        self.start_round(self.round + 1)

    def finish(self) -> None:
        self.phase = MatchPhase.RESULT
        self.deadline = 0.0
        self.record_event(
            "result",
            round=self.round,
            teamLp=self.team_lp,
            bossHp=self.boss_hp,
        )
        self.match_result = build_match_result(self.data, self)
        self.result = list(self.match_result.get("players") or [])
        for player in self.players:
            player.status = "done" if player.alive else "dead"

    # ------------------------------------------------------------------ timers
    def tick(self, seconds: float) -> None:
        if self.paused or self.phase in {MatchPhase.RESULT, MatchPhase.LOBBY}:
            return
        self.now += max(0.0, seconds)
        self.replay.record(self)
        self.replay_frames = self.replay.frames
        self._auto_disconnected()
        if (
            self.boss_overtime
            and self.phase in {MatchPhase.FINAL_ASSAULT, MatchPhase.HIDDEN_CORE}
            and self.boss_hp > 0
        ):
            self.boss_hp = max(0.0, self.boss_hp - max(0.0, seconds))
            if self.boss_hp <= 0:
                self.hidden_cleared = self.hidden_reached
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
        result = self.commands.use(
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
        if result.get("ok"):
            self._apply_command_grants(player, effect_id, target)
        return result

    @staticmethod
    def _command_params(buff: dict[str, Any]) -> dict[str, Any]:
        params: dict[str, Any] = {}
        bb = buff.get("bb")
        if isinstance(bb, dict):
            params.update(bb)
        bb_str = buff.get("bbStr")
        if isinstance(bb_str, dict):
            params.update(bb_str)
        return params

    def _apply_command_grants(
        self,
        player: MatchPlayer,
        effect_id: str,
        target: dict[str, Any] | None = None,
    ) -> None:
        row = self.commands.by_effect.get(effect_id) or {}
        for buff in row.get("buffs") or []:
            if not isinstance(buff, dict):
                continue
            key = str(buff.get("key") or "")
            params = self._command_params(buff)
            if key == "skill_gain_bond_char":
                bond = str(params.get("bond") or "")
                if not bond:
                    continue
                count = max(1, int(params.get("count") or 1))
                for _ in range(min(10, count)):
                    chess_id = self._roll_bond_chess(bond, player.shop.level)
                    if chess_id is None:
                        break
                    self.add_chess(player.player_id, chess_id)
            elif key == "skill_refresh_shop_bond_char":
                self._command_refresh_bond(player, params)
            elif key == "skill_remove_gain_bond_char":
                self._command_remove_gain_bond(player, params, target or {})
            elif key == "skill_next_equip_buy_discount":
                amount = max(0, int(params.get("count") or 0))
                times = max(1, int(params.get("times") or 1))
                if amount > 0:
                    player.equip_discount_amount = amount
                    player.equip_discount_uses = times
            elif key == "skill_gain_all_shop_char":
                self._command_gain_all_shop(player)
            elif key == "skill_refresh_shop_high_tier":
                self._command_refresh_shop_high_tier(player, params)
            elif key == "skill_gain_gold_cd_by_gold":
                self._command_gain_gold(player, effect_id)
            elif key == "skill_sell_char_bond_layer":
                self._command_sell_bond_layer(player, target or {})

    def _command_gain_gold(self, player: MatchPlayer, effect_id: str) -> None:
        """私募基金: roll the configured funds; the cooldown equals the payout."""

        hooks = self._band_hooks(player)
        roll = hooks.command_gold(self._shop_rng) if hooks is not None else None
        if roll is None:
            return
        self.add_funds(player.player_id, roll.gold)
        record = player.command.records.get(effect_id)
        if record is not None:
            record.ready_round = self.round + roll.cooldown
        self.record_event(
            "band:command-gold",
            player_id=player.player_id,
            effect_id=effect_id,
            gold=roll.gold,
            cooldown=roll.cooldown,
        )

    def _command_gain_all_shop(self, player: MatchPlayer) -> None:
        """打包速递: move every chess currently offered by the shop into hand."""

        gained = 0
        for index, slot in enumerate(player.shop.slots):
            if slot is None or slot.kind != "chess" or slot.sold:
                continue
            if not self.add_chess(player.player_id, slot.item_id):
                continue
            player.shop.slots[index] = None
            gained += 1
        if gained:
            self.record_event(
                "band:skill-gain-all-shop",
                player_id=player.player_id,
                chess=gained,
            )

    def _command_refresh_shop_high_tier(
        self,
        player: MatchPlayer,
        params: dict[str, Any],
    ) -> None:
        """人才锁定: refresh and guarantee chess one tier above the shop level."""

        result = self.refresh_shop(player.player_id)
        if not result.get("ok"):
            return
        count = max(1, int(params.get("count") or 1))
        tier = min(6, max(1, player.shop.level) + max(0, int(params.get("lv_up") or 0)))
        replaced = self._ensure_shop_tier(player, tier, count)
        self.record_event(
            "band:skill-refresh-high-tier",
            player_id=player.player_id,
            tier=tier,
            replaced=replaced,
        )

    def _ensure_shop_tier(self, player: MatchPlayer, tier: int, need: int) -> int:
        """Replace non-frozen shop chess until ``need`` of ``tier`` are present."""

        slots = player.shop.slots

        def slot_tier(slot: ShopSlot | None) -> int:
            if slot is None or slot.kind != "chess":
                return 0
            raw = self.data.chess.get(slot.item_id) or {}
            return int(raw.get("tier") or 1)

        present = sum(1 for slot in slots if slot_tier(slot) == tier)
        missing = max(0, min(10, need) - present)
        if missing <= 0:
            return 0
        candidates = [
            index
            for index, slot in enumerate(slots)
            if slot is not None
            and slot.kind == "chess"
            and not slot.sold
            and not slot.frozen
            and slot_tier(slot) != tier
        ]
        candidates.sort(key=lambda index: (slot_tier(slots[index]), index))
        replaced = 0
        for index in candidates[:missing]:
            chess_id = self.pool.roll(self._shop_rng, tier=tier)
            if chess_id is None:
                break
            slots[index] = ShopSlot(
                "chess",
                str(chess_id),
                self.economy.chess_price(str(chess_id)),
                frozen=bool(slots[index] and slots[index].frozen),
            )
            replaced += 1
        return replaced

    def _command_reduce_cost_on_buy(self, player: MatchPlayer, chess_id: str) -> int:
        """乌萨斯: buying a matching bond chess lowers the current command cost."""

        row = self.commands.by_effect.get(player.command.current_effect_id or "")
        if row is None:
            return 0
        effect_id = str(row.get("effectId") or "")
        record = player.command.records.get(effect_id)
        if record is None:
            return 0
        raw_chess = self.data.chess.get(chess_id) or {}
        bonds = raw_chess.get("bonds") or []
        reduced = 0
        for buff in row.get("buffs") or []:
            if not isinstance(buff, dict):
                continue
            if str(buff.get("key") or "") != "skill_cost_reduce_on_buy_bond":
                continue
            params = self._command_params(buff)
            bond = str(params.get("bond") or "")
            if bond and bond not in bonds:
                continue
            amount = max(0, int(params.get("count") or 0))
            if amount <= 0:
                continue
            before = record.current_cost
            record.current_cost = max(0.0, before - amount)
            reduced += int(before - record.current_cost)
        if reduced:
            self.record_event(
                "band:skill-cost-reduce",
                player_id=player.player_id,
                chess_id=chess_id,
                amount=reduced,
            )
        return reduced

    def _command_sell_bond_layer(
        self,
        player: MatchPlayer,
        target: dict[str, Any],
    ) -> None:
        """三船光平's command: sell one chess and layer every active bond."""

        uid = target.get("uid")
        if not isinstance(uid, int):
            return
        inventory = self._inventory(player)
        piece = inventory.find(uid)
        if piece is None or not piece.is_chess:
            return
        raw = self.data.chess.get(piece.piece_id) or {}
        tier = max(1, min(6, int(raw.get("tier") or 1)))
        active_bonds = [
            bond_id for bond_id, state in self.bond_state(player.player_id).items() if state.active
        ]
        result = self.economy.sell(player, uid, self.pool, inventory)
        if not result.get("ok"):
            return
        player.operators.pop(uid, None)
        if player.roster is not None:
            player.roster.operators.pop(uid, None)
        for bond_id in active_bonds:
            self.add_bond_layers(player.player_id, bond_id, tier, require_active=False)
        self.record_event(
            "band:skill-sell-bond-layer",
            player_id=player.player_id,
            chess_id=piece.piece_id,
            layers=tier,
        )

    def _command_refresh_bond(
        self,
        player: MatchPlayer,
        params: dict[str, Any],
    ) -> None:
        """杜遥夜's command: refresh the shop, guaranteeing bond chess."""

        bond = str(params.get("bond") or "")
        if not bond:
            return
        result = self.refresh_shop(player.player_id)
        if not result.get("ok"):
            return
        replaced = self._ensure_shop_bond(
            player,
            bond,
            max(1, int(params.get("count") or 1)),
        )
        self.record_event(
            "band:skill-refresh-bond",
            player_id=player.player_id,
            bond=bond,
            replaced=replaced,
        )

    def _command_remove_gain_bond(
        self,
        player: MatchPlayer,
        params: dict[str, Any],
        target: dict[str, Any],
    ) -> None:
        """Remove one own or shop chess and swap in a lower-tier bond chess."""

        bond = str(params.get("bond") or "")
        if not bond:
            return
        if int(params.get("in_shop") or 0) == 1:
            slot_index = target.get("slot")
            if not isinstance(slot_index, int) or not (0 <= slot_index < len(player.shop.slots)):
                return
            slot = player.shop.slots[slot_index]
            if slot is None or slot.kind != "chess":
                return
            raw = self.data.chess.get(slot.item_id) or {}
            tier = max(1, min(6, int(raw.get("tier") or 1)))
            chess_id = self._roll_bond_chess(bond, tier)
            if chess_id is None:
                return
            player.shop.slots[slot_index] = ShopSlot(
                "chess",
                chess_id,
                self.economy.chess_price(chess_id),
                frozen=player.shop.frozen,
            )
            self.record_event(
                "band:skill-shop-swap-bond",
                player_id=player.player_id,
                bond=bond,
                removed=slot.item_id,
                chess_id=chess_id,
            )
            return
        uid = target.get("uid")
        if not isinstance(uid, int):
            return
        inventory = self._inventory(player)
        piece = inventory.find(uid)
        if piece is None or not piece.is_chess:
            return
        raw = self.data.chess.get(piece.piece_id) or {}
        tier = max(1, min(6, int(raw.get("tier") or 1)))
        chess_id = self._roll_bond_chess(bond, tier)
        if chess_id is None:
            return
        inventory.remove(uid)
        player.operators.pop(uid, None)
        if player.roster is not None:
            player.roster.operators.pop(uid, None)
        self.add_chess(player.player_id, chess_id)
        self.record_event(
            "band:skill-remove-gain-bond",
            player_id=player.player_id,
            bond=bond,
            removed=piece.piece_id,
            chess_id=chess_id,
        )

    # ------------------------------------------------------------------ economy / inventory
    def _band_hooks(self, player: MatchPlayer) -> BandHooks | None:
        if not player.band_id:
            return None
        hooks = self._band_hook_cache.get(player.band_id)
        if hooks is None:
            hooks = BandHooks(self.data, player.band_id)
            self._band_hook_cache[player.band_id] = hooks
        return hooks

    def _roll_bond_chess(self, bond: str, max_tier: int | None) -> str | None:
        tier = 6 if max_tier is None else max(1, min(6, int(max_tier)))

        def matches(chess_id: str, _entry: dict[str, int]) -> bool:
            raw = self.data.chess.get(chess_id) or {}
            return bond in (raw.get("bonds") or [])

        chosen = self.pool.roll(self._shop_rng, max_tier=tier, filter_fn=matches)
        return str(chosen) if chosen is not None else None

    def _apply_band_grants(self, player: MatchPlayer, grants: list[BandGrant]) -> None:
        for grant in grants:
            if grant.kind == "item":
                for _ in range(min(10, max(0, grant.count))):
                    item_id = grant.item_id or self._roll_band_item(player.shop.level)
                    if item_id:
                        self.add_item(player.player_id, item_id)
                continue
            for _ in range(min(10, max(0, grant.count))):
                if grant.kind == "chess":
                    chess_id = grant.chess_id
                elif grant.kind == "chess_pool":
                    chess_id = self._roll_chess_pool(grant.pool) or ""
                else:
                    chosen = self._roll_bond_chess(grant.bond, grant.max_tier)
                    if chosen is None:
                        break
                    chess_id = chosen
                if chess_id:
                    self.add_chess(player.player_id, chess_id)

    def _roll_chess_pool(self, pool_name: str) -> str | None:
        pools = self.data.choices.get("pools") or {}
        pool = pools.get(pool_name)
        if not isinstance(pool, dict) or pool.get("kind") != "chess":
            return None
        tier = pool.get("tier")
        if not isinstance(tier, int):
            return None
        chosen = self.pool.roll(self._shop_rng, tier=max(1, min(6, tier)))
        return str(chosen) if chosen is not None else None

    def _roll_band_item(self, level: int) -> str | None:
        ids = [
            str(item_id)
            for item_id, raw in self.data.items.items()
            if isinstance(raw, dict)
            and int(raw.get("tier") or 1) <= level
            and not raw.get("shopExcluded")
            and not raw.get("hideInShop")
        ]
        return self.economy.item_pool.pick(self._shop_rng, ids)

    def _apply_band_layers(
        self,
        player: MatchPlayer,
        grants: list[BandLayerGrant],
    ) -> None:
        for grant in grants:
            if grant.layers <= 0:
                continue
            self.add_bond_layers(
                player.player_id,
                grant.bond_id,
                grant.layers,
                require_active=True,
            )

    def _bond_hooks(self, bond_id: str) -> BondHooks:
        hooks = self._bond_hook_cache.get(bond_id)
        if hooks is None:
            hooks = BondHooks(self.data, bond_id)
            self._bond_hook_cache[bond_id] = hooks
        return hooks

    def _settle_bond_layers(self, player: MatchPlayer) -> None:
        """Pay layer milestones once per reached step (远见/奇迹) and latch discounts."""

        for bond_id, state in self.bond_state(player.player_id).items():
            if not state.active:
                continue
            hooks = self._bond_hooks(bond_id)
            step, coins = hooks.layer_coin()
            if step > 0 and coins > 0:
                due = state.layers // step
                paid = player.bond_layer_coins.get(bond_id, 0)
                if due > paid:
                    self.add_funds(player.player_id, (due - paid) * coins)
                    player.bond_layer_coins[bond_id] = due
                    self.record_event(
                        "bond:layer-coin",
                        player_id=player.player_id,
                        bond_id=bond_id,
                        coins=(due - paid) * coins,
                    )
            tiers = hooks.discount_tiers()
            if tiers:
                reached = sum(1 for layer in tiers if state.layers >= layer)
                if reached > player.bond_discount_tier.get(bond_id, 0):
                    player.bond_discount_tier[bond_id] = reached
                    self.record_event(
                        "bond:discount",
                        player_id=player.player_id,
                        bond_id=bond_id,
                        tier=reached,
                    )

    def _apply_deput_layers(self, player: MatchPlayer) -> None:
        state = self.bond_state(player.player_id).get("deputShip")
        if state is None or not state.active:
            return
        layers = self._bond_hooks("deputShip").activated_layers(state.tier)
        if layers <= 0:
            return
        for bond_id, other in self.bond_state(player.player_id).items():
            if other.active:
                self.add_bond_layers(
                    player.player_id,
                    bond_id,
                    layers,
                    require_active=True,
                )

    def _bond_price_discount(self, player: MatchPlayer, chess_id: str) -> int:
        state = self.bond_state(player.player_id).get("visiShip")
        if state is None or not state.active:
            return 0
        tier = player.bond_discount_tier.get("visiShip", 0)
        if tier <= 0:
            return 0
        raw = self.data.chess.get(chess_id) or {}
        if "visiShip" not in (raw.get("bonds") or []):
            return 0
        return tier * self._bond_hooks("visiShip").discount_amount()

    def _after_bond_refresh(self, player: MatchPlayer, *, was_free: bool) -> None:
        state = self.bond_state(player.player_id).get("miraShip")
        if state is None or not state.active:
            return
        hooks = self._bond_hooks("miraShip")
        force_layer = hooks.mira_force_tier_layer()
        if force_layer > 0 and state.layers >= force_layer:
            slot_index = next(
                (
                    index
                    for index, slot in enumerate(player.shop.slots)
                    if slot is not None and slot.kind == "chess" and not slot.sold
                ),
                None,
            )
            if slot_index is not None:
                chess_id = self.pool.roll(self._shop_rng, tier=player.shop.level)
                if chess_id is not None:
                    player.shop.slots[slot_index] = ShopSlot(
                        "chess",
                        str(chess_id),
                        self.economy.chess_price(str(chess_id)),
                        frozen=player.shop.frozen,
                    )
                    self.record_event(
                        "bond:mira:force-tier",
                        player_id=player.player_id,
                        chess_id=str(chess_id),
                    )
        if was_free or player.shop.free_refreshes > 0:
            return
        chance = hooks.mira_free_chance(state.layers)
        if chance > 0 and self._shop_rng.chance(chance):
            player.shop.free_refreshes += 1
            self.record_event(
                "bond:mira:free-refresh",
                player_id=player.player_id,
                chance=chance,
            )

    def _inventory(self, player: MatchPlayer) -> Inventory:
        if player.inventory is None:
            player.inventory = Inventory(
                self.data,
                equipment_size=5 if self.rules.equip_hand else 0,
            )
        return player.inventory

    def add_funds(self, player_id: str, amount: float, *, pending: bool = False) -> float:
        player = self.player(player_id)
        value = float(amount)
        if pending:
            player.pending_funds += value
        else:
            player.funds = max(0.0, player.funds + value)
        return value

    def buy_slot(self, player_id: str, slot: int) -> dict[str, Any]:
        player = self.player(player_id)
        hooks = self._band_hooks(player)
        slot_row = player.shop.slots[slot] if 0 <= slot < len(player.shop.slots) else None
        self._settle_bond_layers(player)
        price: int | None = None
        discounted = False
        if (
            hooks is not None
            and slot_row is not None
            and slot_row.kind == "chess"
            and player.band_bought_round != self.round
        ):
            price = hooks.buy_price(slot_row.item_id, slot_row.price)
            discounted = price is not None
        if slot_row is not None and slot_row.kind == "chess":
            bond_discount = self._bond_price_discount(player, slot_row.item_id)
            if bond_discount > 0:
                base_price = price if price is not None else slot_row.price
                price = max(0, base_price - bond_discount)
        item_discounted = False
        if (
            slot_row is not None
            and slot_row.kind == "item"
            and player.equip_discount_uses > 0
            and player.equip_discount_amount > 0
        ):
            base_price = price if price is not None else slot_row.price
            price = max(0, base_price - player.equip_discount_amount)
            item_discounted = True
        result = self.economy.buy(
            player,
            slot,
            self.pool,
            self._inventory(player),
            price_override=price,
        )
        if result.get("ok") and item_discounted:
            player.equip_discount_uses = max(0, player.equip_discount_uses - 1)
            if player.equip_discount_uses == 0:
                player.equip_discount_amount = 0
            self.record_event(
                "band:equip-buy-discount",
                player_id=player_id,
                item_id=slot_row.item_id if slot_row is not None else "",
                price=int(result.get("price") or 0),
            )
        if (
            result.get("ok")
            and hooks is not None
            and slot_row is not None
            and slot_row.kind == "chess"
        ):
            if discounted:
                player.band_bought_round = self.round
            bonus = hooks.buy_pending_funds(
                slot_row.item_id,
                used_this_round=player.band_pending_grants,
            )
            if bonus > 0:
                self.add_funds(player_id, bonus, pending=True)
                player.band_pending_grants += bonus
            self._apply_buy_bond_equip(player, hooks, slot_row.item_id)
            self._command_reduce_cost_on_buy(player, slot_row.item_id)
        return result

    def _apply_buy_bond_equip(
        self,
        player: MatchPlayer,
        hooks: BandHooks,
        chess_id: str,
    ) -> None:
        """洛洛's every-N bond purchases grant one random shop-tier item."""

        rule = hooks.buy_bond_equip_rule(chess_id)
        if rule is None:
            return
        bond, every, count = rule
        bought = player.band_buy_counts.get(bond, 0) + 1
        player.band_buy_counts[bond] = bought
        if bought % every != 0:
            return
        granted = 0
        for _ in range(min(10, count)):
            item_id = self._roll_band_item(player.shop.level)
            if item_id and self.add_item(player.player_id, item_id):
                granted += 1
        if granted:
            self.record_event(
                "band:buy-bond-equip",
                player_id=player.player_id,
                bond=bond,
                items=granted,
            )

    def refresh_shop(self, player_id: str) -> dict[str, Any]:
        player = self.player(player_id)
        result = self.economy.refresh(player, self.pool, self._shop_rng)
        if result.get("ok"):
            hooks = self._band_hooks(player)
            if hooks is not None:
                grants = hooks.refresh_grants(
                    refreshes_this_round=player.shop.refreshes_round,
                    shop_level=player.shop.level,
                    used_this_round=player.band_refresh_grants,
                )
                self._apply_band_grants(player, grants)
                player.band_refresh_grants += len(grants)
                coins = hooks.refresh_coin(
                    self.round,
                    refreshes_this_round=player.shop.refreshes_round,
                )
                if coins:
                    self.add_funds(player_id, coins)
                    self.record_event("band:refresh-coin", player_id=player_id, coins=coins)
            if player.band_bond_refreshes > 0 and player.band_bond_refresh_bond:
                player.band_bond_refreshes -= 1
                replaced = self._ensure_shop_bond(
                    player,
                    player.band_bond_refresh_bond,
                    player.band_bond_refresh_count,
                )
                self.record_event(
                    "band:bond-refresh",
                    player_id=player_id,
                    bond=player.band_bond_refresh_bond,
                    replaced=replaced,
                )
            self._after_bond_refresh(player, was_free=bool(result.get("free")))
        return result

    def _ensure_shop_bond(self, player: MatchPlayer, bond: str, need: int) -> int:
        """Replace non-matching shop chess until ``need`` of ``bond`` are present."""

        slots = player.shop.slots

        def has_bond(slot: ShopSlot | None) -> bool:
            if slot is None or slot.kind != "chess":
                return False
            raw = self.data.chess.get(slot.item_id) or {}
            return bond in (raw.get("bonds") or [])

        have = sum(1 for slot in slots if has_bond(slot))
        replaced = 0
        for index, slot in enumerate(slots):
            if have >= max(1, need):
                break
            if slot is None or slot.kind != "chess" or has_bond(slot):
                continue
            chess_id = self._roll_bond_chess(bond, player.shop.level)
            if chess_id is None:
                break
            slots[index] = ShopSlot(
                "chess",
                chess_id,
                self.economy.chess_price(chess_id),
                frozen=player.shop.frozen,
            )
            have += 1
            replaced += 1
        return replaced

    def freeze_shop(self, player_id: str) -> bool:
        return self.economy.toggle_freeze(self.player(player_id))

    def level_up_shop(self, player_id: str) -> dict[str, Any]:
        player = self.player(player_id)
        result = self.economy.level_up(player)
        if result.get("ok"):
            hooks = self._band_hooks(player)
            if hooks is not None:
                granted = hooks.shop_up_bond_refresh(player.shop.level)
                if granted is not None:
                    bond, count = granted
                    player.band_bond_refreshes += 1
                    player.band_bond_refresh_bond = bond
                    player.band_bond_refresh_count = count
                    self.record_event(
                        "band:shop-up-bond-refresh",
                        player_id=player_id,
                        level=player.shop.level,
                        bond=bond,
                        count=count,
                    )
        return result

    def sell_piece(self, player_id: str, uid: int) -> dict[str, Any]:
        player = self.player(player_id)
        return self.economy.sell(player, uid, self.pool, self._inventory(player))

    def add_chess(self, player_id: str, chess_id: str) -> bool:
        player = self.player(player_id)
        piece = self._inventory(player).add_chess(chess_id, allow_temp=True)
        if piece is None:
            return False
        if piece.golden:
            self.pool.take(chess_id, 3, overdraw=True)
        else:
            self.pool.take(chess_id, 1, overdraw=True)
        hooks = self._band_hooks(player)
        if hooks is not None:
            needed, discount = hooks.shop_up_discount(chess_id)
            if needed > 0 and discount > 0:
                level = player.shop.level
                count = player.band_gain_counts.get(level, 0) + 1
                player.band_gain_counts[level] = count
                if count == needed:
                    player.shop.upgrade_price = max(0, player.shop.upgrade_price - discount)
                    self.record_event(
                        "band:shop-up-discount",
                        player_id=player_id,
                        level=level,
                        discount=discount,
                    )
        return True

    def add_item(self, player_id: str, item_id: str) -> bool:
        player = self.player(player_id)
        inventory = self._inventory(player)
        piece = inventory.add_item(item_id, allow_temp=True)
        if piece is None:
            return False
        if not piece.piece_id.endswith("_b"):
            self.items.merge(inventory)
        return True

    def equip_item(self, player_id: str, item_uid: int, operator_uid: int) -> dict[str, Any]:
        player = self.player(player_id)
        return self.items.equip(
            player,
            self._inventory(player),
            item_uid,
            operator_uid,
            rng=self._shop_rng,
            pool=self.pool,
            refresh_bond=self._equip_refresh_bond,
        )

    def _equip_refresh_bond(self, player: MatchPlayer, bond: str, need: int) -> None:
        """Free special refresh for ``equip_use_main_bond``."""

        self.economy.roll_shop(player, self.pool, self._shop_rng)
        replaced = self._ensure_shop_bond(player, bond, need)
        self.record_event(
            "item:main-bond-refresh",
            player_id=player.player_id,
            bond=bond,
            replaced=replaced,
        )

    def unequip_item(self, player_id: str, operator_uid: int, item_id: str) -> bool:
        return self.items.unequip(
            self._inventory(self.player(player_id)),
            operator_uid,
            item_id,
        )

    def merge_items(self, player_id: str) -> bool:
        return self.items.merge(self._inventory(self.player(player_id))) is not None

    def draw_disabled_bonds(self) -> dict[str, Any]:
        draw = self.bonds.draw_disabled(
            self._band_rng,
            solo=self.solo,
            difficulty=str(self.mode.get("difficulty") or "NORMAL"),
        )
        self.disabled_bonds = set(draw["drawn"])
        self.bond_groups = [list(group) for group in draw["groups"]]
        banned = set(self.disabled_bonds) | self.bonds.inactive
        self.pool = SharedPool(
            self.data,
            banned=banned,
            coop_multiplier=1 if self.solo else 2,
        )
        return draw

    def pick_bond_group(self, index: int) -> bool:
        if index < 0 or index >= len(self.bond_groups):
            return False
        self.disabled_bonds = set(self.bond_groups[index])
        self.pool = SharedPool(
            self.data,
            banned=self.disabled_bonds | self.bonds.inactive,
            coop_multiplier=1 if self.solo else 2,
        )
        return True

    def bond_state(self, player_id: str) -> dict[str, BondState]:
        player = self.player(player_id)
        return self.bonds.compute(
            self._inventory(player),
            player.bond_layers,
        )

    def add_bond_layers(
        self,
        player_id: str,
        bond_id: str,
        count: int,
        *,
        require_active: bool = False,
    ) -> int:
        player = self.player(player_id)
        state = self.bonds.compute(
            self._inventory(player),
            player.bond_layers,
        ).get(bond_id)
        added = self.bonds.add_layers(
            player.bond_layers,
            bond_id,
            count,
            require_active=require_active,
            active=bool(state and state.active),
        )
        if added:
            self._settle_bond_layers(player)
        return added

    def merge_count(self, player_id: str, chess_id: str) -> int:
        inventory = self._inventory(self.player(player_id))
        from .pool import base_chess_id

        base = base_chess_id(self.data, chess_id)
        return sum(
            1
            for piece in inventory.hand
            if piece is not None
            and piece.is_chess
            and not piece.golden
            and base_chess_id(self.data, piece.piece_id) == base
        )

    def move_to_board(self, player_id: str, uid: int, tile_key: str) -> bool:
        return self._inventory(self.player(player_id)).move_to_board(uid, tile_key)

    def move_to_hand(self, player_id: str, uid: int) -> bool:
        return self._inventory(self.player(player_id)).move_to_hand(uid)

    def recruit_operator(self, player_id: str, chess_id: str) -> int | None:
        player = self.player(player_id)
        if player.roster is None:
            player.roster = Roster(self.data)
        inventory = self._inventory(player)
        piece = inventory.add_chess(chess_id, allow_temp=True)
        operator = player.roster.add(chess_id)
        if piece is not None:
            old_uid = operator.uid
            operator.uid = piece.uid
            player.roster.operators.pop(old_uid, None)
            player.roster.operators[piece.uid] = operator
        player.operators[operator.uid] = chess_id
        return operator.uid

    def select_skill(self, player_id: str, uid: int, skill_id: str) -> bool:
        player = self.player(player_id)
        return bool(player.roster and player.roster.select_skill(uid, skill_id))

    def select_module(self, player_id: str, uid: int, module_id: str) -> bool:
        player = self.player(player_id)
        return bool(player.roster and player.roster.select_module(uid, module_id))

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
