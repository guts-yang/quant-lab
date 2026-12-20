from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import dotenv_values

from .credentials import resolve_endpoint_key
from .url_guard import (
    OFFICIAL_API_ORIGIN,
    custom_origin_allowed,
    validate_endpoint_url,
)

# Explicit --env-file only supplies marketdb settings and never mutates os.environ
# or enables security-sensitive opt-in flags such as MARKETDB_ALLOW_CUSTOM_ORIGIN.
_ENV_FILE_ALLOWED_KEYS = frozenset(
    {
        "HITHINK_FINANCE_API_KEY",
        "FUYAO_TOKEN",
        "API_KEY",
        "BASE_URL",
        "MARKETDB_API_BASE_URL",
        "MCP_BASE_URL",
        "MCP_META_BASE_URL",
        "MARKETDB_DB_PATH",
        "MARKETDB_DATA_ROOT",
        "MARKETDB_MAX_LAG_TRADING_DAYS",
        "MARKETDB_REST_MIN_INTERVAL_SECONDS",
        "MARKETDB_DUMP_CACHE_DIR",
        "MARKETDB_DUMP_KEEP_CACHE",
        "MARKETDB_DUMP_DOWNLOAD_RETRIES",
    }
)


class EnvFileError(RuntimeError):
    """Raised when an explicit --env-file path cannot be read."""


def _load_explicit_env_file(env_file: str | os.PathLike[str]) -> dict[str, str]:
    path = Path(env_file).expanduser()
    if not path.is_file():
        raise EnvFileError(f"Env file not found or not a regular file: {path}")
    try:
        raw_values = dotenv_values(path, interpolate=False)
    except OSError as exc:
        raise EnvFileError(f"Unable to read env file: {path}") from exc
    return {
        key: value
        for key, value in raw_values.items()
        if key in _ENV_FILE_ALLOWED_KEYS and value is not None
    }


@dataclass(frozen=True)
class Settings:
    api_key: str | None
    base_url: str
    mcp_base_url: str
    mcp_meta_base_url: str
    db_path: Path
    data_root: Path
    max_lag_trading_days: int
    rest_min_interval_seconds: float
    # Dump (Parquet) download channel — see docs/api-market-dumps-download-url.md.
    api_base_url: str
    dump_cache_dir: Path
    dump_keep_cache: bool
    dump_download_retries: int
    allow_custom_origin: bool = False

    @classmethod
    def load(
        cls,
        *,
        db_path: str | os.PathLike[str] | None = None,
        data_root: str | os.PathLike[str] | None = None,
        env_file: str | os.PathLike[str] | None = None,
    ) -> "Settings":
        file_values = _load_explicit_env_file(env_file) if env_file is not None else {}
        # Process environment always wins over an explicit --env-file.
        merged_env = {**file_values, **os.environ}
        # Custom origin opt-in is strictly process-level and cannot come from --env-file.
        allow_custom_origin = custom_origin_allowed(os.environ)

        base_url = validate_endpoint_url(
            merged_env.get("BASE_URL") or OFFICIAL_API_ORIGIN,
            label="BASE_URL",
            allow_custom_origin=allow_custom_origin,
            allow_path=False,
        )
        mcp_base_url = validate_endpoint_url(
            merged_env.get("MCP_BASE_URL") or f"{OFFICIAL_API_ORIGIN}/mcp/a-share",
            label="MCP_BASE_URL",
            allow_custom_origin=allow_custom_origin,
            allow_path=True,
        )
        mcp_meta_url = validate_endpoint_url(
            merged_env.get("MCP_META_BASE_URL") or f"{OFFICIAL_API_ORIGIN}/mcp/meta",
            label="MCP_META_BASE_URL",
            allow_custom_origin=allow_custom_origin,
            allow_path=True,
        )
        api_base_url = validate_endpoint_url(
            merged_env.get("MARKETDB_API_BASE_URL") or OFFICIAL_API_ORIGIN,
            label="MARKETDB_API_BASE_URL",
            allow_custom_origin=allow_custom_origin,
            allow_path=False,
        )

        resolved_db = Path(
            db_path
            or merged_env.get("MARKETDB_DB_PATH")
            or "./data/market.duckdb"
        ).expanduser()
        resolved_data_root = Path(
            data_root
            or merged_env.get("MARKETDB_DATA_ROOT")
            or "./refer-to/data"
        ).expanduser()
        cache_override = merged_env.get("MARKETDB_DUMP_CACHE_DIR")
        # Cache lives under the project data root (./data/.cache/dumps by default)
        # so it stays close to the DB and is easy to clean.
        resolved_cache = (
            Path(cache_override).expanduser()
            if cache_override
            else resolved_db.parent / ".cache" / "dumps"
        )
        return cls(
            api_key=resolve_endpoint_key(base_url, env=merged_env),
            base_url=base_url,
            mcp_base_url=mcp_base_url,
            mcp_meta_base_url=mcp_meta_url,
            db_path=resolved_db,
            data_root=resolved_data_root,
            max_lag_trading_days=int(merged_env.get("MARKETDB_MAX_LAG_TRADING_DAYS") or "7"),
            rest_min_interval_seconds=float(
                merged_env.get("MARKETDB_REST_MIN_INTERVAL_SECONDS") or "0.2"
            ),
            api_base_url=api_base_url,
            dump_cache_dir=resolved_cache,
            dump_keep_cache=(merged_env.get("MARKETDB_DUMP_KEEP_CACHE") or "0")
            not in ("", "0", "false", "False"),
            dump_download_retries=int(merged_env.get("MARKETDB_DUMP_DOWNLOAD_RETRIES") or "1"),
            allow_custom_origin=allow_custom_origin,
        )
