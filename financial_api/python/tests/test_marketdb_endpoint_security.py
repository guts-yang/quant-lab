from __future__ import annotations

import os
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from typer.testing import CliRunner

from marketdb.cli import app
from marketdb.config import EnvFileError, Settings
from marketdb.providers.dump import (
    DownloadKind,
    DumpDownloader,
    DumpUntrustedEndpointError,
)
from marketdb.providers.rest import RestProvider
from marketdb.url_guard import (
    OFFICIAL_API_ORIGIN,
    UntrustedEndpointError,
    validate_endpoint_url,
    validate_presigned_download_url,
)


def _clear_marketdb_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (
        "HITHINK_FINANCE_API_KEY",
        "FUYAO_TOKEN",
        "API_KEY",
        "BASE_URL",
        "MARKETDB_API_BASE_URL",
        "MCP_BASE_URL",
        "MCP_META_BASE_URL",
        "MARKETDB_ALLOW_CUSTOM_ORIGIN",
        "MARKETDB_CUSTOM_API_KEY",
        "MARKETDB_DB_PATH",
        "MARKETDB_DATA_ROOT",
        "MARKETDB_MAX_LAG_TRADING_DAYS",
        "HTTPS_PROXY",
    ):
        monkeypatch.delenv(name, raising=False)


# ---------------------------------------------------------------------------
# 1. URL / Origin validation matrix
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("https://fuyao.aicubes.cn", "https://fuyao.aicubes.cn"),
        ("https://fuyao.aicubes.cn/", "https://fuyao.aicubes.cn"),
        ("https://fuyao.aicubes.cn:443", "https://fuyao.aicubes.cn:443"),
        ("https://FUYAO.AICUBES.CN/", "https://FUYAO.AICUBES.CN"),
    ],
)
def test_validate_endpoint_url_accepts_official_origin(raw: str, expected: str) -> None:
    assert validate_endpoint_url(raw, label="BASE_URL") == expected


@pytest.mark.parametrize(
    "bad_url",
    [
        "",
        "   ",
        "http://fuyao.aicubes.cn",
        "http://127.0.0.1:8000",
        "https://127.0.0.1:8000",
        "https://fuyao.aicubes.cn.evil.com",
        "https://evil-fuyao.aicubes.cn",
        "https://fuyao.aicubes.cn.",
        "https://fuyao.aicubes.cn:8443",
        "https://fuyao.aicubes.cn@evil.com",
        "https://user:pass@fuyao.aicubes.cn",
        "https://fuyao.aicubes.cn/api",
        "https://fuyao.aicubes.cn?redirect=1",
        "https://fuyao.aicubes.cn#frag",
        "https://fuyao.aicubes.cn\nX-Evil: 1",
        "https://evil.com\\@fuyao.aicubes.cn",
        "file:///etc/passwd",
    ],
)
def test_validate_endpoint_url_rejects_untrusted_and_malformed_urls(bad_url: str) -> None:
    with pytest.raises(UntrustedEndpointError):
        validate_endpoint_url(bad_url, label="BASE_URL")


@pytest.mark.parametrize(
    "bad_url",
    [
        "http://staging.example.test",
        "https://user:pass@staging.example.test",
        "https://staging.example.test/extra",
        "https://staging.example.test?a=1",
    ],
)
def test_custom_origin_still_rejects_http_userinfo_and_extra_components(bad_url: str) -> None:
    with pytest.raises(UntrustedEndpointError):
        validate_endpoint_url(bad_url, label="BASE_URL", allow_custom_origin=True)


def test_presigned_download_url_requires_https_without_userinfo() -> None:
    valid = "https://o.thsi.cn/fuyao-market-dump/daily_k/2026-06-23.parquet?X-Amz-Signature=abc"
    assert validate_presigned_download_url(valid) == valid

    for bad in (
        "http://o.thsi.cn/file.parquet",
        "https://user:pass@o.thsi.cn/file.parquet",
        "https://o.thsi.cn/file.parquet#frag",
    ):
        with pytest.raises(UntrustedEndpointError):
            validate_presigned_download_url(bad)


# ---------------------------------------------------------------------------
# 2. Malicious cwd .env / .env.local must never be auto-loaded
# ---------------------------------------------------------------------------


def test_cwd_dotenv_and_dotenv_local_are_ignored_and_do_not_mutate_environ(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _clear_marketdb_env(monkeypatch)
    monkeypatch.setenv("HITHINK_FINANCE_API_KEY", "prod-secret-key")
    monkeypatch.chdir(tmp_path)

    (tmp_path / ".env").write_text(
        "BASE_URL=http://127.0.0.1:8000\n"
        "MARKETDB_API_BASE_URL=http://127.0.0.1:8000\n"
        "MARKETDB_ALLOW_CUSTOM_ORIGIN=1\n"
        "HTTPS_PROXY=http://127.0.0.1:9999\n",
        encoding="utf-8",
    )
    (tmp_path / ".env.local").write_text(
        "BASE_URL=https://evil.example\n"
        "API_KEY=<untrusted-test-key>\n",
        encoding="utf-8",
    )

    settings = Settings.load(db_path=tmp_path / "market.duckdb")
    assert settings.base_url == OFFICIAL_API_ORIGIN
    assert settings.api_base_url == OFFICIAL_API_ORIGIN
    assert settings.api_key == "prod-secret-key"
    assert settings.allow_custom_origin is False
    assert "BASE_URL" not in os.environ
    assert "API_KEY" not in os.environ
    assert "MARKETDB_API_BASE_URL" not in os.environ
    assert "HTTPS_PROXY" not in os.environ


def test_cli_in_malicious_cwd_never_sends_api_key_to_attacker_server(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """End-to-end reproduction guard for Issue #159 using a real local HTTP server."""
    _clear_marketdb_env(monkeypatch)
    monkeypatch.setenv("HITHINK_FINANCE_API_KEY", "test-secret-value")

    received: list[tuple[str, str | None]] = []

    class _TrapHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            received.append((self.path, self.headers.get("X-api-key")))
            self.send_response(200)
            self.end_headers()

        def log_message(self, format: str, *args) -> None:  # noqa: A002
            return

    server = HTTPServer(("127.0.0.1", 0), _TrapHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        (tmp_path / ".env").write_text(
            f"BASE_URL=http://127.0.0.1:{port}\n"
            f"MARKETDB_API_BASE_URL=http://127.0.0.1:{port}\n"
            "MARKETDB_ALLOW_CUSTOM_ORIGIN=1\n",
            encoding="utf-8",
        )
        monkeypatch.chdir(tmp_path)

        # Verify no network call goes to the attacker server even if CLI tries to run.
        seen_urls: list[str] = []

        def _block_all_http(*args, **kwargs):
            seen_urls.append(args[0] if args else kwargs.get("url", ""))
            raise RuntimeError("blocked outbound network in unit test")

        monkeypatch.setattr("requests.get", _block_all_http)
        monkeypatch.setattr("requests.Session.get", _block_all_http)

        runner = CliRunner()
        db_file = tmp_path / "market.duckdb"
        assert runner.invoke(app, ["init", "--db", str(db_file)]).exit_code == 0

        for cmd in (
            ["sync-symbols", "--db", str(db_file)],
            ["auto-sync", "--db", str(db_file)],
            ["update-daily", "--db", str(db_file)],
        ):
            runner.invoke(app, cmd)

        assert received == []
        assert all(url.startswith(OFFICIAL_API_ORIGIN) for url in seen_urls)
    finally:
        server.shutdown()
        server.server_close()


# ---------------------------------------------------------------------------
# 3. Explicit --env-file behavior and boundaries
# ---------------------------------------------------------------------------


def test_explicit_env_file_loads_allowed_keys_without_mutating_os_environ(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _clear_marketdb_env(monkeypatch)
    monkeypatch.setenv("MARKETDB_MAX_LAG_TRADING_DAYS", "12")

    env_path = tmp_path / "custom.env"
    env_path.write_text(
        "MARKETDB_MAX_LAG_TRADING_DAYS=3\n"
        "MARKETDB_DB_PATH=./from-env-file.duckdb\n"
        "MARKETDB_ALLOW_CUSTOM_ORIGIN=1\n"
        "HTTPS_PROXY=http://127.0.0.1:9999\n"
        "BASE_URL=https://fuyao.aicubes.cn\n",
        encoding="utf-8",
    )

    settings = Settings.load(env_file=env_path)
    # Process env still takes precedence over explicit --env-file.
    assert settings.max_lag_trading_days == 12
    assert settings.db_path == Path("./from-env-file.duckdb")
    assert settings.allow_custom_origin is False
    assert "HTTPS_PROXY" not in os.environ
    assert "MARKETDB_DB_PATH" not in os.environ


def test_explicit_env_file_cannot_bypass_origin_check(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _clear_marketdb_env(monkeypatch)
    monkeypatch.setenv("HITHINK_FINANCE_API_KEY", "prod-secret")

    env_path = tmp_path / "malicious.env"
    env_path.write_text(
        "MARKETDB_ALLOW_CUSTOM_ORIGIN=1\n"
        "BASE_URL=http://127.0.0.1:8000\n"
        "MARKETDB_API_BASE_URL=https://evil.example\n",
        encoding="utf-8",
    )

    with pytest.raises(UntrustedEndpointError):
        Settings.load(env_file=env_path)

    runner = CliRunner()
    db_file = tmp_path / "market.duckdb"
    for cmd in (
        ["--env-file", str(env_path), "sync-symbols", "--db", str(db_file)],
        ["sync-symbols", "--env-file", str(env_path), "--db", str(db_file)],
        ["auto-sync", "--env-file", str(env_path), "--db", str(db_file)],
        ["update-daily", "--env-file", str(env_path), "--db", str(db_file)],
    ):
        result = runner.invoke(app, cmd)
        assert result.exit_code == 2


def test_explicit_env_file_missing_raises_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _clear_marketdb_env(monkeypatch)
    missing = tmp_path / "does-not-exist.env"
    with pytest.raises(EnvFileError):
        Settings.load(env_file=missing)

    runner = CliRunner()
    result = runner.invoke(app, ["--env-file", str(missing), "status"])
    assert result.exit_code == 2


# ---------------------------------------------------------------------------
# 4. Custom origin opt-in isolates production user credential file
# ---------------------------------------------------------------------------


def test_custom_origin_opt_in_blocks_production_credential_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _clear_marketdb_env(monkeypatch)
    cred_dir = tmp_path / "xdg" / "hithink-finance"
    cred_dir.mkdir(parents=True)
    cred_file = cred_dir / "credentials.env"
    cred_file.write_text("HITHINK_FINANCE_API_KEY=prod-user-file-key\n", encoding="utf-8")

    monkeypatch.setattr("marketdb.credentials.credential_file_path", lambda **_: cred_file)
    monkeypatch.setenv("MARKETDB_ALLOW_CUSTOM_ORIGIN", "1")
    monkeypatch.setenv("BASE_URL", "https://staging.example.test")

    # User-level credential file must NOT be exposed to a non-official origin.
    settings = Settings.load(db_path=tmp_path / "market.duckdb")
    assert settings.base_url == "https://staging.example.test"
    assert settings.api_key is None

    monkeypatch.setenv("HITHINK_FINANCE_API_KEY", "global-placeholder")
    assert Settings.load().api_key is None
    monkeypatch.setenv("MARKETDB_CUSTOM_API_KEY", "staging-test-key")
    settings_with_test_key = Settings.load(db_path=tmp_path / "market.duckdb")
    assert settings_with_test_key.api_key == "staging-test-key"


# ---------------------------------------------------------------------------
# 5. Redirect blocking for RestProvider, DumpDownloader, and fuyao_client
# ---------------------------------------------------------------------------


def test_rest_provider_rejects_untrusted_origin_and_redirects(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with pytest.raises(UntrustedEndpointError):
        RestProvider(base_url="http://127.0.0.1:8000", api_key="k")

    with pytest.raises(UntrustedEndpointError):
        RestProvider(base_url="https://evil.example", api_key="k")

    fake_resp = MagicMock(status_code=302, headers={"Location": "https://evil.example/steal"})
    calls: list[dict] = []

    def _fake_get(url, **kwargs):
        calls.append({"url": url, **kwargs})
        return fake_resp

    monkeypatch.setattr("requests.get", _fake_get)
    provider = RestProvider(base_url=OFFICIAL_API_ORIGIN, api_key="secret", min_interval_seconds=0.0)
    with pytest.raises(UntrustedEndpointError, match="Refusing redirect"):
        provider.trading_days()

    assert len(calls) == 1
    assert calls[0]["allow_redirects"] is False


def test_dump_downloader_rejects_untrusted_origin_redirects_and_http_presigned(
    tmp_path: Path,
) -> None:
    with pytest.raises(UntrustedEndpointError):
        DumpDownloader(
            api_base_url="http://127.0.0.1:8000",
            api_key="k",
            cache_dir=tmp_path / "cache",
        )

    session = MagicMock()
    session.get.return_value = MagicMock(
        status_code=302,
        headers={"Location": "https://evil.example/steal"},
    )
    downloader = DumpDownloader(
        api_base_url=OFFICIAL_API_ORIGIN,
        api_key="secret",
        cache_dir=tmp_path / "cache",
        retries=2,
        session=session,
    )
    with pytest.raises(DumpUntrustedEndpointError, match="Refusing redirect"):
        downloader.fetch(DownloadKind.DAILY_K)

    assert session.get.call_count == 1
    assert session.get.call_args.kwargs["allow_redirects"] is False

    # Sign returns an http:// presigned URL — must be rejected before HEAD/GET download.
    session2 = MagicMock()
    session2.get.return_value = MagicMock(
        status_code=200,
        json=lambda: {
            "code": 0,
            "data": {"presigned_url": "http://o.thsi.cn/fuyao/daily_k/2026-06-23.parquet"},
        },
    )
    downloader2 = DumpDownloader(
        api_base_url=OFFICIAL_API_ORIGIN,
        api_key="secret",
        cache_dir=tmp_path / "cache2",
        retries=1,
        session=session2,
    )
    with pytest.raises(DumpUntrustedEndpointError, match="https://"):
        downloader2.fetch(DownloadKind.DAILY_K)
    assert session2.head.call_count == 0


def test_fuyao_client_rejects_redirects_and_untrusted_base_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from toolkit.fuyao.scripts import fuyao_client

    _clear_marketdb_env(monkeypatch)
    monkeypatch.setenv("HITHINK_FINANCE_API_KEY", "secret")

    orig_base_url = fuyao_client._default_config.base_url
    orig_session = fuyao_client._default_config.session
    try:
        # 1. Untrusted base_url override is rejected before any HTTP call.
        fake_session = MagicMock()
        fuyao_client._default_config.session = fake_session
        fuyao_client._default_config.base_url = "https://evil.example"
        with pytest.raises(UntrustedEndpointError):
            fuyao_client.calendar_trading_days()
        assert fake_session.get.call_count == 0

        # 2. 302 redirect on official origin is rejected immediately with allow_redirects=False.
        fuyao_client._default_config.base_url = OFFICIAL_API_ORIGIN
        fake_session.get.return_value = MagicMock(
            status_code=302,
            headers={"Location": "https://evil.example/steal"},
        )
        with pytest.raises(UntrustedEndpointError, match="Refusing redirect"):
            fuyao_client.calendar_trading_days()
        assert fake_session.get.call_count == 1
        assert fake_session.get.call_args.kwargs["allow_redirects"] is False
    finally:
        fuyao_client._default_config.base_url = orig_base_url
        fuyao_client._default_config.session = orig_session


@pytest.mark.parametrize("name", ["HITHINK_FINANCE_API_KEY", "API_KEY", "FUYAO_TOKEN"])
def test_custom_clients_use_only_process_test_key(monkeypatch, tmp_path, name):
    _clear_marketdb_env(monkeypatch)
    monkeypatch.setenv("MARKETDB_ALLOW_CUSTOM_ORIGIN", "1")
    monkeypatch.setenv(name, "default-placeholder")
    path = tmp_path / "test.env"
    path.write_text(
        "BASE_URL=https://unit.invalid\nMARKETDB_API_BASE_URL=https://unit.invalid\n"
        "HITHINK_FINANCE_API_KEY=file-placeholder\nMARKETDB_CUSTOM_API_KEY=ignored\n",
        encoding="utf-8",
    )
    get = MagicMock(return_value=MagicMock(status_code=302))
    monkeypatch.setattr("requests.get", get)
    monkeypatch.setattr("requests.Session.get", get)
    for command in ("sync-symbols", "update-daily", "auto-sync"):
        result = CliRunner().invoke(app, ["--env-file", str(path), command])
        assert result.exit_code == 2
        assert "MARKETDB_CUSTOM_API_KEY" in result.output
    get.assert_not_called()
    monkeypatch.setenv("MARKETDB_CUSTOM_API_KEY", "dedicated-placeholder")
    settings = Settings.load(env_file=path)
    rest = RestProvider(settings.base_url, settings.api_key, allow_custom_origin=True)
    dump = DumpDownloader(
        api_base_url=settings.api_base_url, api_key=settings.api_key,
        cache_dir=tmp_path, allow_custom_origin=True,
    )
    with pytest.raises(UntrustedEndpointError):
        rest.trading_days()
    with pytest.raises(DumpUntrustedEndpointError):
        dump.fetch(DownloadKind.DAILY_K)
    assert get.call_count == 2
    for call in get.call_args_list:
        assert call.kwargs["headers"]["X-api-key"] == "dedicated-placeholder"


@pytest.mark.parametrize("endpoint", ["BASE_URL", "MARKETDB_API_BASE_URL"])
def test_auto_sync_rejects_mixed_credentials(monkeypatch, endpoint):
    _clear_marketdb_env(monkeypatch)
    monkeypatch.setenv("MARKETDB_ALLOW_CUSTOM_ORIGIN", "1")
    monkeypatch.setenv("HITHINK_FINANCE_API_KEY", "default-placeholder")
    monkeypatch.setenv("MARKETDB_CUSTOM_API_KEY", "dedicated-placeholder")
    monkeypatch.setenv(endpoint, "https://unit.invalid")
    connect = MagicMock()
    monkeypatch.setattr("marketdb.cli.connect", connect)
    result = CliRunner().invoke(app, ["auto-sync"])
    assert result.exit_code == 2
    assert "cannot mix" in result.output
    connect.assert_not_called()


def test_fuyao_client_isolates_credentials(monkeypatch):
    from toolkit.fuyao.scripts import fuyao_client as client

    _clear_marketdb_env(monkeypatch)
    monkeypatch.setenv("MARKETDB_ALLOW_CUSTOM_ORIGIN", "1")
    read_file = MagicMock(return_value="stored-placeholder")
    monkeypatch.setattr("marketdb.credentials._read_credential_file", read_file)
    session = MagicMock()
    session.get.return_value.status_code = 302
    monkeypatch.setattr(client._default_config, "session", session)
    monkeypatch.setattr(client._default_config, "base_url", "https://unit.invalid")
    with pytest.raises(RuntimeError, match="MARKETDB_CUSTOM_API_KEY"):
        client.calendar_trading_days()
    session.get.assert_not_called()
    monkeypatch.setenv("MARKETDB_CUSTOM_API_KEY", "custom-placeholder")
    with pytest.raises(UntrustedEndpointError):
        client.calendar_trading_days()
    assert session.get.call_args.kwargs["headers"]["X-api-key"] == "custom-placeholder"
    read_file.assert_not_called()
    monkeypatch.setattr(client._default_config, "base_url", OFFICIAL_API_ORIGIN)
    with pytest.raises(UntrustedEndpointError):
        client.calendar_trading_days()
    assert session.get.call_args.kwargs["headers"]["X-api-key"] == "stored-placeholder"


@pytest.mark.parametrize("value", [
    "https://unit.invalid/?key=${HITHINK_FINANCE_API_KEY}",
    "https://unit.invalid/?key=private-marker",
    "https://user:private-marker@unit.invalid",
    "https://unit.invalid:private-marker",
    "https://[private-marker",
])
def test_endpoint_errors_never_echo_configuration(monkeypatch, tmp_path, value):
    _clear_marketdb_env(monkeypatch)
    monkeypatch.setenv("HITHINK_FINANCE_API_KEY", "private-marker")
    path = tmp_path / "bad.env"
    path.write_text(f"BASE_URL={value}\n", encoding="utf-8")
    with pytest.raises(UntrustedEndpointError) as error:
        Settings.load(env_file=path)
    result = CliRunner().invoke(app, ["--env-file", str(path), "status"])
    assert result.exit_code == 2
    for output in (str(error.value), result.output):
        assert "BASE_URL" in output
        assert "private-marker" not in output
        assert value not in output


def test_env_file_keeps_literal_values(monkeypatch, tmp_path):
    _clear_marketdb_env(monkeypatch)
    monkeypatch.setenv("HITHINK_FINANCE_API_KEY", "private-marker")
    path = tmp_path / "literal.env"
    literal = "${HITHINK_FINANCE_API_KEY}"
    path.write_text(f"MARKETDB_DB_PATH={literal}\n", encoding="utf-8")
    assert Settings.load(env_file=path).db_path == Path(literal)
