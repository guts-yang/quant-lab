from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

from marketdb.providers.dump import DownloadKind, DumpDownloader


def test_cache_dir_uses_pathlib_and_is_created(tmp_path: Path) -> None:
    nested = tmp_path / "deep" / "data" / ".cache" / "dumps"
    session = MagicMock()
    DumpDownloader(
        api_base_url="https://fuyao.aicubes.cn",
        api_key="x",
        cache_dir=nested,
        session=session,
    )
    assert nested.is_dir()


def test_cache_filenames_are_kind_stable() -> None:
    # The cache filename is derived from the enum value alone, so the same name
    # is used on every OS — no path-separator surprises.
    assert DownloadKind.DAILY_K.cache_filename == "daily-k.parquet"
    assert DownloadKind.DAILY_K_10D.cache_filename == "daily-k-10d.parquet"
    assert DownloadKind.ADJUSTMENT_FACTORS.cache_filename == "adjustment-factors.parquet"
