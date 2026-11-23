"""Sub-profession battle profiles used by the Python core.

The upstream engine has a large behaviour table (server/sim/professions.js).
This module starts with the high-frequency branches that change the generic
attack cycle: target priority, multi-hit, splash, range-AOE, hit-all-blocked
and slow-on-hit.  It is deliberately data-driven and easy to extend.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ProfessionProfile:
    target_priority: str = "progress"
    hit_times: int = 1
    splash_radius: float = 0.0
    splash_ratio: float = 1.0
    range_aoe: bool = False
    hit_all_blocked: bool = False
    slow_duration: float = 0.0
    slow_mult: float = 0.2
    damage_type: str | None = None
    can_hit_fly: bool | None = None


PROFILES: dict[str, ProfessionProfile] = {
    "fastshot": ProfessionProfile(target_priority="fly", can_hit_fly=True),
    "longrange": ProfessionProfile(target_priority="low_def"),
    "splashcaster": ProfessionProfile(splash_radius=1.1),
    "aoesniper": ProfessionProfile(splash_radius=1.1),
    "bombarder": ProfessionProfile(splash_radius=0.9),
    "hammer": ProfessionProfile(splash_radius=1.0, splash_ratio=0.5),
    "blastcaster": ProfessionProfile(range_aoe=True),
    "sword": ProfessionProfile(hit_times=2),
    "swordmaster": ProfessionProfile(hit_times=2),
    "artsfghter": ProfessionProfile(damage_type="arts"),
    "centurion": ProfessionProfile(hit_all_blocked=True),
    "crusher": ProfessionProfile(hit_all_blocked=True),
    "pusher": ProfessionProfile(hit_all_blocked=True),
    "instructor": ProfessionProfile(),
    "lord": ProfessionProfile(can_hit_fly=True),
    "slower": ProfessionProfile(slow_duration=0.8, slow_mult=0.2),
    "mystic": ProfessionProfile(),
    "funnel": ProfessionProfile(),
    "tactician": ProfessionProfile(),
    "charger": ProfessionProfile(),
    "shotprotector": ProfessionProfile(can_hit_fly=True),
    "alchemist": ProfessionProfile(can_hit_fly=True),
    "hookmaster": ProfessionProfile(can_hit_fly=True),
    "agent": ProfessionProfile(can_hit_fly=True),
    "fortress": ProfessionProfile(can_hit_fly=False),
    "protector": ProfessionProfile(can_hit_fly=False),
    "guardian": ProfessionProfile(can_hit_fly=False),
    "primprotector": ProfessionProfile(can_hit_fly=False),
    "unyield": ProfessionProfile(can_hit_fly=False),
    "musha": ProfessionProfile(can_hit_fly=False),
    "reaper": ProfessionProfile(can_hit_fly=False),
}


def profile_for(sub_profession: str | None) -> ProfessionProfile:
    return PROFILES.get(str(sub_profession or ""), ProfessionProfile())
