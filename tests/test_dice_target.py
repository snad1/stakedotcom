"""A Dice lane bets the chance its payout says, however its game and payout were saved.

The dashboard saves one key at a time. A lane set to Dice and to payout 1.2346 in two saves kept
the base dice target (above 50.5, x2.0) and bet 49.5% instead of 80.19%; the target is now
derived again from the payout and direction whenever the config is loaded.

Run: APP_ENV=testing .venv-test/bin/python -m pytest stakedotcom/tests/test_dice_target.py -q
"""

import json

import pytest

import stake as st

BASE = {"currency": "usdt", "game": "limbo", "multiplier_target": 2.0, "dice_target": 50.5,
        "dice_condition": "above", "base_bet": 0.0, "strategy": "Flat Bet", "strategy_key": "1",
        "lanes": {"split": "none", "next_id": 2,
                  "items": {"1": {"name": "Lane 1", "enabled": True, "overrides": {}}}},
        "access_token": "x"}


def _saves(*pairs):
    with open(st.CONFIG_PATH, "w") as f:
        json.dump(BASE, f)
    for pair in pairs:
        assert st.cmd_config_set([pair]) == 0, pair


def _lane_dice_bet(lane=1):
    st.state.lane = lane
    assert st.load_config()
    payload = st.GAMES['dice']['build_payload'](st.state)
    return payload['condition'], payload['target']


@pytest.mark.parametrize("order", [
    ("lane1.game=dice", "lane1.multiplier_target=1.2346"),
    ("lane1.multiplier_target=1.2346", "lane1.game=dice"),
])
def test_a_lane_saved_one_key_at_a_time_bets_its_payout(order):
    _saves(*order)
    assert _lane_dice_bet() == ("above", 19.81)


def test_the_direction_saved_alone_keeps_the_chance():
    _saves("lane1.game=dice", "lane1.multiplier_target=1.2346", "lane1.dice_condition=below")
    assert _lane_dice_bet() == ("below", 80.19)


def test_base_level_saves_still_bet_the_payout():
    _saves("game=dice", "multiplier_target=1.2346")
    assert _lane_dice_bet() == ("above", 19.81)


def test_a_stale_target_is_logged_when_corrected(caplog):
    _saves("lane1.game=dice", "lane1.multiplier_target=1.2346")
    _lane_dice_bet()
    assert "dice target 50.50 did not match payout 1.2346x above (19.81): corrected" in caplog.text


def test_a_limbo_lane_is_left_alone():
    _saves("lane1.multiplier_target=1.23")
    st.state.lane = 1
    assert st.load_config()
    assert st.state.game == "limbo"
    assert st.state.multiplier_target == 1.23
    assert st.state.dice_target == 50.5
