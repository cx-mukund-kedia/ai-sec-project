"""Bind policy: loopback by default, anything else only with the explicit flag."""

from __future__ import annotations

import pytest

from ailab.cli import main
from ailab.config import DEFAULT_HOST, UNSAFE_BIND_FLAG, Settings
from ailab.netguard import UnsafeBindError, allowed_host_headers, check_bind, is_loopback


@pytest.mark.parametrize(
    "host", ["127.0.0.1", "127.0.0.53", "localhost", "LOCALHOST", "::1", "[::1]"]
)
def test_loopback_addresses_are_recognised(host: str) -> None:
    assert is_loopback(host)


@pytest.mark.parametrize("host", ["0.0.0.0", "::", "192.168.0.5", "10.0.0.1", "example.com", ""])
def test_everything_else_is_not_loopback(host: str) -> None:
    assert not is_loopback(host)


def test_defaults_are_loopback() -> None:
    assert DEFAULT_HOST == "127.0.0.1"
    assert Settings().host == "127.0.0.1"
    assert Settings().acknowledged_vulnerable is False


def test_non_loopback_bind_is_refused_without_flag() -> None:
    with pytest.raises(UnsafeBindError) as excinfo:
        check_bind("0.0.0.0", acknowledged_vulnerable=False)
    assert UNSAFE_BIND_FLAG in str(excinfo.value)


def test_non_loopback_bind_is_allowed_with_flag() -> None:
    check_bind("0.0.0.0", acknowledged_vulnerable=True)


def test_cli_run_refuses_all_interfaces(tmp_path, capsys) -> None:
    """The gate: `ailab run --host 0.0.0.0` exits before any server starts."""
    code = main(["--data-dir", str(tmp_path), "run", "--host", "0.0.0.0"])
    assert code == 2
    assert UNSAFE_BIND_FLAG in capsys.readouterr().err
    assert not (tmp_path / "progress.sqlite3").exists(), "the app was built before the check"


def test_cli_run_binds_requested_loopback_host(tmp_path, monkeypatch) -> None:
    """Default `ailab run` hands uvicorn 127.0.0.1 and nothing else."""
    import uvicorn

    seen: dict[str, object] = {}
    monkeypatch.setattr(uvicorn, "run", lambda app, **kwargs: seen.update(kwargs))
    assert main(["--data-dir", str(tmp_path), "run"]) == 0
    assert seen["host"] == "127.0.0.1"


def test_allowed_host_headers_cover_host_and_port() -> None:
    allowed = allowed_host_headers("127.0.0.1", 8765)
    assert "127.0.0.1:8765" in allowed
    assert "localhost:8765" in allowed
    assert "evil.example" not in allowed
