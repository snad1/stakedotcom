"""What the JSON reads say about a blocked lane and its Cloudflare cookie, and that no JSON
read ever carries the Stake login (access token, lockdown token, cookie), not even masked."""

import json
import os
from datetime import datetime

import pytest

import stake as st

from .fakes import SyncSession
from .test_cf_recovery import KASADA_PAGE, _use
from .test_cli_json_documents import COOKIE, LOCKDOWN, TOKEN, _CONFIG

ACCOUNT_SECRETS = (TOKEN, LOCKDOWN, COOKIE, "SECRET9876", "LOCKSECRET",
                   "COOKIESECRET", TOKEN[:8])


# -- block_reason --
@pytest.mark.parametrize("body, reason", [
    (KASADA_PAGE, "kasada"),
    ("proxy key refused", "worker_key"),
    ("<html>Just a moment...</html>", "cloudflare"),
])
def test_a_blocked_bet_names_who_blocked_it(fake_casino, cli_state, monkeypatch, body, reason):
    cli_state()
    _use(monkeypatch, fake_casino, bets=[(403, body, {})])
    assert st.api_place_bet(st.MIN_BET) is None
    assert st._state_snapshot()["block_reason"] == reason


def test_a_failed_cloudflare_reauth_keeps_the_reason(fake_casino, cli_state, monkeypatch):
    cli_state()
    monkeypatch.setattr(st, "api_test_connection",
                        lambda: (_ for _ in ()).throw(ConnectionError("still blocked")))
    assert st._cf_recover() is False
    snap = st._state_snapshot()
    assert (snap["last_error"], snap["block_reason"]) == (
        "Cloudflare re-auth failed -- backing off", "cloudflare")


def test_the_next_good_bet_or_another_error_clears_the_reason(fake_casino, cli_state, run_cli,
                                                             monkeypatch):
    fake_casino.queue("win")
    cli_state(max_bets=1)
    _use(monkeypatch, fake_casino, bets=[(403, KASADA_PAGE, {})])
    run_cli()
    assert st._state_snapshot()["block_reason"] is None

    _use(monkeypatch, fake_casino, bets=[(403, KASADA_PAGE, {})])
    st.api_place_bet(st.MIN_BET)
    fake_casino.queue("timeout")
    monkeypatch.setattr(st, "_http", SyncSession(fake_casino))
    st.api_place_bet(st.MIN_BET)
    assert st.state.last_error == "Request timeout -- retrying..."
    assert st._state_snapshot()["block_reason"] is None


def test_a_lane_never_blocked_has_no_reason(cli_state):
    cli_state()
    assert st._state_snapshot()["block_reason"] is None


# -- cf_expires_at --
@pytest.fixture
def no_cookie(monkeypatch):
    for name, value in (("_cf_cookie_str", ""), ("_cf_user_agent", ""), ("_cf_cookie_at", 0.0)):
        monkeypatch.setattr(st, name, value)


def test_a_solved_cookie_expires_one_ttl_after_it_was_saved(no_cookie, monkeypatch):
    monkeypatch.setattr(st.time, "time", lambda: 1_800_000_000.0)
    st._cf_cookie_str = "cf_clearance=abc"
    st._cf_cache_save()
    expected = datetime.fromtimestamp(1_800_000_000 + st.CF_CACHE_TTL).isoformat(timespec="seconds")
    assert st._state_snapshot()["cf_expires_at"] == expected


def test_a_cached_cookie_keeps_the_time_it_was_solved(no_cookie):
    solved = datetime.now().timestamp() - 600
    with open(st._cf_cache_path(), "w") as f:
        json.dump({"cookie_str": "cf_clearance=abc", "user_agent": "ua", "timestamp": solved}, f)
    assert st._cf_cache_load()
    assert st._cf_expires_at() == datetime.fromtimestamp(
        solved + st.CF_CACHE_TTL).isoformat(timespec="seconds")


def test_no_cookie_or_a_new_ip_without_one_has_no_expiry(no_cookie, monkeypatch):
    assert st._cf_expires_at() is None
    st._cf_cookie_str, st._cf_cookie_at = "cf_clearance=abc", 1_800_000_000.0
    monkeypatch.setattr(st.state, "proxy", "http://10.0.0.7:3128")
    st._cf_switch_ip()
    assert st._cf_expires_at() is None


def test_status_json_carries_both_fields(cli_state, capsys):
    cli_state()
    st._save_state_file()
    st.cmd_status(as_json=True)
    state = json.loads(capsys.readouterr().out)["state"]
    assert "block_reason" in state and "cf_expires_at" in state


# -- the login never reaches a JSON read --
@pytest.fixture
def saved_login(monkeypatch):
    with open(st.CONFIG_PATH, "w") as f:
        json.dump(_CONFIG, f)
    os.chmod(st.CONFIG_PATH, 0o600)
    monkeypatch.delenv("STAKE_EVENTS_URL", raising=False)
    monkeypatch.setattr(st, "_recreate_http", lambda: None)


def _no_login_in(text: str) -> None:
    for secret in ACCOUNT_SECRETS:
        assert secret not in text, secret


def test_config_show_names_the_login_by_vault_id_and_label_only(saved_login, capsys):
    st.Vault(st.VAULT_SERVICE).put_account(
        "default", {"access_token": TOKEN, "lockdown_token": LOCKDOWN, "cookie": COOKIE},
        "Main account", primary="access_token")
    st.cmd_config_show(as_json=True)
    out = capsys.readouterr().out
    _no_login_in(out)
    assert json.loads(out)["account"] == {"key_ref": "default", "label": "Main account",
                                          "set": True}


@pytest.mark.parametrize("read", [
    lambda: st._print_json(st._config_schema_data()),
    lambda: st.cmd_config_set(["maxloss=0.02", "lane2.maxwins=3"], dry_run=True, as_json=True),
    lambda: st.cmd_config_set(["access_token=" + TOKEN], dry_run=True, as_json=True),
    lambda: st.cmd_status(as_json=True),
])
def test_no_other_json_read_carries_the_login(saved_login, capsys, read):
    st.load_config()
    st._save_state_file()
    read()
    out = capsys.readouterr().out
    json.loads(out)
    _no_login_in(out)
