"""PulseN 数据接入抽象层：直接复用 financial_api (fuyao_client) + 确定性 Mock 兜底。

遵循规范：
1. 业务层只依赖 MarketDataProvider / TradeProvider 协议，不耦合具体 SDK 细节。
2. 密钥仅从环境变量 / 根 .env / 同花顺用户凭据文件读取，绝不硬编码或打印。
3. 不修改 financial_api/ 内任何文件。
4. 数据源不可用时明确返回 MOCK / OFFLINE / DELAYED 状态，不伪造实时行情。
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

import numpy as np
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


class MockMarketProvider:
    """确定性离线示例数据提供者：用于测试与无 Key 时的安全演示。"""

    def __init__(self) -> None:
        self._names = dict(PRESET_SYMBOLS)

    def search_symbols(self, query: str, limit: int = 10) -> list[dict[str, str]]:
        q = str(query or "").strip().upper()
        hits = []
        for code, name in PRESET_SYMBOLS:
            if not q or q in code.upper() or q in name:
                hits.append({"ts_code": code, "name": name, "exchange": code.split(".")[-1]})
        return hits[:limit]

    def get_daily_bars(
        self,
        symbol: str,
        *,
        window_days: int = 180,
        adjust: str = "forward",
        force_refresh: bool = False,
    ) -> MarketBarsResult:
        del force_refresh
        norm_symbol = normalize_symbol(symbol)
        norm_adjust = normalize_adjust(adjust)
        periods = max(60, min(int(window_days * 0.68), 240))
        dates = pd.bdate_range(end=pd.Timestamp("2026-12-18"), periods=periods)

        # 生成确定性的 N 字结构行情：起涨(A->B) -> 缩量回踩(B->C) -> 放量接力突破(C->D)
        seed = sum(ord(ch) for ch in norm_symbol) % 97
        rng = np.random.default_rng(seed)
        base = 20.0 + (seed % 40)

        closes: list[float] = []
        volumes: list[float] = []
        for i in range(periods):
            phase = i / max(periods - 1, 1)
            if phase < 0.30:
                trend = base * (1.0 + 0.06 * np.sin(phase * 10))
                vol = 1.0e6
            elif phase < 0.58:
                # 第一波拉升 A -> B
                t = (phase - 0.30) / 0.28
                trend = base * (1.0 + 0.32 * t)
                vol = 1.7e6 * (1.0 + 0.3 * t)
            elif phase < 0.78:
                # 缩量回踩接力位 B -> C
                t = (phase - 0.58) / 0.20
                trend = base * (1.32 - 0.14 * t)
                vol = 0.85e6 * (1.0 - 0.25 * t)
            else:
                # 再次启动 C -> D
                t = (phase - 0.78) / 0.22
                trend = base * (1.18 + 0.22 * t)
                vol = 1.95e6 * (1.0 + 0.25 * t)
            noise = float(rng.normal(0.0, base * 0.008))
            closes.append(round(max(trend + noise, 1.0), 2))
            volumes.append(round(max(vol * float(rng.uniform(0.85, 1.18)), 1e4), 0))

        opens = [closes[0]] + [round(closes[i - 1] * float(rng.uniform(0.992, 1.008)), 2) for i in range(1, periods)]
        highs = [round(max(opens[i], closes[i]) * float(rng.uniform(1.004, 1.024)), 2) for i in range(periods)]
        lows = [round(min(opens[i], closes[i]) * float(rng.uniform(0.976, 0.996)), 2) for i in range(periods)]
        turnovers = [round(closes[i] * volumes[i], 2) for i in range(periods)]

        bars = pd.DataFrame(
            {
                "ts_code": [norm_symbol] * periods,
                "trade_date": dates,
                "open": opens,
                "high": highs,
                "low": lows,
                "close": closes,
                "volume": volumes,
                "turnover": turnovers,
            },
            columns=BAR_COLUMNS,
        )
        return MarketBarsResult(
            symbol=norm_symbol,
            name=self._names.get(norm_symbol, norm_symbol),
            adjust=norm_adjust,
            bars=bars,
            status=ProviderStatus.MOCK,
            source_label="Mock 确定性示例",
            data_timestamp=dates[-1].strftime("%Y-%m-%d"),
            fetched_at=now_shanghai_iso(),
            message="当前为离线 Mock 示例数据，非真实实时行情。",
        )

    def get_index_daily_bars(
        self,
        index_code: str = "000300.SH",
        *,
        window_days: int = 180,
        force_refresh: bool = False,
    ) -> MarketBarsResult:
        res = self.get_daily_bars(index_code, window_days=window_days, adjust="none", force_refresh=force_refresh)
        bars = res.bars.copy()
        # 基准波动更平缓，便于计算个股相对强弱
        bars["close"] = 3800.0 + (bars["close"] - bars["close"].iloc[0]) * 18.0
        bars["open"] = bars["close"].shift(1).fillna(bars["close"])
        bars["high"] = bars[["open", "close"]].max(axis=1) * 1.008
        bars["low"] = bars[["open", "close"]].min(axis=1) * 0.992
        return MarketBarsResult(
            symbol=res.symbol,
            name="沪深300(Mock)",
            adjust="none",
            bars=bars,
            status=ProviderStatus.MOCK,
            source_label="Mock 基准指数",
            data_timestamp=res.data_timestamp,
            fetched_at=res.fetched_at,
            message=res.message,
        )

    def get_market_sentiment(self, trade_date: str | None = None) -> MarketSentiment:
        dt = trade_date or "2026-12-18"
        return MarketSentiment(
            trade_date=dt,
            limit_up_count=62,
            limit_down_count=9,
            limit_break_count=18,
            seal_rate=0.775,
            max_lianban=5,
            benchmark_code="000300.SH",
            benchmark_change_pct=0.0086,
            regime="进攻",
            status=ProviderStatus.MOCK,
            data_timestamp=dt,
            note="Mock 示例情绪数据（未连接线上行情）。",
        )


class FuyaoMarketProvider:
    """基于仓库 financial_api (fuyao_client) 的同花顺数据适配器，附带本地缓存与降级保护。"""

    def __init__(
        self,
        *,
        cache_dir: Path = CACHE_DIR,
        cache_ttl_seconds: int = 1800,
        min_interval_seconds: float = 0.15,
        fallback_to_mock: bool = True,
        client_module: Any | None = None,
    ) -> None:
        self.cache_dir = cache_dir
        self.cache_ttl_seconds = cache_ttl_seconds
        self.min_interval_seconds = min_interval_seconds
        self.fallback_to_mock = fallback_to_mock
        self._client_override = client_module
        self._mock = MockMarketProvider()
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
            return [{"ts_code": code, "name": name, "exchange": code.split(".")[-1]} for code, name in PRESET_SYMBOLS[:limit]]
        if self._client_override is None and not has_fuyao_credentials():
            return self._mock.search_symbols(q, limit=limit)
        try:
            self._throttle()
            client = self._client()
            items = client.tickers_search(q, asset_type="a-share", limit=limit)
            results: list[dict[str, str]] = []
            for item in items:
                code = normalize_symbol(str(item.get("thscode") or item.get("ts_code") or ""))
                name = str(item.get("name") or code)
                self._name_map[code] = name
                results.append({"ts_code": code, "name": name, "exchange": str(item.get("exchange") or code.split(".")[-1])})
            return results[:limit]
        except Exception:
            return self._mock.search_symbols(q, limit=limit)

    def get_daily_bars(
        self,
        symbol: str,
        *,
        window_days: int = 180,
        adjust: str = "forward",
        force_refresh: bool = False,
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
            if self.fallback_to_mock:
                return self._mock.get_daily_bars(norm_symbol, window_days=window_days, adjust=norm_adjust)
            return MarketBarsResult(
                symbol=norm_symbol,
                name=self._name_map.get(norm_symbol, norm_symbol),
                adjust=norm_adjust,
                bars=pd.DataFrame(columns=BAR_COLUMNS),
                status=ProviderStatus.OFFLINE,
                source_label="同花顺 Financial-API (未配置 Key)",
                data_timestamp="",
                fetched_at=now_shanghai_iso(),
                message="未检测到 HITHINK_FINANCE_API_KEY。",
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
            if self.fallback_to_mock:
                mock_res = self._mock.get_daily_bars(norm_symbol, window_days=window_days, adjust=norm_adjust)
                return MarketBarsResult(
                    symbol=mock_res.symbol,
                    name=mock_res.name,
                    adjust=mock_res.adjust,
                    bars=mock_res.bars,
                    status=ProviderStatus.MOCK,
                    source_label="Mock 降级（同花顺接口暂不可用）",
                    data_timestamp=mock_res.data_timestamp,
                    fetched_at=mock_res.fetched_at,
                    message=f"线上请求失败已降级 Mock: {exc}",
                )
            return MarketBarsResult(
                symbol=norm_symbol,
                name=self._name_map.get(norm_symbol, norm_symbol),
                adjust=norm_adjust,
                bars=pd.DataFrame(columns=BAR_COLUMNS),
                status=ProviderStatus.OFFLINE,
                source_label="同花顺 Financial-API (离线)",
                data_timestamp="",
                fetched_at=now_shanghai_iso(),
                message=str(exc),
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
            return self._mock.get_index_daily_bars(norm_code, window_days=window_days)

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
            )
        except Exception as exc:
            if self.fallback_to_mock:
                return self._mock.get_index_daily_bars(norm_code, window_days=window_days)
            return MarketBarsResult(
                symbol=norm_code,
                name=norm_code,
                adjust="none",
                bars=pd.DataFrame(columns=BAR_COLUMNS),
                status=ProviderStatus.OFFLINE,
                source_label="同花顺指数日线 (离线)",
                data_timestamp="",
                fetched_at=now_shanghai_iso(),
                message=str(exc),
            )

    def get_market_sentiment(self, trade_date: str | None = None) -> MarketSentiment:
        if self._client_override is None and not has_fuyao_credentials():
            return self._mock.get_market_sentiment(trade_date)
        try:
            self._throttle()
            client = self._client()
            stats = client.special_data_limit_up_statistics(date=trade_date) or {}
            # 兼容上游字段：不同交易日/非交易日可能返回空字典或嵌套 summary
            summary = stats.get("summary") if isinstance(stats.get("summary"), dict) else stats
            lu = int(summary.get("limit_up_count") or summary.get("limit_up") or 0)
            ld = int(summary.get("limit_down_count") or summary.get("limit_down") or 0)
            lb = int(summary.get("limit_break_count") or summary.get("bomb_count") or 0)
            max_board = int(summary.get("max_consecutive_boards") or summary.get("max_lianban") or 0)
            seal_rate = float(lu / (lu + lb)) if (lu + lb) > 0 else 0.0

            idx_change = 0.0
            try:
                snap = client.index_prices_snapshot(["000300.SH"])
                if snap:
                    last_p = float(snap[0].get("last_price") or snap[0].get("close_price") or 0.0)
                    prev_p = float(snap[0].get("prev_price") or snap[0].get("pre_close") or 0.0)
                    if prev_p > 0 and last_p > 0:
                        idx_change = (last_p - prev_p) / prev_p
            except Exception:
                idx_change = 0.0

            if lu >= 50 and ld <= 15 and idx_change >= -0.003:
                regime = "进攻"
            elif ld >= 30 or idx_change <= -0.012:
                regime = "防守"
            else:
                regime = "震荡"

            dt_str = str(summary.get("trade_date") or trade_date or datetime.now(TIMEZONE).strftime("%Y-%m-%d"))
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
                note="来自同花顺 Financial-API 涨停统计与指数快照。",
            )
        except Exception as exc:
            if self.fallback_to_mock:
                mock_s = self._mock.get_market_sentiment(trade_date)
                return MarketSentiment(
                    trade_date=mock_s.trade_date,
                    limit_up_count=mock_s.limit_up_count,
                    limit_down_count=mock_s.limit_down_count,
                    limit_break_count=mock_s.limit_break_count,
                    seal_rate=mock_s.seal_rate,
                    max_lianban=mock_s.max_lianban,
                    benchmark_code=mock_s.benchmark_code,
                    benchmark_change_pct=mock_s.benchmark_change_pct,
                    regime=mock_s.regime,
                    status=ProviderStatus.MOCK,
                    data_timestamp=mock_s.data_timestamp,
                    note=f"线上情绪接口暂不可用，已降级 Mock: {exc}",
                )
            return MarketSentiment(
                trade_date=trade_date or datetime.now(TIMEZONE).strftime("%Y-%m-%d"),
                limit_up_count=0,
                limit_down_count=0,
                limit_break_count=0,
                seal_rate=0.0,
                max_lianban=0,
                benchmark_code="000300.SH",
                benchmark_change_pct=0.0,
                regime="未知",
                status=ProviderStatus.OFFLINE,
                data_timestamp="",
                note=str(exc),
            )
