"""A running lane picks up the real Stake balance, so a deposit or withdrawal shows."""

import stake as st


def test_a_deposit_shows_once_the_refresh_interval_has_passed(cli_state, fake_casino):
    s = cli_state()
    fake_casino.balance = 30.0
    assert st._refresh_balance_every(100.0, 100.0 + st.BALANCE_REFRESH_S - 1) == 100.0
    assert s.current_balance == 10.0
    assert st._refresh_balance_every(100.0, 100.0 + st.BALANCE_REFRESH_S) == 100.0 + st.BALANCE_REFRESH_S
    assert (s.current_balance, s.highest_balance) == (30.0, 30.0)


def test_a_withdrawal_lowers_the_balance_and_the_session_low(cli_state, fake_casino):
    s = cli_state()
    fake_casino.balance = 4.0
    st._refresh_balance_every(0.0, st.BALANCE_REFRESH_S)
    assert (s.current_balance, s.lowest_balance) == (4.0, 4.0)


def test_a_failed_read_keeps_the_running_total(cli_state, monkeypatch):
    s = cli_state()
    monkeypatch.setattr(st, "api_get_balances", list)
    st._refresh_balance_every(0.0, st.BALANCE_REFRESH_S)
    assert s.current_balance == 10.0
