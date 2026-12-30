"""Cold-start invariants for local, offline reading."""

from datetime import date
import json
from pathlib import Path
import subprocess
import sys
import zlib

from rl_quant_trading.studio import store as storage


def test_opening_an_existing_workspace_does_not_import_download_and_training_libraries(tmp_path):
    code = """import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
before=set(sys.modules)
from rl_quant_trading.studio import __main__ as desktop
assert not desktop.previous(Path(sys.argv[2]))
assert 'numpy' not in set(sys.modules)-before
from rl_quant_trading.studio.store import Store
from rl_quant_trading.studio.server import Service
db=Store(sys.argv[2])
with Service(db,Path(sys.argv[2])) as service:
    assert len(service.view.home()['markets'])==3
    from rl_quant_trading.studio import rank_stability
    assert rank_stability.read(db, {'market':'cn'}) is None
unexpected=(set(sys.modules)-before).intersection({'bs4','requests','pandas','sklearn','torch','lightgbm'})
assert not unexpected,unexpected
"""
    package_dir = Path(__file__).resolve().parents[2] / "src"
    subprocess.run(
        [sys.executable, "-I", "-c", code, str(package_dir), str(tmp_path)], timeout=30, check=True
    )


def test_accelerated_snapshot_and_standard_reader_have_identical_data(store, monkeypatch):
    example = {
        "market": "cn",
        "asOf": str(date(2026, 12, 25)),
        "rows": {
            "600001.SH": {"close": 10.03, "flags": [True, False, None], "title": "只作模拟 · 中文"}
        },
        "curve": [0.00000007, -0.0, 0.3, -2.5e-7, 514030.11],
    }
    before = storage.pack(example)
    expected = json.loads(zlib.decompress(before))
    assert storage._read_snapshot(zlib.decompress(before)) == expected
    key = store.publish(example, [])
    live = store.latest("cn")
    assert live == dict(expected, id=key)
    monkeypatch.setattr(storage, "_read_snapshot", json.loads)
    assert storage.dump(live) == storage.dump(store.latest("cn"))
    assert store.latest("hk") is None and store.latest("cn", version_only=True) == key
