#!/usr/bin/env python3
"""Validate checked-in scoreboard flair defidx JSON files."""

from __future__ import annotations

import argparse
import json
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


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def assert_no_local_paths(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    found = [marker for marker in LOCAL_PATH_MARKERS if marker in text]
    if found:
        raise AssertionError(f"{path} contains local path markers: {found}")


def validate_full(path: Path) -> dict[str, Any]:
    assert_no_local_paths(path)
    data = load_json(path)
    items = data.get("items")
    if not isinstance(items, dict):
        raise AssertionError("full JSON must contain an items object")
    if data.get("count") != len(items):
        raise AssertionError("count does not match item count")
    if "0" in items:
        raise AssertionError("0 is a clear/no-flair sentinel and must not be listed as an item")

    keys = list(items.keys())
    numeric_keys = [int(key) for key in keys]
    if keys != [str(value) for value in sorted(numeric_keys)]:
        raise AssertionError("items must be sorted by numeric defidx")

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
        raise AssertionError("compact JSON must contain an items object")
    if compact.get("count") != len(items):
        raise AssertionError("compact count does not match item count")
    if set(items) != set(full["items"]):
        raise AssertionError("compact keys do not match full keys")
    for key, item in items.items():
        if not isinstance(item, dict):
            raise AssertionError(f"{key}: compact item must be an object")
        if not item.get("name"):
            raise AssertionError(f"{key}: compact item is missing name")


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate scoreboard flair defidx data files.")
    parser.add_argument("--full", type=Path, default=Path("data/scoreboard-flair-defidx.json"))
    parser.add_argument("--compact", type=Path, default=Path("data/scoreboard-flair-defidx.compact.json"))
    args = parser.parse_args()

    full = validate_full(args.full)
    validate_compact(args.compact, full)
    print(f"ok: {args.full} and {args.compact} ({full['count']} items)")


if __name__ == "__main__":
    main()
