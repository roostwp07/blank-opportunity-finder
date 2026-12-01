import os

import pytest

from finder.run import run


@pytest.fixture(autouse=True)
def _cwd(tmp_path, monkeypatch):
    root = os.path.dirname(os.path.dirname(__file__))
    monkeypatch.chdir(root)


def test_demo_end_to_end(tmp_path, monkeypatch):
    import json
    code = run("config/sources.demo.yaml", dry_run=True, offline=True)
    assert code == 0
    rows = {r["title"]: r for r in json.load(open("out/listings.json"))}
    assert len(rows) == 3                                   # duplicate collapsed, news item filtered

    winter = rows["Open Call: Winter Group Exhibition"]
    assert winter["deadline"].startswith("2027-01-16T04:59")
    assert winter["entry_fee_amount"] == 25 and winter["fee_status"] == "paid"
    assert set(winter["mediums"]) >= {"painting", "drawing", "mixed_media"}
    assert winter["pays_artist"] is True and winter["lat"] is not None
    assert "pay_to_show" not in winter["flags"]            # "exhibition fee paid TO artists" is good news
    assert winter["status"] == "pending_review"             # untrusted source -> review queue

    photo = rows["Photography Showcase 2027"]
    assert {"no_deadline", "pay_to_show", "high_fee"} <= set(photo["flags"])

    res = rows["Artist Residency 2027 (Lisbon)"]
    assert res["fee_status"] == "free" and res["all_mediums"] is True
    assert res["deadline_original_tz"] == "Europe/Paris" and res["type"] == "residency"
    assert res["open_to_canadian_applicants"] is True


def test_broken_source_is_reported_and_others_still_run(tmp_path):
    import yaml
    cfg = yaml.safe_load(open("config/sources.demo.yaml"))
    cfg["sources"].insert(0, {**cfg["sources"][0], "name": "broken", "item_selector": ".nope"})
    p = tmp_path / "cfg.yaml"
    p.write_text(yaml.dump(cfg))
    assert run(str(p), dry_run=True, offline=True) == 2     # failure surfaced...
    import json
    assert len(json.load(open("out/listings.json"))) == 3   # ...but healthy sources still saved
