from datetime import date, timedelta

from fixtures_market import NOW
from rl_quant_trading.studio.journal import follow_up
from rl_quant_trading.studio.markets import MARKETS


def test_notices_must_be_published_after_save_and_changes_do_not_reprice():
    plan = {
        "market": "cn",
        "asOf": "2026-12-25",
        "entry": "2026-12-28",
        "expires": "2027-01-04",
        "symbol": "XX",
        "horizon": 5,
        "score": 72.5,
        "baseline": {"period": "2026-06-30", "revision": "1", "method": "rule"},
    }

    def notice(delta, precision="time", kind="filing"):
        when = NOW + timedelta(minutes=delta)
        return {
            "day": when.astimezone(MARKETS["cn"].tz).date().isoformat(),
            "published": when.isoformat(),
            "kind": kind,
            "title": str(delta),
            "precision": precision,
            "level": "review",
        }

    s = {
        "market": "cn",
        "asOf": "2026-12-30",
        "revision": "1",
        "rows": {"XX": {"report": {"period": "2026-09-30"}}},
        "ratings": {"5": {"XX": {"score": 71.2}}},
        "studies": {"5": {"selected": "rule"}},
        "evidence": {
            "XX": {
                "items": [
                    notice(0),
                    notice(-1),
                    notice(15, "date"),
                    notice(2, "time", "news"),
                    notice(1),
                    notice(1440, "date"),
                    notice(16000),
                ]
            }
        },
        "schedule": {"XX": [{"day": "2026-12-31"}, {"day": "2027-02-12"}]},
    }
    review = {"state": "active", "return": 0.054, "invalidOn": "2026-12-29"}

    def build():
        return follow_up(s, plan, NOW.isoformat(), review, NOW + timedelta(days=4))

    record = build()
    assert record["newReport"] and record["notices"] == 2 and record["change"] == -1.3
    assert record["upcoming"] == [{"day": "2026-12-31"}]
    assert record["attention"] and "阶段复核日" in record["labels"]
    assert [x["closed"] for x in record["steps"]] == [True, True, False]
    s["studies"]["5"]["selected"] = "blend"
    assert build()["changedModel"] and build()["change"] is None
    assert plan["score"] == 72.5 and review["return"] == 0.054


def test_three_month_plan_preserves_frozen_checkpoints_even_if_delisted():
    mk = MARKETS["us"]
    day = date(2026, 12, 24)
    original = {
        "market": "us",
        "asOf": str(day),
        "entry": "2026-12-28",
        "symbol": "ABC",
        "horizon": 63,
        "score": 68,
        "midReview": "2027-01-26",
        "expires": "2027-03-30",
    }
    data = follow_up(None, original, NOW.isoformat(), {"state": "missing"}, NOW)
    assert data["unavailable"] and data["attention"]
    assert [r["step"] for r in data["steps"]] == [1, 21, 42, 63]
    assert [r["day"] for r in data["steps"]] == [
        "2026-12-28",
        "2027-01-26",
        str(mk.shift(day, 42)),
        "2027-03-30",
    ]
