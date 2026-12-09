"""The TG watchdog restarts a running TG bot whose heartbeat is stale, and leaves a stopped one alone."""

import subprocess
import uuid
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[1]


def _installed_unit(name: str) -> str:
    """The watchdog unit install.sh writes, for a TG unit called `name`."""
    install = (_ROOT / "install.sh").read_text()
    body = install.split("<< WDSERVICEEOF\n")[1].split("\nWDSERVICEEOF")[0]
    return subprocess.run(
        ["bash", "-c", f"cat <<WDSERVICEEOF\n{body}\nWDSERVICEEOF"],
        env={"TG_SERVICE_NAME": name, "PATH": "/usr/bin:/bin"},
        capture_output=True, text=True, check=True,
    ).stdout


def _run_watchdog(unit: str, tmp_path: Path, active: bool) -> str:
    """Run the unit's ExecStart script with a systemctl stub; returns what systemctl was asked."""
    script = unit.split("ExecStart=/bin/bash -c '", 1)[1].rsplit("'", 1)[0].replace("%%", "%")
    calls = tmp_path / "systemctl.calls"
    stub = tmp_path / "systemctl"
    stub.write_text(
        f'#!/usr/bin/env bash\necho "$*" >> {calls}\n'
        f'[ "$2" = is-active ] && exit {0 if active else 3}\nexit 0\n'
    )
    stub.chmod(0o755)
    subprocess.run(["bash", "-c", script], env={"PATH": f"{tmp_path}:/usr/bin:/bin"},
                   capture_output=True, text=True, check=True)
    return calls.read_text() if calls.exists() else ""


@pytest.fixture
def tg_name() -> str:
    return f"test-tg-{uuid.uuid4().hex[:8]}"


def test_a_stopped_tg_bot_is_left_alone(tmp_path, tg_name):
    calls = _run_watchdog(_installed_unit(tg_name), tmp_path, active=False)
    assert "restart" not in calls


def test_a_running_tg_bot_without_a_heartbeat_is_restarted(tmp_path, tg_name):
    calls = _run_watchdog(_installed_unit(tg_name), tmp_path, active=True)
    assert f"--user restart {tg_name}.service" in calls
