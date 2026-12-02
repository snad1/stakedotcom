"""How a CLI lane gets through Cloudflare, Kasada, rate limits, timeouts and a refused login."""

import pytest

import stake as st

from .fakes import CF_PAGE, FakeResponse, SyncSession

KASADA_PAGE = "<html><script src='/149e9513-01fa-4fb0-aad4-566afd725d1b/2d206a39/ips.js?KP_UIDz=x&kpsdk'></script></html>"


class ScriptedSession(SyncSession):
    """The fake casino, except that queued (status, body, headers) replies answer first:
    `bets` for bet POSTs, `gql` for GraphQL calls."""

    def __init__(self, casino, bets=(), gql=()):
        super().__init__(casino)
        self.bets, self.gql = list(bets), list(gql)

    def post(self, url, headers=None, json=None, timeout=None, **kw):
        queue = self.gql if url.endswith("/_api/graphql") else self.bets
        if queue:
            self.casino.calls.append(("POST", url, json or {}))
            status, body, extra = queue.pop(0)
            r = FakeResponse(status, body)
            r.headers = extra
            return r
        return super().post(url, headers=headers, json=json, timeout=timeout, **kw)


def _use(monkeypatch, fake_casino, **queues):
    session = ScriptedSession(fake_casino, **queues)
    monkeypatch.setattr(st, "_http", session)
    return session


@pytest.mark.parametrize("status, body, reason", [
    (403, CF_PAGE, "cloudflare"),
    (403, "", "cloudflare"),
    (403, KASADA_PAGE, "kasada"),
    (403, "proxy key refused", "worker_key"),
    (403, "Proxy key refused\n", "worker_key"),
    (429, "slow down", ""),
    (500, "kpsdk", ""),
])
def test_block_reason(status, body, reason):
    assert st._block_reason(status, body) == reason


def test_failed_reauth_backs_off_and_waits_out_the_cooldown(fake_casino, cli_state, run_cli,
                                                             monkeypatch, sleeps):
    fake_casino.queue("win", "loss", "win")
    cli_state(max_bets=3)
    # Two bets blocked; the auth check stays blocked on both domains through every TLS profile.
    _use(monkeypatch, fake_casino, bets=[(403, CF_PAGE, {})] * 2,
         gql=[(403, CF_PAGE, {})] * 50)
    s = run_cli()

    assert (s.total_bets, s.wins, s.losses) == (3, 2, 1)
    reauth_checks = fake_casino.gql_calls("AuthCheck")
    assert reauth_checks > 0                       # one recovery try for the first 403 ...
    assert sleeps[:2] == [2.0, 4.0]                # ... then both 403s back off
    assert s._cf_retry_at > 0


def test_second_403_inside_the_cooldown_runs_no_second_reauth(fake_casino, cli_state, run_cli,
                                                              monkeypatch, sleeps):
    fake_casino.queue("win", "loss")
    cli_state(max_bets=2)
    _use(monkeypatch, fake_casino, bets=[(403, CF_PAGE, {}), (403, CF_PAGE, {})])
    s = run_cli()

    assert s.total_bets == 2
    assert fake_casino.gql_calls("AuthCheck") == 1  # the first 403 recovered, the second waited
    assert sleeps == [2.0]


def test_kasada_block_runs_no_solver_and_says_so(fake_casino, cli_state, run_cli,
                                                 monkeypatch, sleeps):
    fake_casino.queue("win")
    cli_state(max_bets=1)
    _use(monkeypatch, fake_casino, bets=[(403, KASADA_PAGE, {})])
    errors = []
    real = st.api_place_bet

    def place(amount):
        r = real(amount)
        errors.append(st.state.last_error)
        return r
    monkeypatch.setattr(st, "api_place_bet", place)
    s = run_cli()

    assert s.total_bets == 1
    assert errors[0] == "Blocked by Kasada: change the IP or proxy"
    assert fake_casino.gql_calls("AuthCheck") == 0
    assert sleeps == [2.0]


def test_worker_key_refused_stops_the_connection_check_without_solvers(fake_casino, cli_state,
                                                                       monkeypatch):
    cli_state()
    _use(monkeypatch, fake_casino, gql=[(403, "proxy key refused", {})] * 2)
    monkeypatch.setattr(st, "_cf_reauth", lambda *a: pytest.fail("solver chain ran"))
    with pytest.raises(ConnectionError, match=r"The Worker refused the proxy key \(STAKE_PROXY_KEY\)"):
        st.api_test_connection()


def test_429_waits_what_retry_after_asks(fake_casino, cli_state, run_cli, monkeypatch, sleeps):
    fake_casino.queue("win")
    cli_state(max_bets=1)
    _use(monkeypatch, fake_casino, bets=[(429, {"errors": []}, {"Retry-After": "5"})])
    s = run_cli()

    assert s.total_bets == 1
    assert sleeps == [5]
    assert s._retry_after == 0


@pytest.mark.parametrize("value, seconds", [("5", 5), ("0", 0), ("999", 60), ("soon", 0), (None, 0)])
def test_retry_after_parsing(value, seconds):
    assert st._retry_after({} if value is None else {"Retry-After": value}) == seconds


def test_curl_cffi_timeout_is_a_timeout(fake_casino, cli_state, monkeypatch):
    fake_casino.queue("timeout")
    cli_state()
    monkeypatch.setattr(st, "_http", SyncSession(fake_casino))
    assert st.api_place_bet(st.MIN_BET) is None
    assert st.state.last_error == "Request timeout -- retrying..."


def _connect(monkeypatch, fake_casino, gql):
    monkeypatch.setattr(st, "load_config", lambda: True)
    monkeypatch.setattr(st, "_sync_vault_account", lambda: None)
    _use(monkeypatch, fake_casino, gql=gql)
    with pytest.raises(SystemExit) as exit_:
        st._load_and_connect()
    return exit_.value.code


def test_refused_login_exits_78(fake_casino, cli_state, monkeypatch, capsys):
    cli_state()
    monkeypatch.setattr(st.console, "width", 200)
    st.state.key_ref = "friend-login"
    refused = (200, {"data": {"user": None}}, {})
    assert _connect(monkeypatch, fake_casino, [refused, refused]) == st.EXIT_LOGIN_REFUSED == 78
    out = capsys.readouterr().out
    assert "Stake refused the login for friend-login" in out
    assert "stakectl key rotate friend-login --kind account" in out
    assert "test-token" not in out


def test_unauthorised_401_exits_78(fake_casino, cli_state, monkeypatch):
    cli_state()
    assert _connect(monkeypatch, fake_casino, [(401, "{}", {})] * 2) == 78


def test_cloudflare_ban_at_start_exits_1_so_systemd_retries(fake_casino, cli_state, monkeypatch):
    cli_state()
    assert _connect(monkeypatch, fake_casino, [(403, CF_PAGE, {})] * 50) == 1
