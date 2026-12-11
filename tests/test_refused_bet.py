"""A bet Stake answers but refuses stops the lane after a run of refusals, naming the amount
and Stake's reason; a refusal followed by a landed bet, a timeout or a 429 keeps it betting.

Run: APP_ENV=testing .venv-test/bin/python -m pytest stakedotcom/tests -q
"""

import pytest

import stake as st

REASON = f"Stake refused the bet ({st.MIN_BET:.8f} USDT): Amount too small"


@pytest.mark.parametrize("game", ["limbo", "dice"])
def test_a_run_of_refusals_stops_the_lane_with_the_reason(game, fake_casino, cli_state, run_cli):
    fake_casino.queue(*["api_error_small"] * st.REFUSED_STOP, "win")
    s = cli_state(game, max_bets=10)
    run_cli()
    assert not s.running
    assert s.status == f"STOPPED: {REASON}"
    assert s.total_bets == 0
    assert list(fake_casino.script) == ["win"]


def test_a_landed_bet_restarts_the_count(fake_casino, cli_state, run_cli):
    run = ["api_error_small"] * (st.REFUSED_STOP - 1)
    fake_casino.queue(*run, "win", *run, "win")
    s = cli_state(max_bets=2)
    run_cli()
    assert s.status == "STOPPED: Max bets reached: 2"
    assert s.total_bets == 2


def test_timeouts_and_rate_limits_do_not_count(fake_casino, cli_state, run_cli):
    fake_casino.queue(*["timeout", "http_429"] * st.REFUSED_STOP, "win")
    s = cli_state(max_bets=1)
    run_cli()
    assert s.status == "STOPPED: Max bets reached: 1"


def test_a_refused_amount_is_logged(fake_casino, cli_state, run_cli, caplog):
    fake_casino.queue(*["api_error_small"] * st.REFUSED_STOP)
    cli_state(max_bets=10)
    run_cli()
    assert f"Bet API error ({st.MIN_BET:.8f} usdt)" in caplog.text
