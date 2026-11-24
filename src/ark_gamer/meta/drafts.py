"""Strategy/card drafts for the deterministic meta simulation.

The card pools and weights follow ``data/choices.json``: the 机变 family is a
weighted draw from the mode schedule, 悬赏决策 uses the official draft groups,
机密商店 and 战术决策 use their own replacement draws.  Unsupported card
effects are recorded on the player instead of being silently dropped.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..data.stronghold_data import StrongholdData
from ..simulator.enemy_generator import Rng


@dataclass(frozen=True)
class SpCard:
    idx: int
    family: str
    kind: str
    card_id: str
    name: str
    tier: int = 1
    data: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class SpDraft:
    family: str
    name: str
    desc: str
    cards: tuple[SpCard, ...]
    event_id: str | None = None


def _schedule(data: StrongholdData, mode_id: str, round_number: int) -> dict[str, Any] | None:
    schedule = (data.choices.get("schedule") or {}).get(mode_id) or {}
    rounds = schedule.get("rounds") or {}
    row = rounds.get(str(round_number))
    return row if isinstance(row, dict) else None


def _weighted(rng: Rng, pairs: list[tuple[Any, float]]) -> Any:
    return rng.weighted(pairs)


def _bounty_kind(round_number: int) -> str:
    if round_number < 8:
        return "initial"
    if round_number < 11:
        return "boss"
    return "hunter"


def bounty_draft_cards(
    data: StrongholdData,
    rng: Rng,
    round_number: int,
    count: int,
) -> list[dict[str, Any]]:
    """Official 悬赏决策 card list for one round (6 by default)."""

    drafts = data.choices.get("bountyDrafts") or {}
    kind = _bounty_kind(round_number)
    spec = drafts.get(kind) or {}
    groups = [group for group in spec.get("groups") or [] if isinstance(group, dict)]
    bounty_by_id = {
        str(card.get("effectId")): card
        for card in (data.choices.get("cards") or {}).get("bounty") or []
        if isinstance(card, dict) and card.get("draft") is True
    }
    if groups:
        pairs = [(group, float(len(group.get("seen") or [1]))) for group in groups]
        group = _weighted(rng, pairs)
        card_ids = [str(card) for card in group.get("cards") or []]
        weights = [float(value) for value in group.get("weights") or []]
        candidates = [
            (bounty_by_id[card_id], weights[index] if index < len(weights) else 1.0)
            for index, card_id in enumerate(card_ids)
            if card_id in bounty_by_id
        ]
        drawn = _draw_weighted_distinct(rng, candidates, count)
        if drawn:
            return drawn
    # Fallback: all draft cards of the kind, uniform.
    fallback = [
        (card, 1.0) for card in bounty_by_id.values() if card.get("draftPool") in (None, kind)
    ]
    return _draw_weighted_distinct(rng, fallback, count)


def _draw_weighted_distinct(
    rng: Rng,
    pairs: list[tuple[Any, float]],
    count: int,
) -> list[Any]:
    pool = list(pairs)
    result: list[Any] = []
    while pool and len(result) < count:
        choice = _weighted(rng, pool)
        result.append(choice)
        pool = [(value, weight) for value, weight in pool if value is not choice]
    return result


def shop_draft_cards(
    data: StrongholdData,
    rng: Rng,
    round_number: int,
    count: int,
) -> list[dict[str, Any]]:
    """Six 机密商店 slots, drawn with replacement (the official R11 split)."""

    spec = data.choices.get("shopDraft") or {}
    items = data.items
    weights = {
        str(item_id): float(weight)
        for item_id, weight in (spec.get("itemWeights") or {}).items()
        if str(item_id) in items
    }
    cards: list[dict[str, Any]] = []
    by_tier: dict[int, list[str]] = {}
    for item_id, raw in items.items():
        if not isinstance(raw, dict):
            continue
        tier = int(raw.get("tier") or 1)
        by_tier.setdefault(tier, []).append(str(item_id))
    for _ in range(max(1, count)):
        if weights:
            item_id = _weighted(rng, list(weights.items()))
        else:
            tiers = list(by_tier)
            tier = rng.pick(tiers) if tiers else 1
            item_id = rng.pick(by_tier.get(tier, []))
        if not item_id:
            continue
        raw = items.get(item_id) or {}
        cards.append(
            {
                "kind": "item",
                "id": item_id,
                "name": str(raw.get("name") or item_id),
                "tier": int(raw.get("tier") or 1),
            }
        )
    return cards


def tactic_draft_cards(
    data: StrongholdData,
    rng: Rng,
    round_number: int,
    count: int,
    *,
    bond_live: set[str] | None = None,
) -> list[dict[str, Any]]:
    """战术决策 cards, with replacement and the official R11 ally weights."""

    cards = [
        card
        for card in (data.choices.get("cards") or {}).get("tactic") or []
        if isinstance(card, dict)
    ]
    spec = data.choices.get("tacticDraft") or {}
    if round_number in {int(value) for value in spec.get("rounds") or []}:
        kinds = {str(value) for value in spec.get("kinds") or []}
        cards = [card for card in cards if str(card.get("kind")) in kinds]
    weights = {
        str(card_id): float(weight) for card_id, weight in (spec.get("weights") or {}).items()
    }
    optional: list[tuple[dict[str, Any], float]] = []
    for card in cards:
        effect_id = str(card.get("effectId") or "")
        target_bonds = _target_bonds(data, effect_id)
        if target_bonds is not None and bond_live is not None and not (target_bonds & bond_live):
            continue
        optional.append((card, weights.get(effect_id, 1.0)))
    result: list[dict[str, Any]] = []
    for _ in range(max(1, count)):
        if not optional:
            break
        card = _weighted(rng, optional)
        result.append(card)
    return result


def _target_bonds(data: StrongholdData, effect_id: str) -> set[str] | None:
    effect = data.effects.get(effect_id) or {}
    buffs = [buff for buff in effect.get("buffs") or [] if isinstance(buff, dict)]
    if not buffs:
        return None
    bonds: set[str] = set()
    for buff in buffs:
        key = str(buff.get("key") or "")
        raw_bb_str = buff.get("bbStr")
        bb_str: dict[str, Any] = raw_bb_str if isinstance(raw_bb_str, dict) else {}
        if key == "single_special_choice_gain_bond_chess":
            bond = bb_str.get("bond")
            if isinstance(bond, str):
                bonds.add(bond)
        elif key == "global_special_choice_bond_addlayer":
            for bond in str(bb_str.get("bond_list") or "").split(","):
                if bond.strip():
                    bonds.add(bond.strip())
        else:
            return None
    return bonds or None


def _supply_cards(
    data: StrongholdData,
    rng: Rng,
    schedule: dict[str, Any],
    count: int,
) -> list[dict[str, Any]]:
    tiers = schedule.get("supplyTiers") or [1, 6]
    lo, hi = int(tiers[0]), int(tiers[-1])
    ids = [
        str(item_id)
        for item_id, raw in data.items.items()
        if isinstance(raw, dict) and lo <= int(raw.get("tier") or 1) <= hi
    ]
    cards: list[dict[str, Any]] = []
    for _ in range(count):
        item_id = rng.pick(ids)
        if item_id is None:
            break
        raw = data.items.get(item_id) or {}
        cards.append(
            {
                "kind": "item",
                "id": item_id,
                "name": str(raw.get("name") or item_id),
                "tier": int(raw.get("tier") or 1),
            }
        )
    return cards


def generate_sp_draft(
    data: StrongholdData,
    rng: Rng,
    mode_id: str,
    round_number: int,
    *,
    solo: bool,
    bond_live: set[str] | None = None,
) -> SpDraft | None:
    schedule = _schedule(data, mode_id, round_number)
    if schedule is None:
        return None
    families = [
        (str(row.get("family") or "supply"), float(row.get("weight") or 1))
        for row in schedule.get("families") or []
        if isinstance(row, dict)
    ]
    family = str(_weighted(rng, families) or "supply") if families else "supply"
    format_info = data.choices.get("format") or {}
    configured = schedule.get("cards")
    if isinstance(configured, int) and configured > 0:
        count = min(6, configured)
    else:
        key = "solo" if solo else "multi"
        count = int((format_info.get(key) or {}).get("cards") or (3 if solo else 6))
    if solo:
        count = min(count, 3)
    if family == "bounty":
        raw_cards = bounty_draft_cards(data, rng, round_number, count)
    elif family == "shop":
        raw_cards = shop_draft_cards(data, rng, round_number, count)
    elif family == "tactic":
        raw_cards = tactic_draft_cards(
            data,
            rng,
            round_number,
            count,
            bond_live=bond_live,
        )
    else:
        raw_cards = _supply_cards(data, rng, schedule, count)
    if not raw_cards and family != "supply":
        family = "supply"
        raw_cards = _supply_cards(data, rng, schedule, count)
    if not raw_cards:
        return None
    cards = tuple(
        SpCard(
            idx=index,
            family=family,
            kind=str(raw.get("kind") or family),
            card_id=str(raw.get("effectId") or raw.get("id") or ""),
            name=str(raw.get("name") or ""),
            tier=int(raw.get("tier") or 1),
            data=dict(raw),
        )
        for index, raw in enumerate(raw_cards)
    )
    family_info = (data.choices.get("families") or {}).get(family) or {}
    events = (schedule.get("events") or {}).get(family) or []
    event_id = str(rng.pick(events)) if events else None
    return SpDraft(
        family=family,
        name=str(family_info.get("name") or family),
        desc=str(family_info.get("desc") or ""),
        cards=cards,
        event_id=event_id,
    )
