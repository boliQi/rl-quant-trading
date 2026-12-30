"""Market-local session boundaries. Calendar sources are listed in docs/studio.md."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

UTC = timezone.utc
SHANGHAI = ZoneInfo("Asia/Shanghai")
HORIZONS = (5, 63)
VERSION = "1.21.1"
CALENDAR_YEARS = {2026, 2027}


def cn_limit(symbol):
    """Approximate mainland board threshold when a dated exchange limit is unavailable."""
    return 0.299 if symbol.endswith(".BJ") else 0.199 if symbol.startswith(("30", "688")) else 0.099


def _days(year: int, spec: str) -> set[date]:
    result: set[date] = set()
    for value in spec.split():
        start, _, stop = value.partition("-")
        d = date.fromisoformat(f"{year}-{start[:2]}-{start[2:]}")
        until = date.fromisoformat(f"{year}-{stop[:2]}-{stop[2:]}") if stop else d
        while d <= until:
            result.add(d)
            d += timedelta(days=1)
    return result


_HOLIDAYS = {
    "cn": _days(2024, "0101 0209-0217 0404-0406 0501-0505 0610 0915-0917 1001-1007")
    | _days(2025, "0101 0128-0131 0201-0204 0404-0406 0501-0505 0531 0601-0602 1001-1008")
    | _days(2026, "0101-0103 0215-0223 0404-0406 0501-0505 0619 0925 1001-1007")
    | _days(2027, "0101 0205-0213 0403-0405 0501-0505 0609 0915 1001-1007"),
    "hk": _days(2026, "0101 0217-0219 0403 0406 0407 0501 0525 0619 0701 1001 1019 1225")
    | _days(2027, "0101 0208 0209 0326 0329 0405 0513 0609 0701 0916 1001 1008 1227"),
    "us": _days(2024, "0101 0115 0219 0329 0527 0619 0704 0902 1128 1225")
    | _days(2025, "0101 0109 0120 0217 0418 0526 0619 0704 0901 1127 1225")
    | _days(2026, "0101 0119 0216 0403 0525 0619 0703 0907 1126 1225")
    | _days(2027, "0101 0118 0215 0326 0531 0618 0705 0906 1125 1224"),
}
_EARLY = {
    "cn": set(),
    "hk": _days(2026, "0216 1224 1231") | _days(2027, "0205 1224 1231"),
    "us": _days(2024, "0703 1129 1224")
    | _days(2025, "0703 1128 1224")
    | _days(2026, "1127 1224")
    | _days(2027, "1126"),
}


@dataclass(frozen=True, slots=True)
class Market:
    code: str
    name: str
    currency: str
    timezone: str
    benchmark: str
    index_name: str
    close_hour: int
    min_turnover: int
    min_cap: float
    cost_bps: int  # estimated round trip, including spread/slippage; not a fee schedule
    default_budget: int

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)

    @property
    def research_cap(self) -> int:
        return {"cn": 2_000_000_000, "hk": 1_000_000_000, "us": 500_000_000}[self.code]

    @property
    def min_price(self) -> int:
        return {"cn": 2, "hk": 1, "us": 5}[self.code]

    def session(self, day: date) -> bool:
        return day.weekday() < 5 and day not in _HOLIDAYS[self.code]

    def shortened(self, day: date) -> bool:
        return day in _EARLY[self.code]

    def shift(self, day: date, sessions: int) -> date:
        step = 1 if sessions > 0 else -1
        while sessions:
            day += timedelta(days=step)
            if self.session(day):
                sessions -= step
        return day

    def close(self, day: date) -> datetime:
        hour = self.close_hour
        if self.shortened(day):
            hour = 12 if self.code == "hk" else 13
        return datetime.combine(day, time(hour, 10 if self.code == "hk" else 0), self.tz)

    def completed(self, now: datetime) -> date:
        if not now.tzinfo:
            raise ValueError("Expected a timezone-aware clock")
        d = now.astimezone(self.tz).date()
        if not self.session(d) or now < self.close(d):
            return self.shift(d, -1)
        return d

    def sessions_behind(self, as_of: str, expected: str) -> int | None:
        """Count missing completed sessions only within the verified exchange calendars."""
        try:
            first, last = date.fromisoformat(as_of), date.fromisoformat(expected)
        except (TypeError, ValueError):
            return None
        if first > last or first.year not in CALENDAR_YEARS or last.year not in CALENDAR_YEARS:
            return None
        if not self.session(first) or not self.session(last):
            return None
        return sum(
            self.session(first + timedelta(days=k)) for k in range(1, (last - first).days + 1)
        )

    def clock(self, now: datetime) -> dict:
        local = now.astimezone(self.tz)
        d = local.date()
        if not self.session(d):
            state = "休市"
        elif local.time() < time(9, 30):
            state = "盘前"
        elif local >= self.close(d):
            state = "已收盘"
        elif (self.code == "cn" and time(11, 30) <= local.time() < time(13)) or (
            self.code == "hk" and d not in _EARLY["hk"] and time(12) <= local.time() < time(13)
        ):
            state = "午间休市"
        else:
            state = "交易中"
        last = self.completed(now)
        return {
            "local": local.isoformat(timespec="minutes"),
            "state": state,
            "expected": last.isoformat(),
            "next": self.shift(last, 1).isoformat(),
            "verified": d.year in CALENDAR_YEARS,
        }


MARKETS = {
    "cn": Market(
        "cn",
        "A 股",
        "CNY",
        "Asia/Shanghai",
        "000300.SH",
        "沪深 300",
        15,
        60_000_000,
        5_000_000_000,
        30,
        100_000,
    ),
    "hk": Market(
        "hk",
        "港股",
        "HKD",
        "Asia/Hong_Kong",
        "^HSI",
        "恒生指数",
        16,
        15_000_000,
        3_000_000_000,
        45,
        100_000,
    ),
    "us": Market(
        "us",
        "美股",
        "USD",
        "America/New_York",
        "^GSPC",
        "标普 500",
        16,
        25_000_000,
        2_000_000_000,
        15,
        20_000,
    ),
}


def stamp() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def date_id(value: date) -> int:
    return value.year * 10_000 + value.month * 100 + value.day


def iso(value: float | int) -> str:
    s = str(int(value))
    return f"{s[:4]}-{s[4:6]}-{s[6:]}"
