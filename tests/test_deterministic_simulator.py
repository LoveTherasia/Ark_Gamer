from __future__ import annotations

import pytest

from ark_gamer.schemas.common import GridPosition
from ark_gamer.schemas.simulation import SimulationOutcome, UnitStats
from ark_gamer.simulator.deterministic import DeterministicBattleSimulator
from ark_gamer.simulator.hooks import HookBus
from ark_gamer.simulator.scenario import (
    SimEnemy,
    SimEnemyAura,
    SimEnemyDeathExplosion,
    SimEnemyDeathSpawn,
    SimEnemyRebirth,
    SimEnemySkill,
    SimEnemyTeleport,
    SimOperator,
    SimRedeployAction,
    SimRetreatAction,
    SimScenario,
    SimShield,
    SimSkill,
    SimSkillAction,
)


def _operator(
    *,
    hp: float = 1000,
    atk: float = 100,
    block: int = 1,
    row: int = 0,
    col: int = 1,
    interval: float = 0.5,
) -> SimOperator:
    return SimOperator(
        operator_id="op",
        name="测试干员",
        hp=hp,
        atk=atk,
        block=block,
        attack_interval=interval,
        position=GridPosition(row=row, col=col),
        range_tiles=[
            GridPosition(row=row, col=col),
            GridPosition(row=row, col=col + 1),
            GridPosition(row=row, col=col + 2),
        ],
    )


def _enemy(**kwargs) -> SimEnemy:
    defaults = {
        "enemy_id": "enemy",
        "hp": 100,
        "atk": 0,
        "speed": 1.0,
        "count": 1,
        "path": [
            GridPosition(row=0, col=3),
            GridPosition(row=0, col=2),
            GridPosition(row=0, col=1),
            GridPosition(row=0, col=0),
        ],
    }
    defaults.update(kwargs)
    return SimEnemy(**defaults)


def test_terrain_path_replans_around_static_wall() -> None:
    from ark_gamer.simulator.deterministic import find_terrain_path

    path = find_terrain_path(0, 0, 0, 3, ["..#.", "...."])
    assert path
    assert path[0].key() == "0,0"
    assert path[-1].key() == "0,3"
    assert all(item.key() != "0,2" for item in path)
    assert len(path) > 4


def test_terrain_path_snaps_an_off_grid_body_to_a_passable_cell() -> None:
    from ark_gamer.simulator.deterministic import find_terrain_path

    path = find_terrain_path(0, 2, 0, 4, ["..#...", "......"])
    assert path
    assert path[-1].key() == "0,4"
    assert all(item.key() != "0,2" for item in path)


def test_terrain_path_returns_empty_when_goal_is_walled_off() -> None:
    from ark_gamer.simulator.deterministic import find_terrain_path

    assert find_terrain_path(0, 0, 0, 4, ["..#..", "..#..", "..#.."]) == []


def test_block_kept_through_stun_freeze_and_unbalance_only() -> None:
    from ark_gamer.simulator.deterministic import _enemy_keeps_block, _make_enemy_state

    enemy = _make_enemy_state(_enemy(), 0.0)
    enemy.stun_until = 1.0
    assert _enemy_keeps_block(enemy, 0.0)
    enemy.freeze_until = 1.0
    assert _enemy_keeps_block(enemy, 0.0)
    enemy.unbalance_until = 1.0
    assert _enemy_keeps_block(enemy, 0.0)
    enemy.sleep_until = 1.0
    assert not _enemy_keeps_block(enemy, 0.0)
    enemy.sleep_until = -1.0
    enemy.fear_until = 1.0
    assert not _enemy_keeps_block(enemy, 0.0)
    enemy.fear_until = -1.0
    enemy.levitate_until = 1.0
    assert not _enemy_keeps_block(enemy, 0.0)
    enemy.levitate_until = -1.0
    enemy.spec.unblockable = True
    assert not _enemy_keeps_block(enemy, 0.0)


def test_enemy_target_priority_is_blocker_then_taunt_then_deploy_order() -> None:
    from ark_gamer.simulator.deterministic import (
        _enemy_target,
        _make_enemy_state,
        _make_operator_state,
    )

    enemy = _make_enemy_state(
        _enemy(hp=1000, atk=10, range_radius=3, apply_way="RANGED"),
        0.0,
    )

    def operator(operator_id: str, col: int, *, aggro: int, taunt: int = 0):
        return _make_operator_state(
            SimOperator(
                operator_id=operator_id,
                name=operator_id,
                hp=1000,
                atk=0,
                block=1,
                attack_interval=1.0,
                position=GridPosition(row=0, col=col),
                range_tiles=[],
                aggro_seq=aggro,
                taunt=taunt,
            )
        )

    blocker = operator("blocker", 2, aggro=0)
    taunt = operator("taunt", 3, aggro=1, taunt=2)
    latest = operator("latest", 4, aggro=9)
    candidates = [latest, taunt, blocker]
    enemy.blocked_by = blocker
    assert _enemy_target(enemy, candidates) is blocker
    enemy.blocked_by = None
    assert _enemy_target(enemy, candidates) is taunt
    taunt.taunt = 0
    assert _enemy_target(enemy, candidates) is latest


def test_block_radius_values_and_scale() -> None:
    from ark_gamer.simulator.deterministic import block_radius

    assert block_radius(False) == pytest.approx(0.7071)
    assert block_radius(True) == pytest.approx(0.8944)
    assert block_radius(False, 1.5) == pytest.approx(0.7071 * 1.5)


def test_block_radius_scale_expands_block_reach() -> None:
    operator = _operator(atk=0, block=1, col=1)
    operator.block_radius_scale = 1.5
    enemy = _enemy(hp=1000, speed=0, path=[GridPosition(row=0, col=2), GridPosition(row=0, col=1)])
    blocked: list[str] = []
    bus = HookBus()
    bus.on(
        "tick",
        lambda event: blocked.append(
            "yes" if event["enemies"] and event["enemies"][0].blocked_by is not None else "no"
        ),
    )
    scenario = SimScenario(
        scenario_id="block-scale",
        life=1,
        max_time_s=0.05,
        operators=[operator],
        enemies=[enemy],
    )
    DeterministicBattleSimulator().simulate_scenario(scenario, hooks=bus)
    assert blocked
    assert blocked[0] == "yes"


def test_elite_target_priority() -> None:
    operator = _operator(atk=100, block=0, col=1)
    operator.target_priority = "elite"
    normal = _enemy(
        hp=1000,
        enemy_id="normal",
        speed=0,
        path=[GridPosition(row=0, col=2), GridPosition(row=0, col=1)],
    )
    elite = _enemy(
        hp=1000,
        enemy_id="elite",
        rank="ELITE",
        speed=0,
        path=[GridPosition(row=0, col=3), GridPosition(row=0, col=2)],
    )
    damaged: list[str] = []
    bus = HookBus()
    bus.on(
        "damaged",
        lambda event: damaged.append(
            getattr(getattr(event.get("target"), "spec", None), "enemy_id", "")
        ),
    )
    scenario = SimScenario(
        scenario_id="elite-priority",
        life=1,
        max_time_s=0.05,
        operators=[operator],
        enemies=[normal, elite],
    )
    DeterministicBattleSimulator().simulate_scenario(scenario, hooks=bus)
    assert damaged
    assert damaged[0] == "elite"


def test_ground_target_priority_skips_flyers() -> None:
    operator = _operator(atk=100, block=0, col=1)
    operator.target_priority = "ground"
    operator.can_hit_fly = True
    flyer = _enemy(
        hp=1000,
        enemy_id="flyer",
        speed=0,
        flying=True,
        path=[GridPosition(row=0, col=2), GridPosition(row=0, col=1)],
    )
    ground = _enemy(
        hp=1000,
        enemy_id="ground",
        speed=0,
        path=[GridPosition(row=0, col=3), GridPosition(row=0, col=2)],
    )
    damaged: list[str] = []
    bus = HookBus()
    bus.on(
        "damaged",
        lambda event: damaged.append(
            getattr(getattr(event.get("target"), "spec", None), "enemy_id", "")
        ),
    )
    scenario = SimScenario(
        scenario_id="ground-priority",
        life=1,
        max_time_s=0.05,
        operators=[operator],
        enemies=[flyer, ground],
    )
    DeterministicBattleSimulator().simulate_scenario(scenario, hooks=bus)
    assert damaged
    assert damaged[0] == "ground"


def test_damage_cap_source_less_and_hp_loss_entries() -> None:
    from ark_gamer.simulator.deterministic import (
        _make_enemy_state,
        apply_hp_loss,
        apply_source_less_damage,
        cap_damage,
    )

    enemy = _make_enemy_state(_enemy(hp=100), 0.0)
    enemy.spec.damage_cap = 30
    assert cap_damage(enemy, 100) == pytest.approx(30)
    assert apply_source_less_damage(enemy, 100, "true") == pytest.approx(30)
    assert enemy.hp == pytest.approx(70)
    assert apply_hp_loss(enemy, 20) == pytest.approx(20)
    assert enemy.hp == pytest.approx(50)
    assert apply_hp_loss(enemy, 100) == pytest.approx(50)
    assert enemy.hp == 0


def test_sp_gain_is_locked_while_active_and_capped() -> None:
    from ark_gamer.simulator.deterministic import _gain_sp, _make_operator_state
    from ark_gamer.simulator.scenario import SimSkill

    spec = _operator(atk=0, interval=100)
    spec.skills = [
        SimSkill(
            skill_id="sp",
            name="sp",
            duration=5,
            sp_cost=10,
            sp_type="INCREASE_WITH_TIME",
            active=True,
        )
    ]
    state = _make_operator_state(spec)
    state.skill_until = 5.0
    state.sp = 5.0
    _gain_sp(state, 3.0, 1.0)
    assert state.sp == pytest.approx(5.0)
    state.skill_until = -1.0
    _gain_sp(state, 20.0, 6.0)
    assert state.sp == pytest.approx(10.0)


def test_skill_trigger_rules_and_manual_cooldown() -> None:
    from ark_gamer.simulator.deterministic import (
        _make_enemy_state,
        _make_operator_state,
        _try_activate_skill,
    )
    from ark_gamer.simulator.scenario import SimSkill

    spec = _operator(atk=0, interval=100)
    spec.skills = [
        SimSkill(
            skill_id="range",
            name="range",
            duration=1,
            sp_cost=0,
            sp_type="INCREASE_WITH_TIME",
            runtime_kind="duration",
            trigger="SKILL_RANGE",
            range_grid=[(0, 2)],
            skill_type="MANUAL",
            active=True,
        )
    ]
    state = _make_operator_state(spec)
    enemy = _make_enemy_state(_enemy(hp=1000, speed=0), 0.0)
    _try_activate_skill(
        state,
        0.0,
        auto=True,
        enemies=[],
        operators=[state],
    )
    assert state.skill_until == -1.0
    _try_activate_skill(
        state,
        0.0,
        auto=True,
        enemies=[enemy],
        operators=[state],
    )
    assert state.skill_until > 0
    assert state.cast_ready_at == pytest.approx(3.0)
    state.skill_until = -1.0
    state.sp = 0.0
    _try_activate_skill(
        state,
        1.0,
        auto=True,
        enemies=[enemy],
        operators=[state],
    )
    assert state.skill_until == -1.0
    _try_activate_skill(
        state,
        3.1,
        auto=True,
        enemies=[enemy],
        operators=[state],
    )
    assert state.skill_until > 0


def test_skill_runtime_kinds_activate() -> None:
    from ark_gamer.simulator.deterministic import (
        _make_operator_state,
        _try_activate_skill,
    )
    from ark_gamer.simulator.scenario import SimSkill

    expected = {
        "duration": {"skill_until": True, "ammo_remaining": 0, "skill_unlimited": False},
        "ammo": {"skill_until": False, "ammo_remaining": 2, "skill_unlimited": False},
        "passive": {"skill_until": False, "ammo_remaining": 0, "skill_unlimited": True},
        "toggle": {"skill_until": False, "ammo_remaining": 0, "skill_unlimited": True},
        "instant": {"skill_until": False, "ammo_remaining": 0, "skill_unlimited": False},
    }
    for kind, flags in expected.items():
        spec = _operator(atk=0, interval=100)
        spec.skills = [
            SimSkill(
                skill_id=kind,
                name=kind,
                duration=1,
                sp_cost=0,
                sp_type="INCREASE_WITH_TIME",
                runtime_kind=kind,
                trigger="SP_FULL",
                ammo=2,
                active=True,
            )
        ]
        state = _make_operator_state(spec)
        _try_activate_skill(state, 0.0, auto=True, enemies=[], operators=[state])
        assert (state.skill_until > 0) is flags["skill_until"], kind
        assert state.ammo_remaining == flags["ammo_remaining"], kind
        assert state.skill_unlimited is flags["skill_unlimited"], kind


def test_channel_holds_movement_until_it_ends() -> None:
    enemy = _enemy(
        hp=1000,
        speed=1.0,
        channel_duration=0.5,
        path=[GridPosition(row=0, col=3), GridPosition(row=0, col=2), GridPosition(row=0, col=1)],
    )
    progress: dict[float, float] = {}
    bus = HookBus()

    def on_tick(event) -> None:
        if event["enemies"]:
            progress[round(event["time"], 3)] = event["enemies"][0].progress

    bus.on("tick", on_tick)
    scenario = SimScenario(
        scenario_id="channel",
        life=5,
        max_time_s=0.7,
        operators=[],
        enemies=[enemy],
    )
    DeterministicBattleSimulator().simulate_scenario(scenario, hooks=bus)
    assert progress[0.4] == pytest.approx(0.0)
    assert progress[0.6] > 0.0


def test_status_catalog_has_minimal_behavior() -> None:
    import random

    from ark_gamer.simulator.deterministic import _apply_status, _make_enemy_state
    from ark_gamer.simulator.kits import OnHitStatus

    fields = {
        "cold": "cold_until",
        "slow": "slow_until",
        "bind": "bind_until",
        "sluggish": "bind_until",
        "silence": "silence_until",
        "disarm": "disarm_until",
        "stealth": "stealth_until",
        "camou": "camou_until",
        "invulnerable": "invulnerable_until",
        "levitate": "levitate_until",
        "groundbind": "groundbind_until",
        "attract": "attract_until",
        "taunt": "taunt_until",
        "weaken": "atk_debuff_until",
        "fragile": "fragile_until",
        "palsy": "palsy_until",
        "tremble": "tremble_until",
    }
    for key, field in fields.items():
        enemy = _make_enemy_state(_enemy(hp=1000, speed=0), 0.0)
        events: set[str] = set()
        _apply_status(
            enemy,
            OnHitStatus(key=key, duration=1.0, value=0.3),
            0.0,
            random.Random(0),
            events,
        )
        assert f"status:{key}" in events, key
        assert getattr(enemy, field) > 0, (key, field)


def test_status_immunity_and_resistance() -> None:
    import random

    from ark_gamer.simulator.deterministic import (
        _apply_status,
        _enemy_damage_scale,
        _make_enemy_state,
    )
    from ark_gamer.simulator.kits import OnHitStatus

    enemy = _make_enemy_state(_enemy(hp=1000, speed=0), 0.0)
    enemy.spec.status_immunities = ["stun"]
    events: set[str] = set()
    _apply_status(enemy, OnHitStatus(key="stun", duration=1.0), 0.0, random.Random(0), events)
    assert "status:immune:stun" in events
    assert enemy.stun_until == -1.0
    enemy.spec.status_resist = 0.5
    _apply_status(enemy, OnHitStatus(key="freeze", duration=1.0), 0.0, random.Random(0), events)
    assert enemy.freeze_until == pytest.approx(0.5)
    enemy.invulnerable_until = 1.0
    assert _enemy_damage_scale(enemy, 0.0) == 0.0
    enemy.invulnerable_until = -1.0
    enemy.fragile_until = 1.0
    enemy.fragile_scale = 0.5
    assert _enemy_damage_scale(enemy, 0.0) == pytest.approx(1.5)


def test_stealth_enemy_is_only_targeted_by_its_blocker() -> None:
    operator = _operator(atk=100, block=0, col=1)
    stealth = _enemy(
        hp=1000,
        enemy_id="stealth",
        speed=0,
        stealth_duration=10.0,
        path=[GridPosition(row=0, col=2), GridPosition(row=0, col=1)],
    )
    visible = _enemy(
        hp=1000,
        enemy_id="visible",
        speed=0,
        path=[GridPosition(row=0, col=3), GridPosition(row=0, col=2)],
    )
    damaged: list[str] = []
    bus = HookBus()
    bus.on(
        "damaged",
        lambda event: damaged.append(
            getattr(getattr(event.get("target"), "spec", None), "enemy_id", "")
        ),
    )
    scenario = SimScenario(
        scenario_id="stealth",
        life=1,
        max_time_s=0.05,
        operators=[operator],
        enemies=[stealth, visible],
    )
    DeterministicBattleSimulator().simulate_scenario(scenario, hooks=bus)
    assert damaged
    assert damaged[0] == "visible"


def test_enemy_rebirth_switches_form() -> None:
    form1 = _enemy(hp=50, speed=0, path=[GridPosition(row=0, col=2), GridPosition(row=0, col=1)])
    form1.rebirth = SimEnemyRebirth(key="form2", hp_ratio=0.5)
    form2 = _enemy(
        hp=50,
        enemy_id="form2",
        speed=0,
        path=[GridPosition(row=0, col=2), GridPosition(row=0, col=1)],
    )
    scenario = SimScenario(
        scenario_id="rebirth",
        life=5,
        max_time_s=1.0,
        operators=[_operator(atk=100, interval=0.5)],
        enemies=[form1],
        spawn_catalog=[form2],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert "enemy:rebirth:form2" in result.applied_effects
    assert result.kills[0].count == 1


def test_enemy_self_rebirth_reuses_own_spec_once() -> None:
    enemy = _enemy(hp=100, speed=0, path=[GridPosition(row=0, col=2), GridPosition(row=0, col=1)])
    enemy.rebirth = SimEnemyRebirth(key="", hp_ratio=0.5)
    scenario = SimScenario(
        scenario_id="self-rebirth",
        life=5,
        max_time_s=2.0,
        operators=[_operator(atk=100, interval=0.1)],
        enemies=[enemy],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert result.applied_effects.count("enemy:rebirth:enemy") == 1
    assert result.kills[0].count == 1
    assert result.surviving_enemies == 0


def test_enemy_hit_shield_absorbs_one_damage_instance() -> None:
    enemy = _enemy(hp=100, speed=0, path=[GridPosition(row=0, col=2), GridPosition(row=0, col=1)])
    enemy.shields = [SimShield(hits=1, damage_types=["phys", "arts"], group="Shield")]
    amounts: list[float] = []
    bus = HookBus()
    bus.on(
        "damaged",
        lambda event: (
            amounts.append(float(event["amount"]))
            if getattr(getattr(event.get("target"), "spec", None), "enemy_id", "") == "enemy"
            else None
        ),
    )
    scenario = SimScenario(
        scenario_id="hit-shield",
        life=5,
        max_time_s=0.5,
        operators=[_operator(atk=100, interval=0.1)],
        enemies=[enemy],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario, hooks=bus)
    assert "shield:absorb" in result.applied_effects
    assert amounts[:2] == [0.0, 100.0]
    assert result.kills[0].count == 1


def test_enemy_flat_shield_absorbs_amount_before_hp() -> None:
    enemy = _enemy(hp=1000, speed=0, path=[GridPosition(row=0, col=2), GridPosition(row=0, col=1)])
    enemy.shields = [SimShield(amount=150)]
    amounts: list[float] = []
    bus = HookBus()
    bus.on(
        "damaged",
        lambda event: (
            amounts.append(float(event["amount"]))
            if getattr(getattr(event.get("target"), "spec", None), "enemy_id", "") == "enemy"
            else None
        ),
    )
    scenario = SimScenario(
        scenario_id="flat-shield",
        life=5,
        max_time_s=0.35,
        operators=[_operator(atk=100, interval=0.1)],
        enemies=[enemy],
    )
    DeterministicBattleSimulator().simulate_scenario(scenario, hooks=bus)
    assert amounts[:3] == [0.0, 50.0, 100.0]


def test_enemy_death_explosion_damages_operator() -> None:
    enemy = _enemy(hp=10, speed=0, path=[GridPosition(row=0, col=2), GridPosition(row=0, col=1)])
    enemy.death_explosion = SimEnemyDeathExplosion(radius=1, damage=100, damage_type="arts")
    scenario = SimScenario(
        scenario_id="death-explosion",
        life=5,
        max_time_s=0.2,
        operators=[_operator(hp=1000, atk=100, interval=100)],
        enemies=[enemy],
    )
    exploded: list[float] = []
    bus = HookBus()

    def on_damaged(event) -> None:
        source = event.get("source")
        spec = getattr(source, "spec", None)
        if spec is not None and hasattr(spec, "enemy_id") and event["target"].hp < 1000:
            exploded.append(float(event["amount"]))

    bus.on("damaged", on_damaged)
    result = DeterministicBattleSimulator().simulate_scenario(scenario, hooks=bus)
    assert "enemy:death-explosion" in result.applied_effects
    assert exploded
    assert exploded[0] > 0


def test_enemy_death_spawns_children() -> None:
    parent = _enemy(hp=10, speed=0, path=[GridPosition(row=0, col=2), GridPosition(row=0, col=1)])
    parent.death_spawns = [SimEnemyDeathSpawn(key="child", count=2)]
    child = _enemy(
        hp=100,
        enemy_id="child",
        speed=0,
        path=[GridPosition(row=0, col=2), GridPosition(row=0, col=1)],
    )
    scenario = SimScenario(
        scenario_id="death-spawn",
        life=5,
        max_time_s=0.2,
        operators=[_operator(atk=100, interval=100)],
        enemies=[parent],
        spawn_catalog=[child],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert "enemy:death-spawn:child" in result.applied_effects
    assert result.surviving_enemies == 2


def test_enemy_aura_damages_operator_over_time() -> None:
    enemy = _enemy(hp=1000, speed=0, path=[GridPosition(row=0, col=2), GridPosition(row=0, col=1)])
    enemy.aura = SimEnemyAura(radius=1, damage_per_sec=100, interval=0.5)
    scenario = SimScenario(
        scenario_id="enemy-aura",
        life=5,
        max_time_s=1.0,
        operators=[_operator(hp=1000, atk=0, interval=100)],
        enemies=[enemy],
    )
    hp_at_end: list[float] = []
    bus = HookBus()

    def on_tick(event) -> None:
        if event["time"] >= 0.9:
            hp_at_end.append(event["operators"][0].hp)

    bus.on("tick", on_tick)
    result = DeterministicBattleSimulator().simulate_scenario(scenario, hooks=bus)
    assert "enemy:aura" in result.applied_effects
    assert hp_at_end
    assert hp_at_end[0] < 1000


def test_enemy_aura_skips_flying_or_stealth_when_configured() -> None:
    enemy = _enemy(hp=1000, speed=0, path=[GridPosition(row=0, col=2), GridPosition(row=0, col=1)])
    enemy.aura = SimEnemyAura(
        radius=3,
        damage_per_sec=100,
        interval=0.5,
        affects_flying=False,
        affects_stealth=False,
    )
    ground = _operator(hp=1000, atk=0, interval=100, row=0, col=1)
    flyer = _operator(hp=1000, atk=0, interval=100, row=1, col=2)
    flyer.flying = True
    hidden = _operator(hp=1000, atk=0, interval=100, row=0, col=0)
    hidden.stealth = True
    scenario = SimScenario(
        scenario_id="enemy-aura-filter",
        life=5,
        max_time_s=1.0,
        operators=[ground, flyer, hidden],
        enemies=[enemy],
    )
    hp_at_end: list[tuple[float, float, float]] = []
    bus = HookBus()

    def on_tick(event) -> None:
        if event["time"] >= 0.9:
            hp_at_end.append(tuple(op.hp for op in event["operators"]))

    bus.on("tick", on_tick)
    DeterministicBattleSimulator().simulate_scenario(scenario, hooks=bus)
    assert hp_at_end
    ground_hp, flyer_hp, hidden_hp = hp_at_end[-1]
    assert ground_hp < 1000
    assert flyer_hp == 1000
    assert hidden_hp == 1000


def test_enemy_skill_priority_and_end_cooldown() -> None:
    enemy = _enemy(
        hp=10000,
        speed=0,
        range_radius=3,
        apply_way="RANGED",
        path=[GridPosition(row=0, col=2), GridPosition(row=0, col=1)],
    )
    enemy.skills = [
        SimEnemySkill(
            skill_id="low",
            name="low",
            damage=1,
            priority=1,
            duration=1,
            cooldown=100,
        ),
        SimEnemySkill(
            skill_id="high",
            name="high",
            damage=1,
            priority=2,
            duration=1,
            cooldown=100,
        ),
    ]
    scenario = SimScenario(
        scenario_id="enemy-skill-priority",
        life=5,
        max_time_s=0.2,
        operators=[_operator(hp=10000, atk=0, interval=100)],
        enemies=[enemy],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert "enemy-skill:high" in result.applied_effects
    assert "enemy-skill:low" not in result.applied_effects


def test_result_tracks_unit_stats_events_and_boss_damage() -> None:
    boss = _enemy(
        hp=1000,
        enemy_id="boss",
        rank="BOSS",
        speed=0,
        path=[GridPosition(row=0, col=2), GridPosition(row=0, col=1)],
    )
    scenario = SimScenario(
        scenario_id="result-stats",
        life=5,
        max_time_s=0.1,
        operators=[_operator(hp=1000, atk=100, interval=1)],
        enemies=[boss],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    stats = {stats.unit_id: stats for stats in result.unit_stats}
    operator_stats = stats["operator:op"]
    enemy_stats = stats["enemy:boss"]
    assert operator_stats.attacks >= 1
    assert operator_stats.damage > 0
    assert enemy_stats.damage_taken > 0
    assert result.boss_damage > 0
    assert "spawn:enemy" in result.events
    assert result.events.index("spawn:enemy") < result.events.index("damage:phys")


def test_result_tracks_healing_output() -> None:
    healer = _operator(hp=1000, atk=100, block=0, col=1, interval=0.5)
    healer.operator_id = "healer"
    healer.heal_mode = "single"
    ally = _operator(hp=1000, atk=0, block=0, col=2, interval=100)
    ally.operator_id = "ally"
    ally.taunt = 5
    enemy = _enemy(
        hp=10000,
        atk=100,
        range_radius=3,
        apply_way="RANGED",
        speed=0,
        path=[GridPosition(row=0, col=3), GridPosition(row=0, col=2)],
    )
    scenario = SimScenario(
        scenario_id="healing-stats",
        life=5,
        max_time_s=1.0,
        operators=[healer, ally],
        enemies=[enemy],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    stats = {stats.unit_id: stats for stats in result.unit_stats}
    assert stats["operator:healer"].healing > 0
    assert stats["operator:ally"].damage_taken > 0


def test_economy_charges_deploy_cost_and_fails_on_short_dp() -> None:
    first = _operator(hp=1000, atk=0, block=0, col=1)
    first.operator_id = "first"
    first.deploy_cost = 6
    second = _operator(hp=1000, atk=0, block=0, col=2)
    second.operator_id = "second"
    second.deploy_cost = 6
    scenario = SimScenario(
        scenario_id="deploy-cost",
        life=5,
        max_time_s=0.1,
        operators=[first, second],
        economy_enabled=True,
        dp_init=10,
        dp_per_sec=0,
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert result.dp_spent == pytest.approx(6)
    assert result.dp_final == pytest.approx(4)
    assert "deploy:first" in result.events
    assert "deploy:failed:second" in result.events


def test_economy_retreat_and_redeploy() -> None:
    operator = _operator(hp=1000, atk=0, block=0, col=1)
    operator.operator_id = "op"
    operator.deploy_cost = 10
    operator.redeploy_multiplier = 1.2
    enemy = _enemy(hp=10000, speed=0, path=[GridPosition(row=0, col=3), GridPosition(row=0, col=2)])
    scenario = SimScenario(
        scenario_id="retreat-redeploy",
        life=5,
        max_time_s=0.3,
        operators=[operator],
        enemies=[enemy],
        economy_enabled=True,
        dp_init=20,
        dp_per_sec=0,
        retreat_refund_ratio=0.5,
        retreat_actions=[SimRetreatAction(at_s=0.1, operator_id="op")],
        redeploy_actions=[
            SimRedeployAction(
                at_s=0.2,
                operator_id="op",
                position=GridPosition(row=0, col=2),
            )
        ],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert "retreat:op" in result.events
    assert "redeploy:op" in result.events
    assert result.dp_spent == pytest.approx(22)
    assert result.dp_refunded == pytest.approx(5)
    assert result.dp_final == pytest.approx(3)


def test_fear_makes_enemy_move_off_path() -> None:
    operator = _operator(hp=1000, atk=10, block=1, col=1, interval=100)
    operator.skills = [
        SimSkill(
            skill_id="fear",
            name="fear",
            duration=0,
            sp_cost=0,
            init_sp=0,
            sp_type="INCREASE_WITH_TIME",
            runtime_kind="instant",
            fear_duration=0.5,
            active=True,
        )
    ]
    enemy = _enemy(
        hp=1000,
        speed=1.0,
        path=[GridPosition(row=0, col=2), GridPosition(row=0, col=1)],
    )
    scenario = SimScenario(
        scenario_id="fear-move",
        life=5,
        max_time_s=0.5,
        operators=[operator],
        enemies=[enemy],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert "status:fear" in result.applied_effects
    assert "enemy:fear-move" in result.applied_effects


def test_attract_status_records_source_point() -> None:
    import random

    from ark_gamer.simulator.deterministic import _apply_status, _make_enemy_state
    from ark_gamer.simulator.kits import OnHitStatus

    enemy = _make_enemy_state(_enemy(hp=1000, speed=0), 0.0)
    events: set[str] = set()
    _apply_status(
        enemy,
        OnHitStatus(key="attract", duration=1.0),
        0.0,
        random.Random(0),
        events,
    )
    assert "status:attract" in events
    assert enemy.attract_until > 0


def test_enemy_teleport_hides_and_reappears() -> None:
    enemy = _enemy(
        hp=1000,
        speed=0,
        enemy_id="teleporter",
        path=[GridPosition(row=0, col=1), GridPosition(row=0, col=2)],
    )
    enemy.teleports = [
        SimEnemyTeleport(
            at_s=0.1,
            wait_s=0.2,
            to=GridPosition(row=0, col=3),
        )
    ]
    scenario = SimScenario(
        scenario_id="teleport",
        life=5,
        max_time_s=0.4,
        operators=[],
        enemies=[enemy],
    )
    positions: dict[float, tuple[float, float]] = {}
    bus = HookBus()

    def on_tick(event) -> None:
        if event["enemies"]:
            state = event["enemies"][0]
            positions[round(event["time"], 3)] = (state.row, state.col)

    bus.on("tick", on_tick)
    result = DeterministicBattleSimulator().simulate_scenario(scenario, hooks=bus)
    assert "enemy:teleport:teleporter" in result.applied_effects
    assert positions[0.2] == (0.0, 3.0)
    assert positions[0.4] == (0.0, 3.0)


def test_attract_moves_enemy_toward_source() -> None:
    import random

    from ark_gamer.simulator.deterministic import _apply_status
    from ark_gamer.simulator.kits import OnHitStatus

    operator = _operator(hp=1000, atk=0, block=0, col=1, interval=100)
    enemy = _enemy(
        hp=1000,
        speed=1.0,
        path=[GridPosition(row=0, col=3), GridPosition(row=0, col=2)],
    )
    scenario = SimScenario(
        scenario_id="attract-move",
        life=5,
        max_time_s=0.3,
        operators=[operator],
        enemies=[enemy],
    )
    bus = HookBus()

    def on_tick(event) -> None:
        if event["time"] == 0.0 and event["enemies"] and event["operators"]:
            _apply_status(
                event["enemies"][0],
                OnHitStatus(key="attract", duration=1.0),
                0.0,
                random.Random(0),
                set(),
                event["operators"][0],
            )

    bus.on("tick", on_tick)
    result = DeterministicBattleSimulator().simulate_scenario(scenario, hooks=bus)
    assert "enemy:attract-move" in result.applied_effects


def test_stealth_restore_after_block_ends() -> None:
    import random

    from ark_gamer.simulator.deterministic import _apply_status
    from ark_gamer.simulator.kits import OnHitStatus

    operator = _operator(hp=1000, atk=0, block=1, col=1, interval=100)
    operator.block_radius_scale = 1.5
    enemy = _enemy(
        hp=1000,
        speed=0,
        path=[GridPosition(row=0, col=2), GridPosition(row=0, col=1)],
    )
    scenario = SimScenario(
        scenario_id="stealth-restore",
        life=5,
        max_time_s=0.3,
        operators=[operator],
        enemies=[enemy],
    )
    restored: list[float] = []
    bus = HookBus()

    def on_tick(event) -> None:
        if event["time"] == 0.0 and event["enemies"]:
            target = event["enemies"][0]
            _apply_status(
                target,
                OnHitStatus(key="stealth", duration=0.1),
                0.0,
                random.Random(0),
                set(),
            )
            _apply_status(
                target,
                OnHitStatus(key="sleep", duration=0.1),
                0.0,
                random.Random(0),
                set(),
            )
        if event["time"] >= 0.1 and event["enemies"]:
            restored.append(event["enemies"][0].stealth_until)

    bus.on("tick", on_tick)
    DeterministicBattleSimulator().simulate_scenario(scenario, hooks=bus)
    assert restored
    assert restored[-1] > 3.0


def test_operator_arrow_projectile_hits_after_flight() -> None:
    operator = _operator(hp=1000, atk=100, block=0, col=1, interval=100)
    operator.projectile = "arrow"
    enemy = _enemy(
        hp=1000,
        speed=0,
        path=[GridPosition(row=0, col=3), GridPosition(row=0, col=2)],
    )
    scenario = SimScenario(
        scenario_id="arrow-projectile",
        life=5,
        max_time_s=0.3,
        operators=[operator],
        enemies=[enemy],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert "projectile:operator:arrow" in result.applied_effects
    assert "projectile:impact:arrow" in result.applied_effects
    assert result.damage_by_type.get("phys", 0.0) > 0


def test_operator_bolt_projectile_hits_after_flight() -> None:
    operator = _operator(hp=1000, atk=100, block=0, col=1, interval=100)
    operator.projectile = "bolt"
    operator.damage_type = "arts"
    enemy = _enemy(
        hp=1000,
        speed=0,
        path=[GridPosition(row=0, col=3), GridPosition(row=0, col=2)],
    )
    scenario = SimScenario(
        scenario_id="bolt-projectile",
        life=5,
        max_time_s=0.3,
        operators=[operator],
        enemies=[enemy],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert "projectile:impact:bolt" in result.applied_effects
    assert result.damage_by_type.get("arts", 0.0) > 0


def test_operator_boomerang_returns_after_hit() -> None:
    operator = _operator(hp=1000, atk=100, block=0, col=1, interval=100)
    operator.projectile = "boomerang"
    enemy = _enemy(
        hp=1000,
        speed=0,
        path=[GridPosition(row=0, col=3), GridPosition(row=0, col=2)],
    )
    scenario = SimScenario(
        scenario_id="boomerang-projectile",
        life=5,
        max_time_s=1.0,
        operators=[operator],
        enemies=[enemy],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert "projectile:impact:boomerang" in result.applied_effects
    assert "projectile:return" in result.applied_effects


def test_operator_projectile_fizzles_when_target_dies_in_flight() -> None:
    projectile_op = _operator(hp=1000, atk=1, block=0, col=1, interval=100)
    projectile_op.projectile = "arrow"
    finisher = _operator(hp=1000, atk=1000, block=0, row=0, col=2, interval=100)
    finisher.operator_id = "finisher"
    finisher.range_tiles = [GridPosition(row=0, col=3)]
    enemy = _enemy(
        hp=100,
        speed=0,
        path=[GridPosition(row=0, col=3), GridPosition(row=0, col=2)],
    )
    scenario = SimScenario(
        scenario_id="projectile-fizzle",
        life=5,
        max_time_s=0.3,
        operators=[projectile_op, finisher],
        enemies=[enemy],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert "projectile:operator:arrow" in result.applied_effects
    assert "projectile:fizzle" in result.applied_effects


def test_isolated_ally_is_not_healed_by_others() -> None:
    healer = _operator(hp=1000, atk=100, block=0, col=1, interval=0.5)
    healer.operator_id = "healer"
    healer.heal_mode = "single"
    ally = _operator(hp=1000, atk=0, block=0, col=2, interval=100)
    ally.operator_id = "ally"
    ally.taunt = 5
    ally.isolated = True
    enemy = _enemy(
        hp=10000,
        atk=100,
        range_radius=3,
        apply_way="RANGED",
        speed=0,
        path=[GridPosition(row=0, col=3), GridPosition(row=0, col=2)],
    )
    scenario = SimScenario(
        scenario_id="isolated-heal",
        life=5,
        max_time_s=1.0,
        operators=[healer, ally],
        enemies=[enemy],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    stats = {stats.unit_id: stats for stats in result.unit_stats}
    assert stats.get("operator:healer", UnitStats(unit_id="operator:healer")).healing == 0
    assert stats["operator:ally"].damage_taken > 0


def test_camouflage_blocks_normal_attack_but_not_aoe() -> None:
    normal = _operator(hp=1000, atk=100, block=0, col=1, interval=100)
    camou = _enemy(
        hp=1000,
        enemy_id="camou",
        speed=0,
        camou_duration=10,
        path=[GridPosition(row=0, col=2), GridPosition(row=0, col=1)],
    )
    visible = _enemy(
        hp=1000,
        enemy_id="visible",
        speed=0,
        path=[GridPosition(row=0, col=3), GridPosition(row=0, col=2)],
    )
    scenario = SimScenario(
        scenario_id="camou-normal",
        life=5,
        max_time_s=0.05,
        operators=[normal],
        enemies=[camou, visible],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert result.damage_by_type.get("phys", 0.0) > 0
    assert result.unit_stats
    stats = {item.unit_id: item for item in result.unit_stats}
    assert stats.get("enemy:camou", UnitStats(unit_id="enemy:camou")).damage_taken == 0

    aoe = _operator(hp=1000, atk=100, block=0, col=1, interval=100)
    aoe.range_aoe = True
    aoe_scenario = SimScenario(
        scenario_id="camou-aoe",
        life=5,
        max_time_s=0.05,
        operators=[aoe],
        enemies=[camou.model_copy(deep=True), visible.model_copy(deep=True)],
    )
    aoe_result = DeterministicBattleSimulator().simulate_scenario(aoe_scenario)
    aoe_stats = {item.unit_id: item for item in aoe_result.unit_stats}
    assert aoe_stats["enemy:camou"].damage_taken > 0


def test_untargetable_enemy_is_not_selected() -> None:
    enemy = _enemy(
        hp=1000,
        speed=0,
        path=[GridPosition(row=0, col=2), GridPosition(row=0, col=1)],
    )
    enemy.untargetable = True
    scenario = SimScenario(
        scenario_id="untargetable-enemy",
        life=5,
        max_time_s=0.1,
        operators=[_operator(hp=1000, atk=100, block=0, col=1, interval=100)],
        enemies=[enemy],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert result.damage_by_type.get("phys", 0.0) == 0


def test_manual_skill_end_action() -> None:
    operator = _operator(hp=1000, atk=10, block=0, col=1, interval=100)
    operator.skills = [
        SimSkill(
            skill_id="manual",
            name="manual",
            duration=10,
            sp_cost=0,
            init_sp=0,
            sp_type="INCREASE_WITH_TIME",
            runtime_kind="duration",
            skill_type="MANUAL",
            active=True,
        )
    ]
    enemy = _enemy(hp=10000, speed=0, path=[GridPosition(row=0, col=3), GridPosition(row=0, col=2)])
    scenario = SimScenario(
        scenario_id="manual-skill-end",
        life=5,
        max_time_s=0.3,
        operators=[operator],
        enemies=[enemy],
        skill_actions=[SimSkillAction(at_s=0.1, operator_id="op", action="end")],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert "skill_end:manual:op" in result.applied_effects


def test_default_tick_is_one_thirtieth() -> None:
    scenario = SimScenario(scenario_id="tick", life=1)
    assert scenario.tick_s == pytest.approx(1.0 / 30.0)


def test_basic_block_and_kill() -> None:
    scenario = SimScenario(
        scenario_id="basic",
        life=5,
        operators=[_operator(atk=100)],
        enemies=[_enemy(hp=50)],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert result.outcome is SimulationOutcome.WIN
    assert result.hp_lost == 0
    assert result.surviving_enemies == 0
    assert result.kills[0].count == 1
    assert not result.leaks


def test_block_capacity_leaks_extra_enemy() -> None:
    scenario = SimScenario(
        scenario_id="block-one",
        life=5,
        operators=[_operator(atk=0, block=1)],
        enemies=[_enemy(hp=100, count=2, spawn_interval_s=0.2)],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert result.hp_lost >= 1
    assert result.leaks
    assert result.leaks[0].count >= 1


def test_no_operator_all_leak() -> None:
    scenario = SimScenario(
        scenario_id="no-op",
        life=3,
        operators=[],
        enemies=[_enemy(count=2, spawn_interval_s=0.1)],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert result.hp_lost == 2
    assert result.leaks[0].count == 2
    assert result.outcome is SimulationOutcome.PARTIAL


def test_round_life_loss_is_capped_at_ten() -> None:
    scenario = SimScenario(
        scenario_id="life-cap",
        life=28,
        operators=[],
        enemies=[_enemy(count=12, spawn_interval_s=0.05)],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert result.hp_lost == 10
    assert result.leaks[0].count == 12
    assert result.leaks[0].hp_lost == 12
    assert "life:cap" in result.applied_effects
    assert result.outcome is SimulationOutcome.PARTIAL


def test_round_life_loss_cap_covers_a_large_single_leak() -> None:
    scenario = SimScenario(
        scenario_id="life-cap-boss",
        life=28,
        operators=[],
        enemies=[_enemy(leak_damage=15)],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert result.hp_lost == 10
    assert result.leaks[0].hp_lost == 15
    assert "life:cap" in result.applied_effects


def test_dp_accrues_on_each_frame() -> None:
    scenario = SimScenario(
        scenario_id="dp",
        life=5,
        max_time_s=0.5,
        dp_init=5,
        dp_per_sec=1,
        dp_max=99,
        operators=[_operator(atk=0, block=0)],
        enemies=[_enemy(hp=1000, speed=0)],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert result.dp_final == pytest.approx(5 + 16 / 30)


def test_block_weight_consumes_capacity() -> None:
    scenario = SimScenario(
        scenario_id="block-weight",
        life=5,
        operators=[_operator(atk=0, block=1)],
        enemies=[_enemy(hp=100, block_weight=2)],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert result.leaks
    assert result.leaks[0].count == 1


def test_flying_enemy_ignores_block() -> None:
    scenario = SimScenario(
        scenario_id="flying",
        life=3,
        operators=[_operator(atk=0, block=3)],
        enemies=[_enemy(flying=True)],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert result.leaks[0].count == 1
    assert result.hp_lost == 1


def test_ranged_enemy_stops_to_attack_instead_of_walking_through() -> None:
    scenario = SimScenario(
        scenario_id="ranged",
        life=5,
        max_time_s=6,
        operators=[_operator(atk=0, block=0)],
        enemies=[
            _enemy(
                hp=1000,
                atk=10,
                range_radius=3,
                apply_way="RANGED",
                attack_interval=0.5,
                speed=1.0,
            )
        ],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert result.hp_lost == 0
    assert result.surviving_enemies == 1


def test_enemy_attack_windup_delays_the_strike() -> None:
    scenario = SimScenario(
        scenario_id="windup",
        life=5,
        max_time_s=1.5,
        operators=[_operator(hp=10, atk=0, block=0)],
        enemies=[
            _enemy(
                hp=1000,
                atk=100,
                range_radius=3,
                apply_way="RANGED",
                attack_interval=10,
                attack_windup=2.0,
                speed=1.0,
            )
        ],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert not any("operator lost" in warning for warning in result.warnings)
    assert result.surviving_enemies == 1


def test_elemental_damage_uses_element_resistance() -> None:
    operator = _operator(atk=100, interval=100)
    operator.damage_type = "elemental"
    scenario = SimScenario(
        scenario_id="elemental",
        life=5,
        max_time_s=0.1,
        operators=[operator],
        enemies=[_enemy(hp=1000, element_res=50, speed=0)],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert result.damage_by_type["elemental"] == pytest.approx(50.0)


def test_operator_skill_applies_slow_cold_and_levitate_statuses() -> None:
    from ark_gamer.simulator.scenario import SimSkill

    for field, event in (
        ("slow_duration", "status:slow"),
        ("cold_duration", "status:cold"),
        ("levitate_duration", "status:levitate"),
    ):
        operator = _operator(atk=10, interval=0.5)
        operator.skills = [
            SimSkill(
                skill_id=field,
                name=field,
                duration=1.0,
                sp_cost=0,
                active=True,
                stun_prob=1.0,
                **{field: 1.0},
            )
        ]
        scenario = SimScenario(
            scenario_id=field,
            life=5,
            max_time_s=0.5,
            operators=[operator],
            enemies=[_enemy(hp=1000, speed=0)],
        )
        result = DeterministicBattleSimulator().simulate_scenario(scenario)
        assert event in result.applied_effects


def test_charged_skill_uses_multiple_charges() -> None:
    from ark_gamer.simulator.hooks import HookBus
    from ark_gamer.simulator.scenario import SimSkill

    operator = _operator(atk=0, interval=100)
    operator.sp_recovery = 1
    operator.skills = [
        SimSkill(
            skill_id="charged",
            name="charged",
            duration=1.0,
            sp_cost=1,
            init_sp=2,
            max_charges=2,
            sp_type="INCREASE_WITH_TIME",
            skill_type="AUTO",
            active=True,
        )
    ]
    scenario = SimScenario(
        scenario_id="charged",
        life=5,
        max_time_s=1.5,
        operators=[operator],
        enemies=[_enemy(hp=1000, speed=0)],
    )
    bus = HookBus()
    starts: list[float] = []
    bus.on("skill_start", lambda event: starts.append(event["time"]))
    DeterministicBattleSimulator().simulate_scenario(scenario, hooks=bus)
    assert starts[0] == 0.0
    assert len(starts) == 2


def test_on_deploy_skill_casts_once_at_battle_start() -> None:
    from ark_gamer.simulator.hooks import HookBus
    from ark_gamer.simulator.scenario import SimSkill

    operator = _operator(atk=0, interval=100)
    operator.skills = [
        SimSkill(
            skill_id="deploy",
            name="deploy",
            duration=1.0,
            sp_cost=0,
            sp_type="ON_DEPLOY",
            active=True,
        )
    ]
    scenario = SimScenario(
        scenario_id="on-deploy",
        life=5,
        max_time_s=3.0,
        operators=[operator],
        enemies=[_enemy(hp=1000, speed=0)],
    )
    bus = HookBus()
    starts: list[float] = []
    bus.on("skill_start", lambda event: starts.append(event["time"]))
    DeterministicBattleSimulator().simulate_scenario(scenario, hooks=bus)
    assert starts == [0.0]


def test_skill_range_grid_is_used_while_active() -> None:
    from ark_gamer.simulator.scenario import SimSkill

    operator = _operator(atk=100, interval=0.5)
    operator.range_tiles = [GridPosition(row=0, col=1)]
    operator.range_offsets = []
    operator.skills = [
        SimSkill(
            skill_id="range",
            name="range",
            duration=10.0,
            sp_cost=0,
            range_grid=[(0, 2)],
            active=True,
        )
    ]
    scenario = SimScenario(
        scenario_id="skill-range",
        life=5,
        max_time_s=0.1,
        operators=[operator],
        enemies=[_enemy(hp=1000, speed=0)],
    )
    result = DeterministicBattleSimulator().simulate_scenario(scenario)
    assert result.damage_by_type.get("phys", 0) > 0


def test_deterministic_repeat() -> None:
    simulator = DeterministicBattleSimulator()
    scenario = SimScenario(
        scenario_id="same",
        life=5,
        operators=[_operator()],
        enemies=[_enemy(count=3, spawn_interval_s=0.3)],
    )
    first = simulator.simulate_scenario(scenario, seed=7)
    second = simulator.simulate_scenario(scenario, seed=7)
    assert first.model_dump() == second.model_dump()


def test_path_must_be_contiguous() -> None:
    with pytest.raises(ValueError, match="contiguous"):
        SimEnemy(
            enemy_id="bad",
            hp=10,
            path=[GridPosition(row=0, col=0), GridPosition(row=1, col=1)],
        )
