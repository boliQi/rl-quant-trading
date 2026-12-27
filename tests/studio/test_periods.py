import copy

import pytest

from rl_quant_trading.studio import history, periods
from rl_quant_trading.studio.store import Store


CURVE = {
    "dates": [20200103, 20200106, 20200107, 20200108, 20200109, 20200110, 20200113],
    "series": {"hold": [80, 100, 100, 60, 90, 100, 150], "rule": [50, 65, 60, 75, 74, 76, 77]},
}


def test_period_peak_recovery_and_first_return():
    x = periods.interval(CURVE, "2020-01-04", "2020-01-12")
    assert x["dates"][0] == "2020-01-03" and x["dates"][-1] == "2020-01-10"
    r = x["stats"]["hold"]
    assert r["annual"] is None
    assert r["peak"] == "2020-01-07" and r["worstDay"] == r["trough"] == "2020-01-08"
    assert r["net"] == pytest.approx(0.25)
    assert r["drawdown"] == pytest.approx(-0.40)
    assert r["underwater"] == 3 and r["recovery"] == "2020-01-10"
    assert r["positive"] == 3
    assert periods.interval(CURVE, "2020-01-07", "2020-01-09")["stats"]["hold"]["recovery"] is None


def test_sessions_anchor_and_no_invented_rebound():
    x = periods.interval(CURVE, "2020-01-13", "2020-01-13")["stats"]["hold"]
    assert x["net"] == pytest.approx(0.5) and x["annual"] is None
    assert x["nav"] == [1.0, 1.5]
    assert x["peak"] is None and x["underwater"] == 0 and x["drawdown"] == 0


@pytest.mark.parametrize(
    "start,end",
    [
        ("2019-12-31", "2020-01-03"),
        ("2020-01-03", "2020-01-18"),
        ("2020-01-13", "2020-01-10"),
        ("2020-01-04", "2020-01-05"),
        ("20200103", "2020-01-10"),
        ("2020-02-30", "2020-01-13"),
        ("2020-01-03", "2020-01-03"),
        (None, "2020-01-03"),
    ],
)
def test_reject_unavailable_dates(start, end):
    with pytest.raises(ValueError):
        periods.interval(CURVE, start, end)


def test_reject_broken_series():
    broken = copy.deepcopy(CURVE)
    broken["series"]["rule"][3] = float("nan")
    with pytest.raises(ValueError):
        periods.interval(broken, "2020-01-06", "2020-01-13")


def test_save_and_read_replace_all_versions(tmp_path):
    db = Store(tmp_path)
    data = dict(market="us", created="v1", cohorts={})
    history.publish(db, data, paths={"index": CURVE})
    assert db.get("long_study", "us")["dailyPaths"] == ["index"]
    q = dict(created="v1", path="index", start="2020-01-06", end="2020-01-13")
    assert periods.read(db, "us", q)["stats"]["hold"]["net"] == pytest.approx(0.875)
    for k, v in [("created", "v2"), ("path", "../index"), ("path", "members_5")]:
        with pytest.raises(ValueError):
            periods.read(db, "us", {**q, k: v})
    history.publish(db, dict(market="us", created="v2", cohorts={}), paths={})
    assert db.get(periods.KEY, "us", "index") is None


def test_sample_pair_rebases_both_existing_books_only_after_first_shared_close(tmp_path):
    db = Store(tmp_path)
    trimmed = {
        "dates": CURVE["dates"][2:],
        "series": {"hold": [1, 30, 45, 50, 75], "rule": [1, 10, 9, 12, 20]},
    }
    report = dict(market="us", created="v1", cohorts={})
    history.publish(db, report, paths={"members_63": CURVE, "usplus_63": trimmed})
    q = dict(created="v1", method="rule", h="63")
    result = periods.compare(db, "us", q)
    assert result["dates"] == ["2020-01-08", "2020-01-09", "2020-01-10", "2020-01-13"]
    left, right, hold = result["stats"]
    assert left["net"] == pytest.approx(77 / 75 - 1)
    assert right["net"] == 1 and right["annual"] is None
    assert right["drawdown"] == pytest.approx(-0.1)
    assert hold["net"] == pytest.approx(1.5)
    segment = periods.compare(db, "us", {**q, "start": "2020-01-09", "end": "2020-01-11"})
    assert segment["dates"] == ["2020-01-09", "2020-01-10"]
    for changes in [
        dict(created="v2"),
        dict(h="5"),
        dict(method="hold"),
        dict(method="budget"),
        dict(start="2020-01-12"),
        dict(end="2000-01-01"),
        dict(h=63),
    ]:
        with pytest.raises(ValueError):
            periods.compare(db, "us", {**q, **changes})
    for path in [
        {"dates": [20200107, 20200108, 20200110, 20200113]},
        {"series": {**trimmed["series"], "hold": [1, 30, 44, 50, 75]}},
    ]:
        history.publish(db, report, paths={"members_63": CURVE, "usplus_63": {**trimmed, **path}})
        with pytest.raises(ValueError):
            periods.compare(db, "us", q)


def test_highlight_compares_same_method_without_changing_primary_diagnostic():
    def sample(annual):
        scores = {"offsets": {"annual": {"median": annual}, "beatHold": 0.6, "drawdown": -0.33}}
        study = dict(
            start="1998-01-05",
            end="2020-03-03",
            phases=5,
            samples=100,
            stats={"rule": scores, "hold": scores},
        )
        return {"study": {"5": study}, "meta": {"name": "synthetic"}}

    doc = {"asOf": "2020-03-04", "cohorts": {"members": sample(0.08), "usplus": sample(0.04)}}
    result = history.highlights(doc)["5"]["rule"]
    assert result["annual"] == 0.08 and result["expanded"]["annual"] == 0.04
    assert "expanded" not in result["expanded"]
