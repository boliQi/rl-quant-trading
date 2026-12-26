"""Use synthetic quotes for Playwright. Only run from studio-ui after a production build."""

from pathlib import Path
import sys
import tempfile
from datetime import datetime
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))


def main():
    from fixtures_market import NOW, seed
    from rl_quant_trading.studio.engine import calculate
    from rl_quant_trading.studio.forward import freeze
    from rl_quant_trading.studio.events import evidence
    from rl_quant_trading.studio.agenda import item
    from rl_quant_trading.studio.industry import sources
    from rl_quant_trading.studio.markets import MARKETS
    from rl_quant_trading.studio.net import Client
    from rl_quant_trading.studio.plans import defaults, allocate
    from rl_quant_trading.studio.server import Service
    from rl_quant_trading.studio.store import Store

    def forbid(*args, **kwargs):
        raise AssertionError("Remote feeds disabled for isolated browser tests")

    Client.get = forbid

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return NOW.astimezone(tz) if tz else NOW.replace(tzinfo=None)

    with (
        tempfile.TemporaryDirectory(prefix="studio-browser-") as folder,
        patch("rl_quant_trading.studio.store.stamp", return_value=NOW.isoformat()),
        patch("rl_quant_trading.studio.views.datetime", Clock),
        patch("rl_quant_trading.studio.forward.datetime", Clock),
    ):
        db = Store(folder)
        sample = {
            "key": "copper",
            "name": "示例铜价",
            "caption": "电解铜（模拟）",
            "group": "工业金属",
            "unit": "美元/吨",
            "frequency": "月",
            "period": "2026-11",
            "day": "2026-11-30",
            "source": "模拟来源",
            "observed": NOW.isoformat(),
            "published": "",
            "url": "https://example.com/data",
            "value": 110,
            "delta": 10,
            "change": 0.1,
            "history": [["2026-10-31", 100], ["2026-11-30", 110]],
        }
        db.put(
            "industry",
            "global",
            {"fetched": NOW.isoformat(), "data": [sample]},
            sources("cn")[0][0],
        )
        for market in MARKETS:
            seed(db, market, count=24, sessions=600)
            catalog = db.get("listings", market)
            for stock in catalog["instruments"].values():
                if stock["sector"] == "行业0":
                    stock["sector"] = "电池"
            db.put("listings", market, catalog)
            data = calculate(db, Client(), market, mode="cached", publish=False, now=NOW)
            for topic, source, key in (
                ("模拟经济数据", "统计机构示例", "macro"),
                ("模拟监管通报", "监管机构示例", "regulation"),
            ):
                data["context"]["policy"].append(
                    evidence(
                        topic,
                        "https://example.com/" + key,
                        NOW,
                        source,
                        "policy",
                        NOW,
                        precision="date",
                    )
                )
            first = next(iter(data["rows"].values()))
            first["issuerKey"] = "em:11111111"
            symbol = first["symbol"]
            data["evidence"].setdefault(symbol, {"items": []})["items"].append(
                evidence(
                    "回购股份（测试）",
                    "https://example.com/disclosure",
                    NOW,
                    "模拟来源",
                    "filing",
                    NOW,
                    code=symbol,
                )
            )
            data["evidence"][symbol]["items"].append(
                evidence(
                    "行业供应链关联（测试）",
                    "https://example.com/wire",
                    NOW,
                    "媒体来源",
                    "wire",
                    NOW,
                    code=symbol,
                )
            )
            data["schedule"][symbol] = [
                item(
                    NOW.date().replace(day=31),
                    "财报测试日程",
                    "模拟来源",
                    "https://example.com/agenda",
                    symbol=symbol,
                ),
                {
                    **item(
                        NOW.date().replace(day=29),
                        "测试除息日",
                        "模拟来源",
                        "https://example.com/dividend",
                        symbol=symbol,
                    ),
                    "kind": "exDate",
                },
            ]
            plans = allocate(data, defaults(), NOW)
            db.publish(data, [], editions=freeze(data, plans))
        with Service(db, ROOT / "studio-ui" / "dist", port=18769) as service:
            print(service.url, flush=True)
            service.serve_forever()


if __name__ == "__main__":
    main()
