from __future__ import annotations

import json
from pathlib import Path

from app.services.data_provider import AkshareStockDataProvider


class BacktestService:
    def __init__(self, store_path: str, data_provider: AkshareStockDataProvider) -> None:
        self.store_path = Path(store_path)
        self.data_provider = data_provider

    def summarize(self) -> dict:
        records = self._load_records()
        if not records:
            return {
                "status": "empty",
                "sample_size": 0,
                "win_rate": 0.0,
                "average_return": 0.0,
                "drawdown_proxy": 0.0,
                "notes": ["暂无推荐记录，无法生成 MVP 回测汇总。"],
                "records": [],
            }

        results = []
        for record in records:
            try:
                snapshot = self.data_provider.get_snapshot(str(record["symbol"]))
                entry_price = float(record.get("entry_price", 0.0))
                if entry_price <= 0:
                    continue
                current_price = float(snapshot.price)
                action = str(record.get("recommendation", "watch"))
                if action == "watch":
                    results.append(
                        {
                            "symbol": record["symbol"],
                            "recommendation": action,
                            "entry_price": entry_price,
                            "current_price": current_price,
                            "realized_return": 0.0,
                        }
                    )
                    continue
                raw_return = (current_price - entry_price) / entry_price
                realized_return = -raw_return if action == "sell" else raw_return
                results.append(
                    {
                        "symbol": record["symbol"],
                        "recommendation": action,
                        "entry_price": entry_price,
                        "current_price": current_price,
                        "realized_return": round(realized_return, 4),
                    }
                )
            except Exception:
                continue

        if not results:
            return {
                "status": "empty",
                "sample_size": 0,
                "win_rate": 0.0,
                "average_return": 0.0,
                "drawdown_proxy": 0.0,
                "notes": ["推荐记录存在，但缺少可用的入场价格或当前价格。"],
                "records": [],
            }

        returns = [item["realized_return"] for item in results]
        wins = sum(1 for value in returns if value > 0)
        return {
            "status": "ok",
            "sample_size": len(results),
            "win_rate": round(wins / len(results), 4),
            "average_return": round(sum(returns) / len(results), 4),
            "drawdown_proxy": round(min(returns), 4),
            "notes": [
                "当前为 MVP 级回测汇总，使用记录时价格与当前价格计算收益代理。",
                "正式回测仍需使用严格时序数据、持有周期和交易成本模型。",
            ],
            "records": results[:20],
        }

    def _load_records(self) -> list[dict]:
        if not self.store_path.exists():
            return []
        items = []
        for line in self.store_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                items.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        return items
