from rl_quant_trading.studio.context import IssuerNames


def test_longer_related_company_names_are_not_aliases():
    rows = {
        "000789.SZ": {"symbol": "000789.SZ", "name": "万年青"},
        "301111.SZ": {"symbol": "301111.SZ", "name": "粤万年青"},
    }
    names = IssuerNames("cn", rows)
    assert names.accepts("粤万年青披露年报", rows["301111.SZ"])
    assert not names.accepts("粤万年青披露年报", rows["000789.SZ"])
    assert names.accepts("万年青与粤万年青各自披露年报", rows["000789.SZ"])
    assert names.accepts("粤万年青披露年报，另见 000789", rows["000789.SZ"])
    hk = {
        "01051.HK": {"name": "国际资源", "symbol": "01051.HK"},
        "03858.HK": {"name": "佳鑫国际资源", "symbol": "03858.HK"},
    }
    names = IssuerNames("hk", hk)
    assert not names.accepts("佳鑫國際資源(03858)公布消息", hk["01051.HK"])
    assert names.accepts("佳鑫國際資源(03858)公布消息", hk["03858.HK"])
    listed = {"00100.HK": {"name": "联众", "symbol": "00100.HK"}}
    guard = IssuerNames("hk", listed, {"300096.SZ": {"name": "易联众"}})
    assert not guard.accepts("易联众：公司将发布年报", listed["00100.HK"])


def test_same_prefix_and_multiple_classes_are_disambiguated():
    rows = {
        "AAA": {"english": "Example Power Inc."},
        "BBB": {"english": "Example Health, Inc."},
        "BBBA": {"english": "Bel Fuse Inc. - Class A Common Stock", "issuerKey": "em:1234567"},
        "BBBB": {"english": "Bel Fuse Inc. - Class B Common Stock", "issuerKey": "em:1234567"},
        "PTC": {"english": "PTC Inc."},
        "PTCT": {"english": "PTC Therapeutics"},
    }
    for s, row in rows.items():
        row["symbol"] = s
    names = IssuerNames("us", rows)
    assert names.accepts("Example Power announces quarterly results", rows["AAA"])
    assert not names.accepts("Example Health announces quarterly results", rows["AAA"])
    assert names.accepts("Example Health acquires subsidiary from Example Power", rows["AAA"])
    assert not names.accepts("PTC Therapeutics to present", rows["PTC"])
    assert names.accepts("PTC Inc. (PTC) Q1 earnings", rows["PTC"])
    assert names.accepts("Bel Fuse to present at conference", rows["BBBA"])
    assert not names.accepts("Bel Fuse (BBBB) shares gain", rows["BBBA"])
    assert names.accepts("Bel Fuse (BBB.A) shares gain", rows["BBBA"])
    assert names.accepts("Bel Fuse (BBBA) and (BBBB) trade higher", rows["BBBA"])
    assert not names.accepts("Bel Fuse (BBB.A) shares gain", rows["BBBB"])
