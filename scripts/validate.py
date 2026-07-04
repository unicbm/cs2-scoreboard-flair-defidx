#!/usr/bin/env python3
"""Validate checked-in CS2 econ ID reference JSON files."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path
from typing import Any

LOCAL_PATH_MARKERS = (
    "C:\\",
    "C:/",
    "Users\\",
    "Users/",
    "SteamLibrary",
)
SLOT_FIELDS = {"inv_display_slot", "flexible_loadout_slot", "flexible_loadout_category"}
NUMERIC_DATASETS = {
    "item-definitions.json": "defidx",
    "paint-kits.json": "paint_kit",
    "sticker-kits.json": "sticker_id",
    "music-definitions.json": "music_kit_id",
    "keychains.json": "keychain_id",
    "pro-players.json": "player_id",
    "pro-teams.json": "team_id",
}
KEYED_DATASETS = {
    "graffiti-tints.json": "id",
    "item-sets.json": "schema_name",
}


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def assert_no_local_paths(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    found = [marker for marker in LOCAL_PATH_MARKERS if marker in text]
    if found:
        raise AssertionError(f"{path} contains local path markers: {found}")


def validate_full_flair(path: Path) -> dict[str, Any]:
    assert_no_local_paths(path)
    data = load_json(path)
    items = data.get("items")
    if not isinstance(items, dict):
        raise AssertionError("full flair JSON must contain an items object")
    if data.get("count") != len(items):
        raise AssertionError("full flair count does not match item count")
    if "0" in items:
        raise AssertionError("0 is a clear/no-flair sentinel and must not be listed as a flair item")

    keys = list(items.keys())
    numeric_keys = [int(key) for key in keys]
    if keys != [str(value) for value in sorted(numeric_keys)]:
        raise AssertionError("full flair items must be sorted by numeric defidx")

    for key, item in items.items():
        if item.get("defidx") != int(key):
            raise AssertionError(f"{key}: defidx mismatch")
        slot_sources = item.get("slot_sources")
        if not isinstance(slot_sources, list) or not slot_sources:
            raise AssertionError(f"{key}: missing slot_sources")
        if any(source not in SLOT_FIELDS for source in slot_sources):
            raise AssertionError(f"{key}: unexpected slot source {slot_sources}")
        for field in ("schema_name", "item_class", "item_type_name", "prefab_chain"):
            if field not in item:
                raise AssertionError(f"{key}: missing {field}")
    return data


def validate_compact(path: Path, full: dict[str, Any]) -> None:
    assert_no_local_paths(path)
    compact = load_json(path)
    items = compact.get("items")
    if not isinstance(items, dict):
        raise AssertionError("compact flair JSON must contain an items object")
    if compact.get("count") != len(items):
        raise AssertionError("compact flair count does not match item count")
    if set(items) != set(full["items"]):
        raise AssertionError("compact flair keys do not match full flair keys")
    for key, item in items.items():
        if not isinstance(item, dict):
            raise AssertionError(f"{key}: compact flair item must be an object")
        if not item.get("name"):
            raise AssertionError(f"{key}: compact flair item is missing name")


def validate_numeric_dataset(path: Path, id_field: str) -> dict[str, Any]:
    assert_no_local_paths(path)
    data = load_json(path)
    items = data.get("items")
    if not isinstance(items, dict):
        raise AssertionError(f"{path}: must contain an items object")
    if data.get("count") != len(items):
        raise AssertionError(f"{path}: count does not match item count")

    keys = list(items.keys())
    numeric_keys = [int(key) for key in keys]
    if keys != [str(value) for value in sorted(numeric_keys)]:
        raise AssertionError(f"{path}: items must be sorted by numeric key")
    for key, item in items.items():
        if not isinstance(item, dict):
            raise AssertionError(f"{path}:{key}: item must be an object")
        if item.get(id_field) != int(key):
            raise AssertionError(f"{path}:{key}: {id_field} mismatch")
    return data


def validate_keyed_dataset(path: Path, id_field: str) -> dict[str, Any]:
    assert_no_local_paths(path)
    data = load_json(path)
    items = data.get("items")
    if not isinstance(items, dict):
        raise AssertionError(f"{path}: must contain an items object")
    if data.get("count") != len(items):
        raise AssertionError(f"{path}: count does not match item count")
    keys = list(items.keys())
    if keys != sorted(keys):
        raise AssertionError(f"{path}: items must be sorted by key")
    for key, item in items.items():
        if not isinstance(item, dict):
            raise AssertionError(f"{path}:{key}: item must be an object")
        if item.get(id_field) != key:
            raise AssertionError(f"{path}:{key}: {id_field} mismatch")
    return data


def validate_summary(path: Path, datasets: dict[str, dict[str, Any]]) -> None:
    assert_no_local_paths(path)
    summary = load_json(path)
    counts = summary.get("counts")
    if not isinstance(counts, dict):
        raise AssertionError("summary counts must be an object")
    for filename, dataset in datasets.items():
        expected_name = filename.removesuffix(".json").replace("-", "_")
        if counts.get(expected_name) != dataset.get("count"):
            raise AssertionError(f"summary count mismatch for {expected_name}")

    item_definitions = datasets["item-definitions.json"]["items"]
    actual_item_categories = Counter(item.get("category", "unknown") for item in item_definitions.values())
    if dict(sorted(actual_item_categories.items())) != summary.get("item_definition_categories"):
        raise AssertionError("summary item_definition_categories do not match item-definitions.json")

    sticker_kits = datasets["sticker-kits.json"]["items"]
    actual_sticker_categories = Counter(item.get("category", "unknown") for item in sticker_kits.values())
    if dict(sorted(actual_sticker_categories.items())) != summary.get("sticker_kit_categories"):
        raise AssertionError("summary sticker_kit_categories do not match sticker-kits.json")


def validate_cross_refs(full_flair: dict[str, Any], item_definitions: dict[str, Any]) -> None:
    flair_keys = set(full_flair["items"])
    item_flair_keys = {
        key
        for key, item in item_definitions["items"].items()
        if item.get("scoreboard_flair") is True and item.get("slot_sources")
    }
    if flair_keys != item_flair_keys:
        missing = sorted(flair_keys - item_flair_keys, key=int)[:5]
        extra = sorted(item_flair_keys - flair_keys, key=int)[:5]
        raise AssertionError(f"scoreboard flair cross-reference mismatch missing={missing} extra={extra}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate CS2 econ ID reference data files.")
    parser.add_argument("--data-dir", type=Path, default=Path("data"))
    args = parser.parse_args()

    datasets: dict[str, dict[str, Any]] = {}
    for filename, id_field in NUMERIC_DATASETS.items():
        datasets[filename] = validate_numeric_dataset(args.data_dir / filename, id_field)
    for filename, id_field in KEYED_DATASETS.items():
        datasets[filename] = validate_keyed_dataset(args.data_dir / filename, id_field)

    full_flair = validate_full_flair(args.data_dir / "scoreboard-flair-defidx.json")
    validate_compact(args.data_dir / "scoreboard-flair-defidx.compact.json", full_flair)
    validate_cross_refs(full_flair, datasets["item-definitions.json"])
    validate_summary(args.data_dir / "summary.json", datasets)

    total = sum(dataset["count"] for dataset in datasets.values())
    print(f"ok: {len(datasets)} econ datasets, {total} entries; scoreboard flair {full_flair['count']} entries")


if __name__ == "__main__":
    main()
