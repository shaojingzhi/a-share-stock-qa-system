from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import time
from typing import Any, cast

import pandas as pd


try:
    import akshare as ak
except Exception:
    ak = None


@dataclass
class StockSnapshot:
    symbol: str
    company_name: str
    price: float
    change_pct: float
    pe_ratio: float
    pb_ratio: float
    roe: float
    revenue_growth: float
    ma5: float
    ma20: float
    rsi: float
    timestamp: str


class AkshareStockDataProvider:
    def __init__(self, allow_mock_data: bool = False) -> None:
        self.allow_mock_data = allow_mock_data
        self._spot_cache: tuple[float, pd.DataFrame] | None = None
        self._spot_cache_ttl_seconds = 15.0
        self._spot_retry_attempts = 3

    def get_snapshot(self, symbol: str) -> StockSnapshot:
        if ak is None:
            if self.allow_mock_data:
                return self._mock_snapshot(symbol)
            raise RuntimeError("AkShare 不可用，请先安装依赖或开启 allow_mock_data。")

        try:
            spot_row = self._get_spot_row(symbol)
            history_df = self._get_history(symbol)
            price = self._to_float(spot_row.get("最新价"), 0.0)
            change_pct = self._to_float(spot_row.get("涨跌幅"), 0.0)
            pe_ratio = self._to_float(spot_row.get("市盈率-动态"), 0.0)
            pb_ratio = self._to_float(spot_row.get("市净率"), 0.0)
            company_name = str(spot_row.get("名称", symbol))
            roe, revenue_growth = self._get_financial_metrics(symbol)
            ma5, ma20, rsi = self._get_technical_metrics(history_df, price)
            return StockSnapshot(
                symbol=symbol,
                company_name=company_name,
                price=price,
                change_pct=change_pct,
                pe_ratio=pe_ratio,
                pb_ratio=pb_ratio,
                roe=roe,
                revenue_growth=revenue_growth,
                ma5=ma5,
                ma20=ma20,
                rsi=rsi,
                timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            )
        except ValueError:
            raise
        except RuntimeError:
            if self.allow_mock_data:
                return self._mock_snapshot(symbol)
            raise

    def build_fundamental_summary(self, snapshot: StockSnapshot) -> str:
        return (
            f"{snapshot.company_name} 当前股价约 {snapshot.price:.2f} 元，"
            f"动态市盈率 {snapshot.pe_ratio:.2f}，市净率 {snapshot.pb_ratio:.2f}，"
            f"估算 ROE {snapshot.roe:.2f}%，营收增速约 {snapshot.revenue_growth:.2f}%。"
        )

    def build_technical_summary(self, snapshot: StockSnapshot) -> str:
        trend = "偏强" if snapshot.ma5 >= snapshot.ma20 else "偏弱"
        return (
            f"技术面上，5 日均线 {snapshot.ma5:.2f}，20 日均线 {snapshot.ma20:.2f}，"
            f"RSI {snapshot.rsi:.2f}，短线趋势 {trend}，当日涨跌幅 {snapshot.change_pct:.2f}%。"
        )

    def get_recent_news(self, symbol: str, limit: int = 5) -> list[dict[str, str]]:
        safe_limit = max(1, min(int(limit), 10))
        if ak is None:
            return []

        ak_client = cast(Any, ak)
        try:
            news_df = ak_client.stock_news_em(symbol=symbol)
        except Exception:
            return []

        if news_df is None or getattr(news_df, "empty", True):
            return []

        rows: list[dict[str, str]] = []
        seen_links: set[str] = set()
        for _, row in news_df.head(safe_limit * 2).iterrows():
            title = str(row.get("新闻标题", "")).strip()
            content = str(row.get("新闻内容", "")).strip()
            published_at = str(row.get("发布时间", "")).strip()
            source = str(row.get("文章来源", "东方财富新闻")).strip() or "东方财富新闻"
            link = str(row.get("新闻链接", "")).strip()
            if not title:
                continue
            if link and link in seen_links:
                continue
            if link:
                seen_links.add(link)
            rows.append(
                {
                    "title": title,
                    "content": content,
                    "published_at": published_at,
                    "source": source,
                    "link": link,
                }
            )
            if len(rows) >= safe_limit:
                break
        return rows

    def get_recent_announcements(self, symbol: str, limit: int = 5) -> list[dict[str, str]]:
        safe_limit = max(1, min(int(limit), 10))
        if ak is None:
            return []

        ak_client = cast(Any, ak)
        try:
            notice_df = ak_client.stock_individual_notice_report(security=symbol)
        except Exception:
            return []

        if notice_df is None or getattr(notice_df, "empty", True):
            return []

        rows: list[dict[str, str]] = []
        for _, row in notice_df.head(safe_limit).iterrows():
            title = str(row.get("公告标题", "")).strip()
            if not title:
                continue
            rows.append(
                {
                    "title": title,
                    "announcement_type": str(row.get("公告类型", "")).strip(),
                    "published_at": str(row.get("公告日期", "")).strip(),
                    "source": "公司公告",
                    "link": str(row.get("网址", "")).strip(),
                }
            )
            if len(rows) >= safe_limit:
                break
        return rows

    def _get_spot_row(self, symbol: str) -> pd.Series:
        ak_client = cast(Any, ak)
        last_error: Exception | None = None

        for _ in range(self._spot_retry_attempts):
            try:
                spot_df = self._get_cached_or_fetch_spot_df(ak_client)
                row = self._extract_spot_row(spot_df, symbol)
                if row is not None:
                    return row
                break
            except Exception as exc:
                last_error = exc
                self._spot_cache = None
                time.sleep(0.3)

        fallback_row = self._get_single_symbol_spot_row(ak_client, symbol)
        if fallback_row is not None:
            return fallback_row

        if isinstance(last_error, ValueError):
            raise last_error
        if last_error is not None:
            raise RuntimeError("AkShare 行情接口调用失败，请稍后重试。") from last_error
        raise RuntimeError("AkShare 行情接口调用失败，请稍后重试。")

    def _get_cached_or_fetch_spot_df(self, ak_client: Any) -> pd.DataFrame:
        now = time.monotonic()
        if self._spot_cache is not None:
            cached_at, cached_df = self._spot_cache
            if now - cached_at <= self._spot_cache_ttl_seconds:
                return cached_df

        spot_df = ak_client.stock_zh_a_spot_em()
        if "代码" not in spot_df.columns:
            raise RuntimeError("AkShare 行情接口返回了无法识别的数据格式。")
        normalized = spot_df.copy()
        normalized["代码"] = normalized["代码"].astype(str).str.zfill(6)
        self._spot_cache = (now, normalized)
        return normalized

    @staticmethod
    def _extract_spot_row(spot_df: pd.DataFrame, symbol: str) -> pd.Series | None:
        matches = spot_df.loc[spot_df["代码"] == symbol]
        if matches.empty:
            return None
        return matches.iloc[0]

    def _get_single_symbol_spot_row(self, ak_client: Any, symbol: str) -> pd.Series | None:
        bid_ask_df = None
        try:
            bid_ask_df = ak_client.stock_bid_ask_em(symbol=symbol)
        except Exception:
            bid_ask_df = None

        info_df = None
        try:
            info_df = ak_client.stock_individual_info_em(symbol=symbol)
        except Exception:
            info_df = None

        row = self._compose_single_symbol_row(symbol, bid_ask_df, info_df)
        return row

    def _compose_single_symbol_row(self, symbol: str, bid_ask_df: Any, info_df: Any) -> pd.Series | None:
        mapped: dict[str, Any] = {"代码": symbol, "名称": symbol, "最新价": 0.0, "涨跌幅": 0.0, "市盈率-动态": 0.0, "市净率": 0.0}

        bid_ask_map = self._normalize_key_value_df(bid_ask_df)
        if bid_ask_map:
            mapped["最新价"] = self._to_float(bid_ask_map.get("最新"), 0.0)
            mapped["涨跌幅"] = self._to_float(bid_ask_map.get("涨幅"), 0.0)
            mapped["名称"] = str(bid_ask_map.get("名称", mapped["名称"]))

        info_map = self._normalize_key_value_df(info_df)
        if info_map:
            mapped["名称"] = str(info_map.get("股票简称", mapped["名称"]))
            mapped["最新价"] = self._to_float(info_map.get("最新"), mapped["最新价"])

        if mapped["最新价"] <= 0:
            return None
        return pd.Series(mapped)

    @staticmethod
    def _normalize_key_value_df(frame: Any) -> dict[str, Any]:
        if frame is None or getattr(frame, "empty", True):
            return {}
        columns = list(getattr(frame, "columns", []))
        if len(columns) < 2:
            return {}
        key_col, value_col = columns[0], columns[1]
        data: dict[str, Any] = {}
        for _, row in frame.iterrows():
            key = str(row.get(key_col, "")).strip()
            if not key:
                continue
            data[key] = row.get(value_col)
        return data

    def _get_history(self, symbol: str) -> pd.DataFrame:
        ak_client = cast(Any, ak)
        try:
            history_df = ak_client.stock_zh_a_hist(symbol=symbol, period="daily", adjust="qfq")
        except Exception as exc:
            raise RuntimeError("AkShare 历史行情获取失败，请稍后重试。") from exc

        if history_df.empty or "收盘" not in history_df.columns:
            raise RuntimeError(f"股票 {symbol} 缺少可用的历史行情数据。")
        return history_df

    def _get_financial_metrics(self, symbol: str) -> tuple[float, float]:
        if ak is None:
            return 0.0, 0.0

        try:
            indicator_df = ak.stock_financial_analysis_indicator(symbol=symbol)
        except Exception:
            return 0.0, 0.0

        if indicator_df.empty:
            return 0.0, 0.0

        latest_row = indicator_df.sort_values(by="日期").iloc[-1]
        roe = self._extract_indicator_value(latest_row, ["净资产收益率", "ROE"])
        revenue_growth = self._extract_indicator_value(latest_row, ["主营业务收入增长率", "营业收入增长率", "营收增长率"])
        return roe, revenue_growth

    def _get_technical_metrics(self, history_df: pd.DataFrame, current_price: float) -> tuple[float, float, float]:
        closes = cast(Any, history_df["收盘"].dropna().astype(float))
        if closes.empty:
            raise RuntimeError("历史行情中缺少有效收盘价，无法生成技术面摘要。")

        ma5 = self._rolling_mean(closes, 5, current_price)
        ma20 = self._rolling_mean(closes, 20, current_price)
        rsi = self._calculate_rsi(closes)
        return ma5, ma20, rsi

    def _mock_snapshot(self, symbol: str) -> StockSnapshot:
        return StockSnapshot(
            symbol=symbol,
            company_name=f"示例股票 {symbol}",
            price=12.36,
            change_pct=1.82,
            pe_ratio=18.5,
            pb_ratio=2.4,
            roe=13.2,
            revenue_growth=11.8,
            ma5=12.10,
            ma20=11.76,
            rsi=58.4,
            timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        )

    @staticmethod
    def _to_float(value: Any, default: float) -> float:
        if isinstance(value, (int, float, str)):
            try:
                return float(value)
            except ValueError:
                return default
        return default

    def _extract_indicator_value(self, row: pd.Series, candidates: list[str]) -> float:
        for column in row.index:
            normalized = str(column).replace(" ", "")
            if any(candidate in normalized for candidate in candidates):
                return self._to_float(row.get(column), 0.0)
        return 0.0

    @staticmethod
    def _rolling_mean(values: Any, window: int, default: float) -> float:
        if len(values) < window:
            return float(values.iloc[-1]) if not values.empty else default
        return float(values.tail(window).mean())

    @staticmethod
    def _calculate_rsi(closes: Any, period: int = 14) -> float:
        if len(closes) <= period:
            return 50.0

        delta = closes.diff().dropna()
        gains = delta.clip(lower=0)
        losses = -delta.clip(upper=0)
        avg_gain = gains.tail(period).mean()
        avg_loss = losses.tail(period).mean()

        if avg_loss == 0:
            return 100.0 if avg_gain > 0 else 50.0

        relative_strength = avg_gain / avg_loss
        return float(100 - (100 / (1 + relative_strength)))
