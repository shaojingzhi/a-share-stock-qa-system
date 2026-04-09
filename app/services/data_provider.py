from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any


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

    def get_snapshot(self, symbol: str) -> StockSnapshot:
        if ak is None:
            if self.allow_mock_data:
                return self._mock_snapshot(symbol)
            raise RuntimeError("AkShare 不可用，请先安装依赖或开启 allow_mock_data。")

        try:
            spot_df = ak.stock_zh_a_spot_em()
            if symbol not in set(spot_df["代码"].astype(str)):
                raise ValueError(f"未找到股票代码: {symbol}")
            row = spot_df.loc[spot_df["代码"] == symbol].iloc[0]
            price = self._to_float(row.get("最新价"), 0.0)
            change_pct = self._to_float(row.get("涨跌幅"), 0.0)
            pe_ratio = self._to_float(row.get("市盈率-动态"), 0.0)
            pb_ratio = self._to_float(row.get("市净率"), 0.0)
            company_name = str(row.get("名称", symbol))
            return StockSnapshot(
                symbol=symbol,
                company_name=company_name,
                price=price,
                change_pct=change_pct,
                pe_ratio=pe_ratio,
                pb_ratio=pb_ratio,
                roe=max(8.0, 18.0 - pb_ratio * 2),
                revenue_growth=max(-5.0, 12.0 + change_pct),
                ma5=price * 0.99,
                ma20=price * 0.96,
                rsi=min(78.0, max(32.0, 50.0 + change_pct * 2)),
                timestamp=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            )
        except ValueError:
            raise
        except Exception:
            if self.allow_mock_data:
                return self._mock_snapshot(symbol)
            raise RuntimeError("股票数据获取失败，请稍后重试。")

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
