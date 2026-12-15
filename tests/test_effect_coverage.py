from __future__ import annotations

import json
from pathlib import Path

import pytest

from ark_gamer.simulator.effect_coverage import effect_coverage

ROOT = Path(__file__).resolve().parents[1]
ACT3_DATA = ROOT / ".external" / "Stronghold-Protocol" / "data" / "versions" / "act3autochess-v3_1"
BASELINE_DATA = (
    ROOT / ".external" / "Stronghold-Protocol" / "data" / "versions" / "act3autochess-v3_1_1"
)


def _write(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


def _minimal_data(tmp_path: Path) -> Path:
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    for name in ("config", "items", "bonds", "bosses", "waves", "stages", "garrisons", "bands"):
        _write(data_dir / f"{name}.json", {})
    _write(
        data_dir / "chess.json",
        {
            "chess_a": {
                "skills": [
                    {
                        "bb": {
                            "atk": 0.5,
                            "hp_ratio": 0.2,
                            "min_attack_speed": 75,
                            "min_hp_ratio": 0.4,
                            "not_combat": 5,
                            "future_key": 1,
                        }
                    }
                ],
                "talents": [{"bb": {"attack_speed": 10}}],
            }
        },
    )
    _write(
        data_dir / "enemies.json",
        {
            "enemy_a": {
                "talents": {"bb": {"1.atk": 0.2, "3.hp_ratio": 0.1}},
                "skills": [{"bb": {"atk_scale": 1.5, "stun": 2}}],
            }
        },
    )
    _write(data_dir / "effects.json", {})
    _write(data_dir / "tokens.json", {})
    return data_dir


def test_effect_coverage_classifies_known_and_unknown_keys(tmp_path: Path) -> None:
    report = effect_coverage(_minimal_data(tmp_path))
    keys = {row["key"]: row for row in report["keys"]}
    assert keys["atk"]["status"] == "supported"
    assert keys["attack_speed"]["status"] == "supported"
    assert keys["hp_ratio"]["status"] == "partial"
    assert keys["min_attack_speed"]["status"] == "supported"
    assert keys["min_hp_ratio"]["status"] == "partial"
    assert keys["not_combat"]["status"] == "partial"
    assert keys["1.atk"]["status"] == "supported"
    assert report["summary"]["supported_entries"] >= 3
    assert report["summary"]["partial_entries"] >= 1
    assert report["summary"]["unsupported_entries"] >= 1
    assert report["summary"]["source_supported_entries"] >= 3
    assert (
        report["summary"]["source_supported_entries"]
        + report["summary"]["source_partial_entries"]
        + report["summary"]["source_unsupported_entries"]
        + report["summary"]["source_not_applicable_entries"]
        == report["summary"]["entries"]
    )


def test_at_root_is_not_applicable() -> None:
    from ark_gamer.simulator.effect_triage import effect_triage

    assert effect_triage("at_root") == "not_applicable"


def test_conditional_enemy_prefixes_do_not_inherit_supported() -> None:
    from ark_gamer.simulator.effect_coverage import _classify_enemy

    for key in (
        "Passive.atk",
        "Mode_Fuchou_Passive.atk",
        "AttributeStorage.atk",
        "FillWater.dynamic",
        "Refracting.max_hp",
    ):
        assert _classify_enemy(key) == "partial", key
    for key in (
        "defup.def",
        "traitAbility.attack_speed",
        "traitAbility.base_attack_time",
        "atkSpeedDown.attack_speed",
        "Passive.damage_resistance",
        "Passive.fixed_value_damage",
    ):
        assert _classify_enemy(key) == "supported", key
    assert _classify_enemy("Passive.attack@max_target") == "supported"


def test_storage_and_fountain_keys_are_not_applicable() -> None:
    from ark_gamer.simulator.effect_triage import effect_triage

    for key in (
        "AttributeStorage.atk",
        "AttributeStorage.move_speed",
        "FillWater.dynamic",
        "FillWater.projectile_range",
    ):
        assert effect_triage(key) == "not_applicable", key


def test_item_periodic_damage_and_bond_layers_are_supported(tmp_path: Path) -> None:
    data_dir = _minimal_data(tmp_path)
    _write(
        data_dir / "items.json",
        {
            "item_alias": {
                "buffs": [
                    {
                        "key": "env_gbuff_new_with_verify",
                        "bb": {"hp": 0.06, "magic_resist_penetrate": 0.3},
                        "bbStr": {"key": "attr_common_global_buff"},
                    }
                ]
            },
            "item_periodic": {
                "buffs": [
                    {
                        "key": "env_gbuff_new_with_verify",
                        "bb": {"damage": 60},
                        "bbStr": {"key": "periodic_damage"},
                    }
                ]
            },
        },
    )
    _write(
        data_dir / "bonds.json",
        {
            "bond_layers": {
                "bb": {
                    "hp_per_stack": 0.003,
                    "heal_base": 0.16,
                    "heal_per_stack": 0.0012,
                    "damage_res_base": 0.15,
                    "damage_res_per_stack": 0.0008,
                    "ex_damage_scale_per_stack": 0.01,
                },
                "buffs": [],
            }
        },
    )

    report = effect_coverage(data_dir)
    keys = {row["key"]: row for row in report["keys"]}

    # The periodic tick is renamed by effects.equipment_effect before the
    # engine reads it.  ``hp`` and item percentage RES penetration are not read
    # by the item static path, so they must not inherit support from elsewhere.
    assert keys["damage"]["status"] == "supported"
    assert keys["hp"]["status"] == "unsupported"
    assert keys["magic_resist_penetrate"]["status"] == "partial"
    for key in (
        "hp_per_stack",
        "heal_base",
        "heal_per_stack",
        "damage_res_base",
        "damage_res_per_stack",
        "ex_damage_scale_per_stack",
    ):
        assert keys[key]["status"] == "supported", key


def test_no_meaning_and_scope_keys_are_not_applicable(tmp_path: Path) -> None:
    from ark_gamer.simulator.effect_triage import effect_triage

    assert effect_triage("probk") == "not_applicable"
    assert effect_triage("filter_autochess_golden") == "not_applicable"

    data_dir = _minimal_data(tmp_path)
    _write(data_dir / "bonds.json", {"bond_probk": {"bb": {"probk": 0.25}, "buffs": []}})
    _write(
        data_dir / "bands.json",
        {
            "band_filter": {
                "buffs": [
                    {
                        "key": "env_gbuff_new_with_verify",
                        "bb": {"atk": 0.1, "filter_autochess_golden": 1},
                    }
                ]
            }
        },
    )

    report = effect_coverage(data_dir)
    keys = {row["key"]: row for row in report["keys"]}
    assert keys["probk"]["status"] == "not_applicable"
    assert keys["filter_autochess_golden"]["status"] == "not_applicable"


def test_band_value_that_duplicates_a_named_field_is_not_applicable(tmp_path: Path) -> None:
    from ark_gamer.simulator.effect_coverage import _band_key_status

    assert (
        _band_key_status(
            "env_gbuff_new_with_verify",
            "value",
            {"count": 3, "value": 3},
        )
        == "not_applicable"
    )
    # A bare value without a named sibling is left to the generic classifier;
    # ``value`` is not globally supported/not-applicable.
    assert _band_key_status("gain_bond_cnt_shop_up_discount", "value", {"value": 3}) is None

    data_dir = _minimal_data(tmp_path)
    _write(
        data_dir / "bands.json",
        {
            "band_dup": {
                "buffs": [
                    {
                        "key": "env_gbuff_new_with_verify",
                        "bb": {"count": 3, "value": 3},
                    }
                ]
            }
        },
    )
    report = effect_coverage(data_dir)
    keys = {row["key"]: row for row in report["keys"]}
    assert keys["value"]["status"] == "not_applicable"


def test_enemy_gated_namespaces_are_not_reported_as_supported(tmp_path: Path) -> None:
    data_dir = _minimal_data(tmp_path)
    _write(
        data_dir / "enemies.json",
        {
            "enemy_gated": {
                "talents": {
                    "bb": {
                        "M0Shield.damage_resistance": 0.5,
                        "M0Shield.attack_speed": 100,
                        "shield.max_hp": 0.5,
                        "shield.attack_speed": 50,
                        "ColdShield.def": 0.1,
                        "ColdShield.magic_resistance": 5,
                        "periodic_damage.damage": 500,
                        "M0Shield.init_shield_hp_ratio": 0.05,
                        "Shield.block_damage_cnt": 2,
                        # Conditional/stack/phase namespaces flattened by
                        # _enemy_stat_bb; the trigger layer is not modeled.
                        "refracting.magic_resistance": 70,
                        "refracting.attack_speed": -50,
                        "stone.def": 800,
                        "stone.magic_resistance": 30,
                        "def_reduce.def": 0.2,
                        "def_reduce.magic_resistance": 10,
                        "atkup.atk": 0.3,
                        "atkup.atk_scale": 1.2,
                        "enhance.atk": 0.2,
                        "enhance.def": 100,
                        "triggerrage.atk": 0.4,
                        "triggerrage.attack_speed": 20,
                    }
                },
                "skills": [],
            }
        },
    )

    report = effect_coverage(data_dir)
    keys = {row["key"]: row for row in report["keys"]}
    for key in (
        "M0Shield.damage_resistance",
        "M0Shield.attack_speed",
        "shield.max_hp",
        "shield.attack_speed",
        "ColdShield.def",
        "ColdShield.magic_resistance",
        "periodic_damage.damage",
        "refracting.magic_resistance",
        "refracting.attack_speed",
        "stone.def",
        "stone.magic_resistance",
        "atkup.atk_scale",
        "enhance.atk",
        "enhance.def",
        "triggerrage.atk",
        "triggerrage.attack_speed",
    ):
        assert keys[key]["status"] == "partial", key
    # Spawn-time shield keys really are executed.
    assert keys["M0Shield.init_shield_hp_ratio"]["status"] == "supported"
    assert keys["Shield.block_damage_cnt"]["status"] == "supported"
    # ``enemy_conditional_stats`` consumes these namespaced keys directly.
    assert keys["def_reduce.def"]["status"] == "supported"
    assert keys["def_reduce.magic_resistance"]["status"] == "supported"
    # The synthetic record has no HP gate, so bare ``atkup.atk`` stays partial.
    assert keys["atkup.atk"]["status"] == "partial"


def test_presentation_and_duplicate_fields_are_triaged_explicitly(tmp_path: Path) -> None:
    from ark_gamer.simulator.effect_triage import effect_triage

    for key in (
        "audio_trigger_cnt",
        "talent_override_rangeid_flag",
        "fake.b",
        "fake_cost",
        "fake_interval",
        "0.",
        "mitm_s_2[cost].display",
    ):
        assert effect_triage(key) == "not_applicable", key
    for key in ("0.prob1", "0.prob2", "0.cnt", "0.offset_bound"):
        assert effect_triage(key) == "partial", key
    # Guards against a blanket promotion of the most common numeric names.
    assert effect_triage("cost") is None
    assert effect_triage("value") is None

    data_dir = _minimal_data(tmp_path)
    _write(
        data_dir / "bands.json",
        {
            "band_present": {
                "buffs": [
                    {"key": "env_gbuff_new_with_verify", "bb": {"audio_trigger_cnt": 3}},
                    {"key": "env_gbuff_new_with_verify", "bb": {"fake_cost": 11}},
                ]
            }
        },
    )
    report = effect_coverage(data_dir)
    keys = {row["key"]: row for row in report["keys"]}
    assert keys["audio_trigger_cnt"]["status"] == "not_applicable"
    assert keys["fake_cost"]["status"] == "not_applicable"


def test_wp11_display_keys_are_not_applicable(tmp_path: Path) -> None:
    from ark_gamer.simulator.effect_triage import effect_triage

    display_keys = (
        "ShowTrigger.interval",
        "pianst_s_2_fxbound_1",
        "pianst_s_2_fxbound_2",
        "show_max_target",
    )
    for key in display_keys:
        assert effect_triage(key) == "not_applicable", key

    data_dir = _minimal_data(tmp_path)
    _write(
        data_dir / "chess.json",
        {
            "chess_display": {
                "skills": [
                    {
                        "bb": {
                            "pianst_s_2_fxbound_1": 3,
                            "pianst_s_2_fxbound_2": 7,
                            "show_max_target": 3,
                        }
                    }
                ]
            }
        },
    )
    _write(
        data_dir / "enemies.json",
        {
            "enemy_display": {
                "talents": {"bb": {"ShowTrigger.interval": 30}},
                "skills": [],
            }
        },
    )

    report = effect_coverage(data_dir)
    keys = {row["key"]: row for row in report["keys"]}
    for key in display_keys:
        assert keys[key]["status"] == "not_applicable", key


def test_wp11_trigger_and_spawn_keys_are_not_display_only(tmp_path: Path) -> None:
    from ark_gamer.simulator.effect_triage import effect_triage

    mechanics = (
        "skill_max_trigger_time",
        "max_trigger_cnt",
        "attack_trigger_cnt",
        "interval_projectile_trigger",
        "mlyss_s_3[token_melee_trigger].interval",
        "trigger_damage_count",
        "Rush.enemy_mmstck_t[trigger].interval",
        "Rush.enemy_mmstck_t[trigger].trig_cnt",
        "rush.dlancer_t[trigger].interval",
        "rush.dlancer_t[trigger].trig_cnt",
        "RopeTriggerAbility.stun_duration",
        "RopeTriggerAbility.stun_cd",
        "RopeTriggerAbility.aoe_scale",
        "born_hp_ratio",
        "atk_when_born",
        "base_max_atk_when_born",
        "max_atk_when_born_per_stack",
    )
    for key in mechanics:
        assert effect_triage(key) is None, key

    data_dir = _minimal_data(tmp_path)
    _write(
        data_dir / "chess.json",
        {
            "chess_mechanics": {
                "skills": [
                    {
                        "bb": {
                            "skill_max_trigger_time": 2,
                            "max_trigger_cnt": 6,
                            "attack_trigger_cnt": 9,
                            "interval_projectile_trigger": 1.5,
                        }
                    }
                ],
                "talents": [{"bb": {"born_hp_ratio": 0.55}}],
            }
        },
    )
    _write(
        data_dir / "enemies.json",
        {
            "enemy_mechanics": {
                "talents": {
                    "bb": {
                        "Rush.enemy_mmstck_t[trigger].interval": 0.5,
                        "Rush.enemy_mmstck_t[trigger].trig_cnt": 25,
                        "RopeTriggerAbility.stun_duration": 10,
                    }
                },
                "skills": [],
            }
        },
    )

    report = effect_coverage(data_dir)
    keys = {row["key"]: row for row in report["keys"]}
    for key in (
        "skill_max_trigger_time",
        "max_trigger_cnt",
        "attack_trigger_cnt",
        "interval_projectile_trigger",
        "born_hp_ratio",
        "Rush.enemy_mmstck_t[trigger].trig_cnt",
        "RopeTriggerAbility.stun_duration",
    ):
        assert keys[key]["status"] == "unsupported", key
    # A real trigger interval still falls back to the documented partial
    # ``interval`` tail; it must not be swept up with the display fields.
    assert keys["Rush.enemy_mmstck_t[trigger].interval"]["status"] == "partial"


def test_executed_band_and_item_economy_keys_mark_their_fields_supported(
    tmp_path: Path,
) -> None:
    data_dir = _minimal_data(tmp_path)
    _write(
        data_dir / "items.json",
        {
            "item_deploy": {
                "buffs": [
                    {
                        "key": "equip_use_deploy",
                        "bb": {"count": 9},
                    }
                ]
            }
        },
    )
    _write(
        data_dir / "bands.json",
        {
            "band_economy": {
                "buffs": [
                    {"key": "skill_refresh_shop_high_tier", "bb": {"count": 1, "lv_up": 1}},
                    {"key": "skill_cost_grow_per_use", "bb": {"count": 2}},
                    {
                        "key": "skill_cost_reduce_on_buy_bond",
                        "bb": {"count": 1},
                        "bbStr": {"bond": "alpha"},
                    },
                ]
            }
        },
    )

    report = effect_coverage(data_dir)
    keys = {row["key"]: row for row in report["keys"]}
    assert keys["lv_up"]["status"] == "supported"
    assert keys["count"]["status"] == "supported"


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_act3_mode_forms_and_scaling_alias_statuses() -> None:
    report = effect_coverage(ACT3_DATA)
    keys = {row["key"]: row for row in report["keys"]}
    for key in (
        "Mode_Fuchou_Passive.atk",
        "Mode_Fuchou_Passive.max_hp",
        "Mode_Fuchou_Passive.def",
        "Mode_Fuchou_Passive.magic_resistance",
        "Mode_Fuchou_Passive.move_speed",
        "Mode_Fuchou_Passive.base_attack_time",
        "Mode_Shushi_Passive.atk",
        "Mode_Youling_Passive.atk",
    ):
        assert keys[key]["status"] == "supported", key
    # No documented semantics / no engine field.
    assert keys["Mode_Fuchou_Anger.atk"]["status"] == "partial"
    assert keys["Mode_Fuchou_Passive.mass_level"]["status"] == "unsupported"
    # ``attack@aoe_atk_scale`` is consumed as ``splash_ratio``; ``atk_base`` is
    # only executed on the bond source, so the chess.skill occurrence keeps the
    # combined status partial.
    assert keys["attack@aoe_atk_scale"]["status"] == "supported"
    assert keys["atk_base"]["status"] == "partial"
    for key in (
        "Atkup.atk",
        "AtkUp.atk",
        "atkup.hp_ratio",
        "def_reduce.def",
        "def_reduce.magic_resistance",
        "def_reduce.max_stack_cnt",
    ):
        assert keys[key]["status"] == "supported", key
    # Bare ``atkup.atk`` is mixed: the stacking kit never resolves the HP gate.
    assert keys["atkup.atk"]["status"] == "partial"
    # Unread variants stay outside the executed whitelist.
    assert keys["atkup.atk_scale"]["status"] == "partial"
    assert keys["def_reduce.change1_stack_cnt"]["status"] == "partial"


def test_atkup_atk_promotes_only_when_the_hp_gate_resolves() -> None:
    from ark_gamer.simulator.effect_coverage import _enemy_runtime_override

    gated = {
        "stats": {"maxHp": 100},
        "talents": {"bb": {"atkup.atk": 0.5, "atkup.hp_ratio": 0.5}},
    }
    stacking = {
        "stats": {"maxHp": 100},
        "talents": {"bb": {"atkup.atk": 0.07, "atkup.attack_speed": 5, "atkup.max_stack_cnt": 28}},
    }
    assert _enemy_runtime_override(gated, "atkup.atk") == "supported"
    assert _enemy_runtime_override(stacking, "atkup.atk") is None


@pytest.mark.skipif(not BASELINE_DATA.exists(), reason="Stronghold data is not installed")
def test_caledo_burst_ratios_are_partial() -> None:
    report = effect_coverage(BASELINE_DATA)
    keys = {row["key"]: row for row in report["keys"]}
    assert keys["hp_ratio_1"]["status"] == "partial"
    assert keys["hp_ratio_2"]["status"] == "partial"


@pytest.mark.skipif(not BASELINE_DATA.exists(), reason="Stronghold data is not installed")
def test_wp07_wp08_wp09_keys_are_partial() -> None:
    report = effect_coverage(BASELINE_DATA)
    keys = {row["key"]: row for row in report["keys"]}
    for key in (
        "bond_eff_kjerag[storm].base_time",
        "bond_eff_kjerag[storm].interval",
        "bond_eff_kjerag[storm].time_per_stack",
        "ex_bond_char_cnt",
        "atk_speed_layer_max",
        "max_layer",
    ):
        assert keys[key]["status"] == "partial", key
    # WP09 wires ``skill_gain_gold_cd_by_gold`` into the match runtime.
    assert keys["mingold"]["status"] == "supported"
    assert keys["maxgold"]["status"] == "supported"


@pytest.mark.skipif(not BASELINE_DATA.exists(), reason="Stronghold data is not installed")
def test_act3_coverage_does_not_regress() -> None:
    import json

    baseline = json.loads(
        (ROOT / "docs" / "backlog" / "coverage-baseline.json").read_text(encoding="utf-8")
    )
    summary = effect_coverage(BASELINE_DATA)["summary"]
    # The baseline follows the current default data version (V3_1_1).  Exact
    # key/entry counts guard accidental data changes; supported counts keep a
    # bounded allowance for intentional truth-up demotions.
    assert summary["keys"] == baseline["keys"]
    assert summary["entries"] == baseline["entries"]
    assert summary["unsupported_keys"] <= baseline["unsupported_keys"]
    assert summary["unsupported_entries"] <= baseline["unsupported_entries"]
    assert summary["supported_keys"] >= baseline["supported_keys"] - 25
    assert summary["supported_entries"] >= baseline["supported_entries"] - 60


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_act3_effect_coverage_keeps_every_key_visible() -> None:
    report = effect_coverage(ACT3_DATA)
    summary = report["summary"]
    assert summary["keys"] >= 1000
    assert summary["supported_keys"] >= 300
    assert summary["supported_entries"] >= 2200
    assert summary["partial_keys"] + summary["unsupported_keys"] > 0
    assert (
        summary["supported_entries"]
        + summary["partial_entries"]
        + summary["unsupported_entries"]
        + summary["not_applicable_entries"]
        == summary["entries"]
    )
    assert all(
        row["status"] in {"supported", "partial", "unsupported", "not_applicable"}
        for row in report["keys"]
    )
    assert summary["keys"] == len(report["keys"])


def test_numeric_instance_prefixes_and_ep_ratio_variants_alias() -> None:
    from ark_gamer.simulator.effect_coverage import _classify_enemy, _key_names

    # ``<n>.`` is an instance prefix, not part of the stat name; both the full
    # stripped name and the final tail are produced.
    assert "ep_damage_ratio" in _key_names("1.ep_damage_ratio")
    assert "ep_damage_ratio" in _key_names("2.ep_damage_ratio")
    assert "ep_damage_ratio" in _key_names("3.ep_damage_ratio")
    assert "acduml_t_1[high_hp].interval" in _key_names("1.acduml_t_1[high_hp].interval")

    # The two-form ratio variants alias to the generic key for classification
    # but must not inherit runtime support (the form switch is not modelled).
    for key in (
        "4.ep_damage_ratio_passion",
        "4.ep_damage_ratio_depassion",
        "ep_damage_ratio_passion",
        "ep_damage_ratio_depassion",
    ):
        assert "ep_damage_ratio" in _key_names(key), key
        assert _classify_enemy(key) == "partial", key


@pytest.mark.skipif(not ACT3_DATA.exists(), reason="Stronghold data is not installed")
def test_wp05a_element_and_wp12_promotions_and_kept_gaps() -> None:
    report = effect_coverage(ACT3_DATA)
    keys = {row["key"]: row["status"] for row in report["keys"]}

    # Numeric-prefixed element ratios now resolve through the element pipeline.
    for key in ("1.ep_damage_ratio", "2.ep_damage_ratio", "3.ep_damage_ratio"):
        assert keys[key] == "supported", key
    # The passion/depassion form switch has no execution path.
    assert keys["4.ep_damage_ratio_passion"] == "partial"
    assert keys["4.ep_damage_ratio_depassion"] == "partial"

    # PollutedRangedAtk's zone damage is stored by resolve_enemy_skill.
    assert keys["polluted_damage_low"] == "supported"
    assert keys["polluted_damage_high"] == "supported"

    # “萨米的意志”: the parsed threshold/DR pair is executed; only the
    # normal-attack max_cnt is wired, the skill target cap is not.
    assert keys["Madness.damage_resistance"] == "supported"
    assert keys["Madness.enemy_smdeer_mad[attack].max_cnt"] == "supported"
    assert keys["Madness.enemy_smdeer_mad[skill].max_target"] == "partial"
    assert keys["Madness.attack@max_cnt"] == "unsupported"

    # Deliberately unimplemented mechanics stay unsupported with documented
    # reasons in the module comments (weather / aura / ep projectile range).
    for key in (
        "aura.enemy_talent_disabled",
        "OrigAura.sp_recover_ratio",
        "epdamage.attack@projectile_range",
    ):
        assert keys[key] == "unsupported", key
