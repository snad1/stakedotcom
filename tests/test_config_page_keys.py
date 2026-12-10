"""Game, dice direction, strategy, Delay Martingale threshold and custom rules are set from the
dashboard Config page through --config-set, the same way as every other key."""

import json

import pytest

import stake as st

RULE = [{"cond_type": "sequence", "cond_mode": "first_streak", "cond_trigger": "loss",
         "cond_value": 5, "action": "set_amount", "action_value": 0.0002}]


@pytest.fixture
def saved_config(cli_state):
    s = cli_state()
    s.running = False
    st.save_config()
    return s


def _saved() -> dict:
    with open(st.CONFIG_PATH) as f:
        return json.load(f)


def _schema() -> dict:
    return {k["key"]: k for k in st._config_schema_data()["keys"]}


def test_the_schema_places_the_new_keys_with_labels_and_rule_menus():
    keys = _schema()
    assert next(k for k, v in keys.items() if v["group"] == "Strategy") == "strategy_key"
    assert keys["strategy_key"]["choice_labels"]["7"] == "Rule-Based (7)"
    assert keys["game"]["choice_labels"] == {"limbo": "Limbo", "dice": "Dice"}
    assert keys["game"]["restart"] == "lane" and keys["game"]["lane_overridable"]
    assert keys["dice_condition"]["choices"] == ["above", "below"]
    assert keys["delay_martin_threshold"]["min"] == 1
    rules = keys["custom_rules_text"]
    assert rules["format"] == "rules" and rules["max_length"] == st.RULES_MAX_CHARS
    assert rules["live_reload"]
    actions = {a["key"]: a["value"] for a in rules["rule_options"]["actions"]}
    assert actions["set_amount"] and not actions["reset_amount"] and not actions["stop"]


def test_rule_based_with_a_rule_saves(saved_config):
    assert st.cmd_config_set(["strategy_key=7", f"custom_rules_text={json.dumps(RULE)}"]) == 0
    cfg = _saved()
    assert cfg["strategy_key"] == "7" and cfg["strategy"] == "Rule-Based"
    assert json.loads(cfg["custom_rules_text"])[0]["action"] == "set_amount"
    assert st.state.custom_rules[0].action_value == 0.0002


def test_rules_off_clears_them(saved_config):
    st.cmd_config_set([f"custom_rules_text={json.dumps(RULE)}"])
    assert st.cmd_config_set(["custom_rules_text=off"]) == 0
    assert _saved()["custom_rules_text"] == "" and st.state.custom_rules == []


def test_switching_to_dice_derives_the_target(saved_config):
    st.state.multiplier_target = 2.0
    st.save_config()
    assert st.cmd_config_set(["game=dice", "dice_condition=below"]) == 0
    cfg = _saved()
    assert cfg["game"] == "dice" and cfg["dice_condition"] == "below"
    assert cfg["dice_target"] == st._dice_target_for(2.0, "below")


def test_threshold_saves(saved_config):
    assert st.cmd_config_set(["delay_martin_threshold=3"]) == 0
    assert _saved()["delay_martin_threshold"] == 3


@pytest.mark.parametrize("pair", [
    "game=plinko",
    "strategy_key=9",
    "dice_condition=sideways",
    "delay_martin_threshold=0",
    "custom_rules_text=[1, 2]",
    "custom_rules_text=not a rule",
    "custom_rules_text=" + "x" * (st.RULES_MAX_CHARS + 1),
])
def test_bad_values_are_refused_and_nothing_is_saved(saved_config, pair):
    before = _saved()
    assert st.cmd_config_set([pair]) == 2
    assert _saved() == before


def test_a_lane_takes_its_own_game_with_a_derived_target(saved_config):
    st.state.multiplier_target = 2.0
    st.save_config()
    assert st.cmd_config_set(["lane2.game=dice", "lane2.dice_condition=below"]) == 0
    lane2 = _saved()["lanes"]["items"]["2"]["overrides"]
    assert lane2["game"] == "dice" and lane2["dice_target"] == st._dice_target_for(2.0, "below")
    assert _saved()["game"] == "limbo"


def test_a_preset_takes_its_own_game(saved_config):
    assert st.cmd_config_set(["preset.dice-x.game=dice", "lane1.preset=dice-x"]) == 0
    assert _saved()["presets"]["dice-x"]["game"] == "dice"
