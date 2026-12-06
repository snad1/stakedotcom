"""Vault keys as JSON: --key-list, --key-put, --key-rotate and --key-delete in goated's documents
for the dashboard's Keys page. A Stake login is one `account` entry read from three stdin lines,
only the lockdown token may be empty; no secret is ever printed or logged.

Reference: goated/tests/test_cli_json_keys.py and casino-dashboard/backend/app/api/keys.py KeyOut.
"""

import io
import json
import os
import subprocess
import sys

import pytest

import stake as go

from .test_lane_accounts import FRIEND, MAIN, PROXY, _base, _items, _vault, _write

NEWER = {**FRIEND, "access_token": "stake-friend-token-rotated-55554444",
         "cookie": "session=friend-new; locale=de"}
SECRETS = (*MAIN.values(), *FRIEND.values(), *NEWER.values(), PROXY)
_ROW_KEYS = {"id", "label", "kind", "last4", "owner_user_id", "created_at", "rotated_at",
             "used_by_lanes"}


@pytest.fixture(autouse=True)
def _lane_paths(monkeypatch):
    monkeypatch.setattr(go, "_BASE_STATE_PATH", go.STATE_PATH)
    monkeypatch.setattr(go, "_BASE_PID_PATH", go.PID_PATH)


@pytest.fixture
def env():
    """Lane 2 bets with vault account friend-a; the main login is in the vault."""
    _write(_base(key_ref="default", lanes=_items(**{"1": {}, "2": {"key_ref": "friend-a"}})))
    _vault().put_account("default", MAIN, "Main", primary="access_token")


def _stdin(monkeypatch, *lines):
    monkeypatch.setattr(sys, "stdin", io.StringIO("".join(f"{line}\n" for line in lines)))


def _put_friend(monkeypatch, **kw) -> int:
    _stdin(monkeypatch, *FRIEND.values())
    return go.cmd_key("put", "friend-a", "Friend A", **kw)


def _doc(capsys) -> dict:
    out = capsys.readouterr().out
    assert out.count("\n") == 1, out
    assert not any(secret in out for secret in SECRETS)
    doc = json.loads(out)
    assert doc["v"] == 1
    return doc


def test_the_list_names_each_key_its_kind_owner_and_lanes(env, monkeypatch, capsys):
    assert _put_friend(monkeypatch, owner=42, as_json=True) == 0
    capsys.readouterr()
    assert go.cmd_key("list", as_json=True) == 0
    rows = {row["id"]: row for row in _doc(capsys)["keys"]}
    assert all(set(row) == _ROW_KEYS for row in rows.values())
    assert rows["default"]["used_by_lanes"] == [1]
    assert rows["friend-a"] == {**rows["friend-a"], "label": "Friend A", "kind": "account",
                                "last4": "3210", "owner_user_id": 42, "used_by_lanes": [2],
                                "rotated_at": None}


def test_a_put_and_a_rotate_answer_with_the_key_and_keep_the_owner(env, monkeypatch, capsys):
    assert _put_friend(monkeypatch, owner=42, as_json=True) == 0
    put = _doc(capsys)
    assert (put["key"]["id"], put["key"]["owner_user_id"], put["note"]) == ("friend-a", 42, None)
    _stdin(monkeypatch, *NEWER.values())
    assert go.cmd_key("rotate", "friend-a", as_json=True) == 0
    rotated = _doc(capsys)
    assert rotated["key"]["last4"] == "4444" and rotated["key"]["rotated_at"]
    assert rotated["key"]["owner_user_id"] == 42
    assert rotated["note"] == "Lanes using this key pick up the new one when they restart."
    assert _vault().account("friend-a") == NEWER


def test_a_proxy_and_the_telegram_token_take_one_line(env, monkeypatch, capsys):
    _stdin(monkeypatch, PROXY)
    assert go.cmd_key("put", "friend-px", "Friend proxy", "proxy", as_json=True) == 0
    assert _doc(capsys)["key"]["kind"] == "proxy"
    _stdin(monkeypatch, "123456789:" + "A" * 35)
    assert go.cmd_key("put", "telegram", None, "telegram", as_json=True) == 0
    assert _doc(capsys)["note"] == "Restart the Telegram bot to use the new token."


def test_a_delete_answers_with_the_id(env, monkeypatch, capsys):
    _stdin(monkeypatch, *FRIEND.values())
    assert go.cmd_key("put", "spare", None, as_json=True) == 0
    capsys.readouterr()
    assert go.cmd_key("delete", "spare", as_json=True) == 0
    assert _doc(capsys) == {"v": 1, "deleted": "spare"}


@pytest.mark.parametrize("field", [f for f in go.ACCOUNT_FIELDS
                                   if f not in go.OPTIONAL_ACCOUNT_FIELDS])
def test_an_empty_login_field_is_refused_and_nothing_is_saved(env, monkeypatch, capsys, field):
    _stdin(monkeypatch, *{**FRIEND, field: ""}.values())
    assert go.cmd_key("put", "friend-a", "Friend A", as_json=True) == 2
    assert _doc(capsys)["error"] == {"code": "invalid_secret", "message": f"{field} is missing"}
    assert _vault().info("friend-a") is None


def test_a_login_without_a_lockdown_token_is_saved(env, monkeypatch, capsys):
    _stdin(monkeypatch, *{**FRIEND, "lockdown_token": ""}.values())
    assert go.cmd_key("put", "friend-b", "Friend B", as_json=True) == 0
    assert _doc(capsys)["key"]["kind"] == "account"
    assert _vault().info("friend-b").kind == "account"


@pytest.mark.parametrize("lockdown", ["", "lockdown-tok"])
def test_the_lockdown_header_is_sent_only_with_a_token(monkeypatch, lockdown):
    monkeypatch.setattr(go.state, "lockdown_token", lockdown)
    headers = go._headers()
    assert headers.get("x-lockdown-token") == (lockdown or None)
    assert "x-access-token" in headers


@pytest.mark.parametrize(("call", "code"), [
    (lambda: go.cmd_key("delete", "default", as_json=True), "key_in_use"),
    (lambda: go.cmd_key("put", "default", "Again", as_json=True), "key_exists"),
    (lambda: go.cmd_key("rotate", "nobody", as_json=True), "key_unknown"),
    (lambda: go.cmd_key("put", "Bad Id!", as_json=True), "invalid_argument"),
    (lambda: go.cmd_key("rotate", "default", None, "proxy", as_json=True), "invalid_argument"),
    (lambda: go.cmd_key("put", "tg", None, "telegram", as_json=True), "invalid_argument"),
])
def test_each_refusal_has_its_code_and_exits_2(env, monkeypatch, capsys, call, code):
    _stdin(monkeypatch, *FRIEND.values())
    assert call() == 2
    doc = _doc(capsys)
    assert set(doc) == {"v", "error"} and doc["error"]["code"] == code


def test_a_vault_that_cannot_be_used_exits_1(env, capsys, monkeypatch):
    def broken(_service):
        raise go.VaultError("no key file")

    monkeypatch.setattr(go, "Vault", broken)
    assert go.cmd_key("list", as_json=True) == 1
    assert _doc(capsys)["error"]["code"] == "vault_unavailable"


def test_no_secret_reaches_the_log(env, monkeypatch, capsys, caplog):
    _put_friend(monkeypatch, as_json=True)
    _stdin(monkeypatch, *NEWER.values())
    go.cmd_key("rotate", "friend-a", as_json=True)
    assert not any(secret in caplog.text for secret in SECRETS)


def _cli(*argv, stdin=""):
    run_env = {**os.environ, "APP_ENV": "testing"}
    script = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "stake.py")
    return subprocess.run([sys.executable, script, *argv], input=stdin, capture_output=True,
                          text=True, env=run_env, timeout=60)


def test_the_cli_takes_json_and_an_owner_on_the_key_commands(env):
    r = _cli("--key-put", "cli-key", "--key-label=CLI", "--key-kind=account", "--key-owner", "7",
             "--json", stdin="".join(f"{v}\n" for v in FRIEND.values()))
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout)["key"]["owner_user_id"] == 7
    assert not any(secret in r.stdout + r.stderr for secret in SECRETS)
    r = _cli("--key-list", "--json")
    assert r.returncode == 0 and "cli-key" in {k["id"] for k in json.loads(r.stdout)["keys"]}
    r = _cli("--key-list", "--key-owner", "7")
    assert r.returncode == 2 and "--key-owner works with --key-put only" in r.stderr
