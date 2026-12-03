"""Domain buckets for the remaining effect-coverage keys."""

from __future__ import annotations

from collections import Counter
from typing import Any

_DOMAIN_RULES = (
    ("animation", ("anim", "fx", "sound", "show", "born", "trigger")),
    (
        "enemy-ai",
        (
            "enemy",
            "deathrattle",
            "deadspawn",
            "blockmcreep",
            "selfear",
            "polluted",
            "boom",
            "summon",
            "reborn",
            "revive",
        ),
    ),
    ("bond", ("bond", "layer", "power_")),
    ("item", ("item", "equip", "gold")),
    ("band", ("band", "coin", "round", "price", "in_shop", "refresh", "lv_up")),
    (
        "terrain",
        (
            "tile",
            "bridge",
            "occup",
            "cuttree",
            "mire",
            "smog",
            "deep",
            "infection",
            "speedup",
            "duel",
        ),
    ),
    ("element", ("ep_", "element", "burn", "neural", "apoptosis", "erosion", "necrosis")),
    (
        "damage",
        (
            "atk",
            "damage",
            "def",
            "res",
            "penetrat",
            "crit",
            "dodge",
            "block",
            "scale",
            "force",
            "stun",
            "freeze",
            "sleep",
            "fear",
            "slow",
            "cold",
            "levitate",
            "silence",
            "palsy",
            "fragile",
            "weaken",
        ),
    ),
)


_EXPLICIT_DOMAINS = {
    # Equipment layer caps; the generic "layer" rule would put them in bond.
    "layer_max": "item",
    "max_layer": "item",
    "atk_speed_layer_max": "item",
}


def key_domain(key: str) -> str:
    if key in _EXPLICIT_DOMAINS:
        return _EXPLICIT_DOMAINS[key]
    lowered = key.lower()
    for domain, needles in _DOMAIN_RULES:
        if any(needle in lowered for needle in needles):
            return domain
    return "other"


def coverage_domains(report: dict[str, Any]) -> dict[str, dict[str, int]]:
    result: dict[str, Counter[str]] = {}
    for row in report.get("keys") or []:
        if row.get("status") in {"supported", "not_applicable"}:
            continue
        domain = key_domain(str(row.get("key") or ""))
        result.setdefault(domain, Counter())[str(row.get("status"))] += int(row.get("count") or 0)
    return {domain: dict(counter) for domain, counter in sorted(result.items())}
