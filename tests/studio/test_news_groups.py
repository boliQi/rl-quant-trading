from rl_quant_trading.studio.views import news_breakdown


def test_news_ranges_do_not_double_count_partial_matches():
    quote = {"date": "2026-11-20", "amount": 11, "change": 0}
    data = {
        "asOf": quote["date"],
        "rows": {f"S{i}": {"quote": {**quote, "amount": 0 if i == 5 else 10}} for i in range(6)},
        "ratings": {"5": {f"S{i}": {"score": i} for i in range(3)}},
        "evidence": {
            "S0": {"newsChecked": True, "items": [{"kind": "news"}]},
            "S1": {"newsChecked": True, "newsIncomplete": True, "items": [{"kind": "news"}]},
            "S2": {"newsChecked": True, "items": [{"kind": "filing"}, {"kind": "wire"}]},
            "S3": {"newsIncomplete": True},
        },
    }
    result = news_breakdown(data)
    assert result["rated"] == {"clear": 1, "empty": 1, "partial": 1, "unchecked": 0}
    assert result["traded"] == {"clear": 1, "empty": 1, "partial": 2, "unchecked": 1}
