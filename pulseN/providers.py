"""PulseN 数据接入抽象层：直接复用仓库 financial_api (fuyao_client) 真实行情。

遵循规范：
1. 业务层只依赖 MarketDataProvider / TradeProvider 协议，不耦合具体 SDK 细节。
2. 密钥仅从环境变量 / 根 .env / 同花顺用户凭据文件读取，绝不硬编码或打印。
3. 不修改 financial_api/ 内任何文件。
4. 数据源不可用时明确返回 OFFLINE / DELAYED 状态，绝不伪造或降级为 Mock 行情。
5. 第一版禁止自动下单（AUTO_TRADING_ENABLED = False）。
"""

from __future__ import annotations

import json
import os
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Protocol

import pandas as pd

from pulseN.models import (
    AUTO_TRADING_ENABLED,
    BAR_COLUMNS,
    TIMEZONE,
    MarketBarsResult,
    MarketSentiment,
    ProviderStatus,
    normalize_adjust,
    normalize_symbol,
    now_shanghai_iso,
)

ROOT = Path(__file__).resolve().parent.parent
FINANCIAL_API_PYTHON = ROOT / "financial_api" / "python"
FUYAO_SCRIPTS_DIR = FINANCIAL_API_PYTHON / "toolkit" / "fuyao" / "scripts"
CACHE_DIR = ROOT / "data" / "cache" / "pulsen_fuyao"

PRESET_SYMBOLS: tuple[tuple[str, str], ...] = (
    ("600519.SH", "贵州茅台"),
    ("300750.SZ", "宁德时代"),
    ("002594.SZ", "比亚迪"),
    ("000001.SZ", "平安银行"),
    ("601138.SH", "工业富联"),
)


class MarketDataProvider(Protocol):
    def search_symbols(self, query: str, limit: int = 10) -> list[dict[str, str]]:
        ...

    def get_daily_bars(
        self,
        symbol: str,
        *,
        window_days: int = 180,
        adjust: str = "forward",
        force_refresh: bool = False,
        include_snapshot: bool = True,
    ) -> MarketBarsResult:
        ...

    def get_index_daily_bars(
        self,
        index_code: str = "000300.SH",
        *,
        window_days: int = 180,
        force_refresh: bool = False,
    ) -> MarketBarsResult:
        ...

    def get_market_sentiment(self, trade_date: str | None = None) -> MarketSentiment:
        ...


class TradeProvider(Protocol):
    def get_positions(self) -> list[dict[str, Any]]:
        ...

    def submit_order(self, *_args: Any, **_kwargs: Any) -> None:
        ...


class ReadOnlyTradeProvider:
    """只读交易接口占位：第一版严格禁止自动下单。"""

    def get_positions(self) -> list[dict[str, Any]]:
        return []

    def submit_order(self, *_args: Any, **_kwargs: Any) -> None:
        if not AUTO_TRADING_ENABLED:
            raise PermissionError("PulseN 第一版默认关闭自动下单，仅提供规则判断与人工确认记录。")


def _read_key_from_dotenv(env_path: Path, var_name: str = "HITHINK_FINANCE_API_KEY") -> str:
    if not env_path.exists() or not env_path.is_file():
        return ""
    try:
        lines = env_path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return ""
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        if k.strip() == var_name:
            return v.strip().strip('"').strip("'")
    return ""


def _ensure_fuyao_env() -> bool:
    """确保 fuyao_client 可在进程环境中读到 HITHINK_FINANCE_API_KEY（不打印、不写盘）。"""
    if os.environ.get("HITHINK_FINANCE_API_KEY", "").strip():
        return True
    key = _read_key_from_dotenv(ROOT / ".env")
    if key:
        os.environ["HITHINK_FINANCE_API_KEY"] = key
        return True
    return False


def _load_fuyao_client():
    """按需导入仓库内 financial_api 的 fuyao_client。"""
    for path in (str(FINANCIAL_API_PYTHON), str(FUYAO_SCRIPTS_DIR)):
        if path not in sys.path:
            sys.path.insert(0, path)
    import fuyao_client  # type: ignore[import-not-found]

    return fuyao_client


def has_fuyao_credentials() -> bool:
    if _ensure_fuyao_env():
        return True
    try:
        for path in (str(FINANCIAL_API_PYTHON),):
            if path not in sys.path:
                sys.path.insert(0, path)
        from marketdb.credentials import resolve_endpoint_key  # type: ignore[import-not-found]

        return bool(resolve_endpoint_key("https://fuyao.aicubes.cn"))
    except Exception:
        return False


def _normalize_fuyao_bars(symbol: str, items: list[dict[str, Any]]) -> pd.DataFrame:
    if not items:
        return pd.DataFrame(columns=BAR_COLUMNS)
    rows: list[dict[str, Any]] = []
    for item in items:
        date_ms = item.get("date_ms")
        if date_ms is not None:
            dt = datetime.fromtimestamp(float(date_ms) / 1000.0, TIMEZONE).strftime("%Y-%m-%d")
        elif item.get("date"):
            dt = str(item["date"])[:10]
        else:
            continue
        open_p = item.get("open_price", item.get("open"))
        high_p = item.get("high_price", item.get("high"))
        low_p = item.get("low_price", item.get("low"))
        close_p = item.get("close_price", item.get("close"))
        if any(v is None for v in (open_p, high_p, low_p, close_p)):
            continue
        rows.append(
            {
                "ts_code": symbol,
                "trade_date": pd.Timestamp(dt),
                "open": float(open_p),
                "high": float(high_p),
                "low": float(low_p),
                "close": float(close_p),
                "volume": float(item.get("volume") or 0.0),
                "turnover": float(item.get("turnover") or item.get("amount") or 0.0),
            }
        )
    if not rows:
        return pd.DataFrame(columns=BAR_COLUMNS)
    frame = pd.DataFrame(rows, columns=BAR_COLUMNS)
    frame = frame.drop_duplicates(subset=["trade_date"]).sort_values("trade_date").reset_index(drop=True)
    return frame


def _merge_snapshot_into_bars(
    symbol: str,
    frame: pd.DataFrame,
    snapshot: dict[str, Any] | None,
) -> pd.DataFrame:
    """将当日真实实时快照合并到最新一根日 K 线中（不伪造数据，仅在有效快照存在时更新）。"""
    if not snapshot:
        return frame
    last_p = snapshot.get("last_price")
    open_p = snapshot.get("open_price")
    high_p = snapshot.get("high_price")
    low_p = snapshot.get("low_price")
    if any(v is None or float(v) <= 0 for v in (last_p, open_p, high_p, low_p)):
        return frame

    today = pd.Timestamp(datetime.now(TIMEZONE).strftime("%Y-%m-%d"))
    row = {
        "ts_code": symbol,
        "trade_date": today,
        "open": float(open_p),
        "high": float(high_p),
        "low": float(low_p),
        "close": float(last_p),
        "volume": float(snapshot.get("volume") or 0.0),
        "turnover": float(snapshot.get("turnover") or 0.0),
    }
    if frame.empty:
        return pd.DataFrame([row], columns=BAR_COLUMNS)

    out = frame.copy()
    out["trade_date"] = pd.to_datetime(out["trade_date"])
    if out["trade_date"].iloc[-1].normalize() == today:
        for col, val in row.items():
            out.loc[out.index[-1], col] = val
    elif out["trade_date"].iloc[-1].normalize() < today:
        out = pd.concat([out, pd.DataFrame([row], columns=BAR_COLUMNS)], ignore_index=True)
    return out.sort_values("trade_date").reset_index(drop=True)


class FuyaoMarketProvider:
    """基于仓库 financial_api (fuyao_client) 的同花顺真实行情适配器（绝不降级 Mock）。"""

    def __init__(
        self,
        *,
        cache_dir: Path = CACHE_DIR,
        cache_ttl_seconds: int = 1800,
        min_interval_seconds: float = 0.15,
        client_module: Any | None = None,
    ) -> None:
        self.cache_dir = cache_dir
        self.cache_ttl_seconds = cache_ttl_seconds
        self.min_interval_seconds = min_interval_seconds
        self._client_override = client_module
        self._last_call_ts = 0.0
        self._name_map = dict(PRESET_SYMBOLS)

    def _client(self):
        if self._client_override is not None:
            return self._client_override
        _ensure_fuyao_env()
        return _load_fuyao_client()

    def _throttle(self) -> None:
        elapsed = time.monotonic() - self._last_call_ts
        if elapsed < self.min_interval_seconds:
            time.sleep(self.min_interval_seconds - elapsed)
        self._last_call_ts = time.monotonic()

    def _cache_paths(self, kind: str, symbol: str, adjust: str, window_days: int) -> tuple[Path, Path]:
        safe = symbol.replace(".", "_")
        stem = f"{kind}_{safe}_{adjust}_{window_days}d"
        return self.cache_dir / f"{stem}.parquet", self.cache_dir / f"{stem}.meta.json"

    def _load_cache(
        self, kind: str, symbol: str, adjust: str, window_days: int
    ) -> tuple[pd.DataFrame, dict[str, Any]] | None:
        pq_path, meta_path = self._cache_paths(kind, symbol, adjust, window_days)
        if not pq_path.exists() or not meta_path.exists():
            return None
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            age = time.time() - float(meta.get("cached_ts", 0))
            if age > self.cache_ttl_seconds:
                return None
            frame = pd.read_parquet(pq_path)
            if "trade_date" in frame.columns:
                frame["trade_date"] = pd.to_datetime(frame["trade_date"])
            return frame, meta
        except Exception:
            return None

    def _save_cache(
        self, kind: str, symbol: str, adjust: str, window_days: int, frame: pd.DataFrame, meta: dict[str, Any]
    ) -> None:
        try:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
            pq_path, meta_path = self._cache_paths(kind, symbol, adjust, window_days)
            frame.to_parquet(pq_path, index=False)
            payload = {**meta, "cached_ts": time.time()}
            meta_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            return

    def search_symbols(self, query: str, limit: int = 10) -> list[dict[str, str]]:
        q = str(query or "").strip()
        if not q:
            return [
                {"ts_code": code, "name": name, "exchange": code.split(".")[-1]}
                for code, name in PRESET_SYMBOLS[:limit]
            ]
        if self._client_override is None and not has_fuyao_credentials():
            return []
        try:
            self._throttle()
            client = self._client()
            items = client.tickers_search(q, asset_type="a-share", limit=limit)
            results: list[dict[str, str]] = []
            for item in items:
                code = normalize_symbol(str(item.get("thscode") or item.get("ts_code") or ""))
                name = str(item.get("name") or code)
                self._name_map[code] = name
                results.append(
                    {"ts_code": code, "name": name, "exchange": str(item.get("exchange") or code.split(".")[-1])}
                )
            return results[:limit]
        except Exception:
            return []

    def get_realtime_snapshot(self, symbol: str) -> dict[str, Any] | None:
        norm_symbol = normalize_symbol(symbol)
        if self._client_override is None and not has_fuyao_credentials():
            return None
        try:
            self._throttle()
            client = self._client()
            items = client.prices_snapshot([norm_symbol])
            return items[0] if items else None
        except Exception:
            return None

    def get_daily_bars(
        self,
        symbol: str,
        *,
        window_days: int = 180,
        adjust: str = "forward",
        force_refresh: bool = False,
        include_snapshot: bool = True,
    ) -> MarketBarsResult:
        norm_symbol = normalize_symbol(symbol)
        norm_adjust = normalize_adjust(adjust)

        if not force_refresh:
            cached = self._load_cache("stock", norm_symbol, norm_adjust, window_days)
            if cached is not None:
                frame, meta = cached
                return MarketBarsResult(
                    symbol=norm_symbol,
                    name=str(meta.get("name") or self._name_map.get(norm_symbol, norm_symbol)),
                    adjust=norm_adjust,
                    bars=frame,
                    status=ProviderStatus.CACHE,
                    source_label="同花顺 Financial-API (本地缓存)",
                    data_timestamp=str(meta.get("data_timestamp") or ""),
                    fetched_at=str(meta.get("fetched_at") or now_shanghai_iso()),
                )

        if self._client_override is None and not has_fuyao_credentials():
            return MarketBarsResult(
                symbol=norm_symbol,
                name=self._name_map.get(norm_symbol, norm_symbol),
                adjust=norm_adjust,
                bars=pd.DataFrame(columns=BAR_COLUMNS),
                status=ProviderStatus.OFFLINE,
                source_label="同花顺 Financial-API (未配置 Key)",
                data_timestamp="",
                fetched_at=now_shanghai_iso(),
                message="未检测到 HITHINK_FINANCE_API_KEY，请在仓库根 .env 或环境变量中配置后重试。",
            )

        try:
            self._throttle()
            client = self._client()
            end_dt = datetime.now(TIMEZONE)
            start_dt = end_dt - timedelta(days=int(window_days))
            items = client.prices_historical(
                norm_symbol,
                int(start_dt.timestamp() * 1000),
                int(end_dt.timestamp() * 1000),
                interval="1d",
                adjust=norm_adjust,
            )
            frame = _normalize_fuyao_bars(norm_symbol, items)
            if include_snapshot and norm_adjust == "forward":
                snap = self.get_realtime_snapshot(norm_symbol)
                frame = _merge_snapshot_into_bars(norm_symbol, frame, snap)
            data_ts = frame["trade_date"].max().strftime("%Y-%m-%d") if not frame.empty else ""
            fetched = now_shanghai_iso()
            name = self._name_map.get(norm_symbol, norm_symbol)
            if not frame.empty:
                self._save_cache(
                    "stock",
                    norm_symbol,
                    norm_adjust,
                    window_days,
                    frame,
                    {"name": name, "data_timestamp": data_ts, "fetched_at": fetched},
                )
            return MarketBarsResult(
                symbol=norm_symbol,
                name=name,
                adjust=norm_adjust,
                bars=frame,
                status=ProviderStatus.ONLINE if not frame.empty else ProviderStatus.OFFLINE,
                source_label="同花顺 Financial-API (fuyao_client)",
                data_timestamp=data_ts,
                fetched_at=fetched,
                message="" if not frame.empty else "接口返回空 K 线。",
            )
        except Exception as exc:
            return MarketBarsResult(
                symbol=norm_symbol,
                name=self._name_map.get(norm_symbol, norm_symbol),
                adjust=norm_adjust,
                bars=pd.DataFrame(columns=BAR_COLUMNS),
                status=ProviderStatus.OFFLINE,
                source_label="同花顺 Financial-API (离线)",
                data_timestamp="",
                fetched_at=now_shanghai_iso(),
                message=f"同花顺接口请求失败: {exc}",
            )

    def get_index_daily_bars(
        self,
        index_code: str = "000300.SH",
        *,
        window_days: int = 180,
        force_refresh: bool = False,
    ) -> MarketBarsResult:
        norm_code = normalize_symbol(index_code)
        if not force_refresh:
            cached = self._load_cache("index", norm_code, "none", window_days)
            if cached is not None:
                frame, meta = cached
                return MarketBarsResult(
                    symbol=norm_code,
                    name=str(meta.get("name") or norm_code),
                    adjust="none",
                    bars=frame,
                    status=ProviderStatus.CACHE,
                    source_label="同花顺指数日线 (本地缓存)",
                    data_timestamp=str(meta.get("data_timestamp") or ""),
                    fetched_at=str(meta.get("fetched_at") or now_shanghai_iso()),
                )

        if self._client_override is None and not has_fuyao_credentials():
            return MarketBarsResult(
                symbol=norm_code,
                name=norm_code,
                adjust="none",
                bars=pd.DataFrame(columns=BAR_COLUMNS),
                status=ProviderStatus.OFFLINE,
                source_label="同花顺指数日线 (未配置 Key)",
                data_timestamp="",
                fetched_at=now_shanghai_iso(),
                message="未检测到 HITHINK_FINANCE_API_KEY。",
            )

        try:
            self._throttle()
            client = self._client()
            end_dt = datetime.now(TIMEZONE)
            start_dt = end_dt - timedelta(days=int(window_days))
            items = client.index_prices_historical(
                norm_code,
                int(start_dt.timestamp() * 1000),
                int(end_dt.timestamp() * 1000),
                interval="1d",
            )
            frame = _normalize_fuyao_bars(norm_code, items)
            data_ts = frame["trade_date"].max().strftime("%Y-%m-%d") if not frame.empty else ""
            fetched = now_shanghai_iso()
            if not frame.empty:
                self._save_cache(
                    "index",
                    norm_code,
                    "none",
                    window_days,
                    frame,
                    {"name": norm_code, "data_timestamp": data_ts, "fetched_at": fetched},
                )
            return MarketBarsResult(
                symbol=norm_code,
                name=norm_code,
                adjust="none",
                bars=frame,
                status=ProviderStatus.ONLINE if not frame.empty else ProviderStatus.OFFLINE,
                source_label="同花顺指数日线 (fuyao_client)",
                data_timestamp=data_ts,
                fetched_at=fetched,
                message="" if not frame.empty else "指数接口返回空 K 线。",
            )
        except Exception as exc:
            return MarketBarsResult(
                symbol=norm_code,
                name=norm_code,
                adjust="none",
                bars=pd.DataFrame(columns=BAR_COLUMNS),
                status=ProviderStatus.OFFLINE,
                source_label="同花顺指数日线 (离线)",
                data_timestamp="",
                fetched_at=now_shanghai_iso(),
                message=f"同花顺指数接口请求失败: {exc}",
            )

    def get_market_sentiment(self, trade_date: str | None = None) -> MarketSentiment:
        if self._client_override is None and not has_fuyao_credentials():
            return MarketSentiment(
                trade_date=trade_date or datetime.now(TIMEZONE).strftime("%Y-%m-%d"),
                limit_up_count=0,
                limit_down_count=0,
                limit_break_count=0,
                seal_rate=0.0,
                max_lianban=0,
                benchmark_code="000300.SH",
                benchmark_change_pct=0.0,
                regime="离线",
                status=ProviderStatus.OFFLINE,
                data_timestamp="",
                note="未检测到 HITHINK_FINANCE_API_KEY。",
            )
        try:
            self._throttle()
            client = self._client()
            stats = client.special_data_limit_up_statistics(date=trade_date) or {}
            lu = int(stats.get("limit_up_stock_count") or stats.get("limit_up_count") or 0)
            lb = int(stats.get("open_stock_count") or stats.get("limit_break_count") or 0)
            if stats.get("seal_rate") is not None:
                seal_rate = float(stats["seal_rate"])
            else:
                seal_rate = float(lu / (lu + lb)) if (lu + lb) > 0 else 0.0

            exact_boards = stats.get("exact_boards") or []
            max_board = max(
                (int(b.get("board_num") or 0) for b in exact_boards if int(b.get("stock_count") or 0) > 0),
                default=(1 if lu > 0 else 0),
            )
            if max_board == 0 and stats.get("max_consecutive_boards"):
                max_board = int(stats["max_consecutive_boards"])

            # 跌停家数来自同花顺跌停池 pagination.total（上游参数为 date_ms）
            ld = 0
            try:
                self._throttle()
                date_ms = (
                    int(datetime.strptime(trade_date, "%Y-%m-%d").replace(tzinfo=TIMEZONE).timestamp() * 1000)
                    if trade_date
                    else None
                )
                ld_resp = client.special_data_limit_down_pool(date_ms=date_ms, page=1, size=1) or {}
                pagination = ld_resp.get("pagination") or {}
                ld = int(pagination.get("total") or len(ld_resp.get("item") or []))
            except Exception:
                ld = int(stats.get("limit_down_count") or 0)

            idx_change = 0.0
            try:
                self._throttle()
                snap = client.index_prices_snapshot(["000300.SH"])
                if snap:
                    last_p = float(snap[0].get("last_price") or snap[0].get("close_price") or 0.0)
                    prev_p = float(snap[0].get("prev_price") or snap[0].get("pre_close") or 0.0)
                    if prev_p > 0 and last_p > 0:
                        idx_change = (last_p - prev_p) / prev_p
            except Exception:
                idx_change = 0.0

            if lu >= 50 and ld <= 20 and idx_change >= -0.005:
                regime = "进攻"
            elif ld >= 30 or idx_change <= -0.012:
                regime = "防守"
            else:
                regime = "震荡"

            dt_str = str(stats.get("trade_date") or trade_date or datetime.now(TIMEZONE).strftime("%Y-%m-%d"))
            return MarketSentiment(
                trade_date=dt_str,
                limit_up_count=lu,
                limit_down_count=ld,
                limit_break_count=lb,
                seal_rate=round(seal_rate, 4),
                max_lianban=max_board,
                benchmark_code="000300.SH",
                benchmark_change_pct=round(idx_change, 4),
                regime=regime,
                status=ProviderStatus.ONLINE,
                data_timestamp=now_shanghai_iso(),
                note="来自同花顺 Financial-API 涨停统计、跌停池与沪深300快照。",
            )
        except Exception as exc:
            return MarketSentiment(
                trade_date=trade_date or datetime.now(TIMEZONE).strftime("%Y-%m-%d"),
                limit_up_count=0,
                limit_down_count=0,
                limit_break_count=0,
                seal_rate=0.0,
                max_lianban=0,
                benchmark_code="000300.SH",
                benchmark_change_pct=0.0,
                regime="离线",
                status=ProviderStatus.OFFLINE,
                data_timestamp="",
                note=f"同花顺情绪接口请求失败: {exc}",
            )
