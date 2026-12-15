"""Listening material contracts, with test/contrast family isolation."""
from collections import defaultdict
import json
from pathlib import Path


BANK = Path(__file__).resolve().parents[1] / "data" / "p0_bank.json"


def test_listening_passages_have_complete_distinct_materials():
    items = json.loads(BANK.read_text(encoding="utf-8"))
    listening = [item for item in items if item["track"] == "listening" and item.get("fields")]
    by_id = {item["id"]: item for item in listening}
    seen = defaultdict(set)
    for item in items:
        seen[item["family"]].add(item["mode"])
    assert len({item["id"] for item in items}) == len(items)
    assert all(len(modes) == 1 for modes in seen.values())
    audio = [item["audio"].strip().lower() for item in listening]
    assert len(audio) == len(set(audio))
    for item in listening:
        fields = item["fields"]
        assert " ".join(item["sentences"]) == item["audio"]
        assert all(field["label"] and field["answers"] and field["explanation"] for field in fields)
        if item["stage"] == 3:
            assert 2 <= len(item["sentences"]) <= 3
        if item["stage"] == 4:
            assert 4 <= len(item["sentences"]) <= 6
        if item["stage"] == 5:
            assert len(fields) == 5
        if item["mode"] == "contrast":
            test = by_id[item["contrastFor"]]
            assert test["mode"] == "test" and test["family"] != item["family"]
            assert test["stage"] == item["stage"]
            assert len(test["fields"]) == len(fields)
            assert abs(len(test["audio"].split()) - len(item["audio"].split())) <= 20
    assert {item["stage"] for item in listening if item["mode"] == "train"} == {2, 3, 4, 5}
    tests = {item["id"] for item in listening if item["mode"] == "test" and item["stage"] == 5}
    assert len(tests) >= 3
    assert tests == {item["contrastFor"] for item in listening
                     if item["mode"] == "contrast" and item["stage"] == 5}


def test_l2_variants_match_material_shape_and_use_independent_families():
    items = json.loads(BANK.read_text(encoding="utf-8"))
    groups = {variant: [item for item in items if item.get("listeningVariant") == variant]
              for variant in ("L2-A", "L2-B")}
    assert len(groups["L2-A"]) == len(groups["L2-B"]) >= 2
    unique_families = {item["family"] for group in groups.values() for item in group}
    assert len(unique_families) == sum(map(len, groups.values()))
    for variant, mode in (("L2-A", "train"), ("L2-B", "test")):
        for item in groups[variant]:
            assert item["track"] == "listening" and item["stage"] == 3 and item["mode"] == mode
            assert len(item["sentences"]) == len(item["fields"]) == 3
            assert [field["category"] for field in item["fields"]] == ["星期", "时间", "物品"]
            assert all(field["label"].isascii() for field in item["fields"])
