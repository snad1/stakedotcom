"""Security hotfixes: owner gate, finite limits.

Run: APP_ENV=testing .venv-test/bin/python -m pytest stakedotcom/tests/test_security_hotfix.py -q
"""

import asyncio
import os
import sys
import types

import pytest

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

import stake as cli  # noqa: E402
from tg import handlers as tg_handlers  # noqa: E402

OWNER_ID = 4242


class TestOwnerGate:
    def test_unset_env_owns_nobody(self, monkeypatch):
        monkeypatch.delenv("TG_OWNER_ID", raising=False)
        assert tg_handlers._is_owner(680974641) is False

    def test_only_the_configured_id(self, monkeypatch):
        monkeypatch.setenv("TG_OWNER_ID", str(OWNER_ID))
        assert tg_handlers._is_owner(OWNER_ID) is True
        assert tg_handlers._is_owner(OWNER_ID + 1) is False

    def test_update_refused_without_env(self, monkeypatch):
        monkeypatch.delenv("TG_OWNER_ID", raising=False)
        launched = []
        monkeypatch.setattr(tg_handlers.subprocess, "run",
                            lambda cmd, **kw: launched.append(cmd) or types.SimpleNamespace(
                                returncode=0, stdout="", stderr=""))
        sent = []

        async def reply_text(text, **kw):
            sent.append(text)

        upd = types.SimpleNamespace(
            effective_user=types.SimpleNamespace(id=680974641),
            message=types.SimpleNamespace(reply_text=reply_text))
        asyncio.run(tg_handlers.cmd_update(upd, types.SimpleNamespace(args=[])))
        assert sent == ["Owner only."]
        assert launched == []

    def test_argv_has_no_shell(self):
        argv = tg_handlers._update_argv("/usr/local/bin/stakectl", "/root/stakedotcom", "/d/update.log")
        assert argv[0] == "systemd-run"
        assert "bash" not in argv and "-c" not in argv
        assert argv[-2:] == ["/usr/local/bin/stakectl", "update"]

    def test_hostile_path_stays_one_argument(self):
        hostile = "/root/stakedotcom; touch /tmp/pwned"
        argv = tg_handlers._update_argv("/usr/local/bin/stakectl", hostile, "/d/update.log")
        assert f"--working-directory={hostile}" in argv
        assert "touch" not in argv


class TestFiniteLimits:
    @pytest.mark.parametrize("value", ["nan", "inf", "-inf"])
    def test_config_set_rejects_non_finite(self, value):
        with pytest.raises(ValueError):
            cli._apply_mutation({"max_loss": value})

    @pytest.mark.parametrize("value", ["nan", "inf"])
    def test_set_parser_rejects_non_finite(self, value):
        with pytest.raises(ValueError):
            tg_handlers._finite(value)

    def test_set_parser_accepts_numbers(self):
        assert tg_handlers._finite("2.5") == 2.5
        assert tg_handlers._finite("7", int) == 7


class TestCtlUpdate:
    def test_pinned_requirements_and_loud_failure(self):
        ctl = open(os.path.join(_ROOT, "stakectl"), encoding="utf-8").read()
        assert "--force-reinstall" not in ctl
        assert "stopping before the restart" in ctl


class TestCloudflareSurfaces:
    def test_chrome_args_drop_the_sandbox_only_for_root(self, monkeypatch):
        monkeypatch.setattr(os, "geteuid", lambda: 1000)
        assert "--no-sandbox" not in cli._chrome_args()
        monkeypatch.setattr(os, "geteuid", lambda: 0)
        assert "--no-sandbox" in cli._chrome_args()

    def test_lock_times_out(self, monkeypatch):
        import fcntl
        monkeypatch.setattr(cli, "CF_LOCK_TIMEOUT", 0.0)

        def _blocked(*a, **kw):
            raise BlockingIOError

        monkeypatch.setattr(fcntl, "flock", _blocked)
        with pytest.raises(ConnectionError, match="another process"):
            with cli._cf_reauth_lock():
                pass

    def test_worker_requires_the_shared_secret(self):
        worker = open(os.path.join(_ROOT, "cloudflare-worker/proxy.js"), encoding="utf-8").read()
        assert "X-Proxy-Key" in worker and "env.PROXY_KEY" in worker

    def test_stake_sends_the_proxy_key(self, monkeypatch):
        monkeypatch.setenv("STAKE_PROXY_KEY", "abc")
        assert cli._headers().get("X-Proxy-Key") == "abc"

    def test_installer_publishes_loopback_only_and_pins_docker(self):
        installer = open(os.path.join(_ROOT, "install.sh"), encoding="utf-8").read()
        assert "get.docker.com" not in installer
        assert " -p 8191:8191 " not in installer
        assert "flaresolverr:v3.5.2" in installer
        assert "asyncio.Semaphore(1)" in open(
            os.path.join(_ROOT, "tg/engine.py"), encoding="utf-8").read()
