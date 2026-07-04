#!/usr/bin/env python3
"""Generate the CS2 scoreboard flair defidx map from a local CS2 VPK snapshot.

This script intentionally omits local filesystem paths from generated JSON.
It only records VPK-internal paths and entry metadata.
"""

from __future__ import annotations

import argparse
import json
import struct
from collections import OrderedDict
from datetime import date
from pathlib import Path
from typing import Any

VPK_TARGETS = [
    "scripts/items/items_game.txt",
    "resource/csgo_english.txt",
    "resource/csgo_schinese.txt",
    "resource/csgo_tchinese.txt",
]
LOCALIZATION_TARGETS = {
    "en": "resource/csgo_english.txt",
    "zh_hans": "resource/csgo_schinese.txt",
    "zh_hant": "resource/csgo_tchinese.txt",
}
SLOT_FIELDS = (
    "inv_display_slot",
    "flexible_loadout_slot",
    "flexible_loadout_category",
)


class VpkDirectory:
    def __init__(self, cs2_root: Path, name: str = "pak01") -> None:
        self.cs2_root = cs2_root
        self.name = name
        self.dir_path = cs2_root / f"{name}_dir.vpk"
        self.entries: OrderedDict[str, dict[str, Any]] = OrderedDict()
        self._read_directory()

    def _read_directory(self) -> None:
        data = self.dir_path.read_bytes()
        pos = 0
        signature, version = struct.unpack_from("<II", data, pos)
        pos += 8
        if signature != 0x55AA1234:
            raise ValueError(f"unexpected VPK signature 0x{signature:08x}")

        if version == 1:
            (tree_size,) = struct.unpack_from("<I", data, pos)
            pos += 4
        elif version == 2:
            tree_size, _file_data_size, _archive_md5_size, _other_md5_size, _signature_size = struct.unpack_from(
                "<IIIII", data, pos
            )
            pos += 20
        else:
            raise ValueError(f"unsupported VPK version {version}")

        tree_end = pos + tree_size

        def read_cstr(offset: int) -> tuple[str, int]:
            end = data.index(0, offset)
            return data[offset:end].decode("utf-8", errors="replace"), end + 1

        while pos < tree_end:
            extension, pos = read_cstr(pos)
            if not extension:
                break
            while True:
                path, pos = read_cstr(pos)
                if not path:
                    break
                while True:
                    name, pos = read_cstr(pos)
                    if not name:
                        break
                    crc32, preload_length, archive, offset, length, _terminator = struct.unpack_from(
                        "<IHHIIH", data, pos
                    )
                    pos += 18
                    preload_data = data[pos : pos + preload_length]
                    pos += preload_length
                    full_path = name + (f".{extension}" if extension else "") if path in ("", " ") else f"{path}/{name}.{extension}" if extension else f"{path}/{name}"
                    self.entries[full_path] = {
                        "archive": archive,
                        "offset": offset,
                        "length": length,
                        "preload_length": preload_length,
                        "crc32": crc32,
                        "preload_data": preload_data,
                    }

    def read(self, internal_path: str) -> bytes:
        entry = self.entries[internal_path]
        payload = bytearray(entry["preload_data"])
        if entry["length"]:
            archive = entry["archive"]
            archive_path = self.dir_path if archive == 0x7FFF else self.cs2_root / f"{self.name}_{archive:03d}.vpk"
            with archive_path.open("rb") as file:
                file.seek(entry["offset"])
                payload.extend(file.read(entry["length"]))
        return bytes(payload)


class Tokenizer:
    def __init__(self, text: str) -> None:
        self.text = text
        self.index = 0

    def _skip(self) -> None:
        text = self.text
        i = self.index
        while i < len(text):
            if text[i].isspace():
                i += 1
                continue
            if text[i] == "/" and i + 1 < len(text) and text[i + 1] == "/":
                i += 2
                while i < len(text) and text[i] not in "\r\n":
                    i += 1
                continue
            break
        self.index = i

    def token(self) -> str | None:
        self._skip()
        text = self.text
        i = self.index
        if i >= len(text):
            return None
        if text[i] in "{}":
            self.index = i + 1
            return text[i]
        if text[i] == '"':
            i += 1
            out: list[str] = []
            while i < len(text):
                ch = text[i]
                if ch == "\\" and i + 1 < len(text):
                    out.append(text[i + 1])
                    i += 2
                    continue
                if ch == '"':
                    self.index = i + 1
                    return "".join(out)
                out.append(ch)
                i += 1
            raise ValueError("unterminated quoted string")
        start = i
        while i < len(text) and not text[i].isspace() and text[i] not in "{}":
            i += 1
        self.index = i
        return text[start:i]


def deep_merge(left: dict[str, Any], right: dict[str, Any]) -> dict[str, Any]:
    merged = dict(left)
    for key, value in right.items():
        if key in merged and isinstance(merged[key], dict) and isinstance(value, dict):
            merged[key] = deep_merge(merged[key], value)
        elif key in merged:
            previous = merged[key]
            merged[key] = (previous if isinstance(previous, list) else [previous]) + [value]
        else:
            merged[key] = value
    return merged


def add_key(obj: dict[str, Any], key: str, value: Any) -> None:
    if key in obj and isinstance(obj[key], dict) and isinstance(value, dict):
        obj[key] = deep_merge(obj[key], value)
    elif key in obj:
        previous = obj[key]
        obj[key] = (previous if isinstance(previous, list) else [previous]) + [value]
    else:
        obj[key] = value


def parse_object(tokenizer: Tokenizer) -> dict[str, Any]:
    obj: dict[str, Any] = {}
    while True:
        key = tokenizer.token()
        if key is None or key == "}":
            return obj
        value = tokenizer.token()
        if value == "{":
            value = parse_object(tokenizer)
        elif value in (None, "}"):
            raise ValueError(f"bad value after key {key!r}")
        add_key(obj, key, value)


def parse_keyvalues(text: str) -> tuple[str, dict[str, Any]]:
    tokenizer = Tokenizer(text)
    root = tokenizer.token()
    if tokenizer.token() != "{":
        raise ValueError("expected root object")
    if root is None:
        raise ValueError("missing root key")
    return root, parse_object(tokenizer)


def merge_sections(value: Any) -> dict[str, Any]:
    if isinstance(value, list):
        result: dict[str, Any] = {}
        for section in value:
            if isinstance(section, dict):
                result = deep_merge(result, section)
        return result
    return value if isinstance(value, dict) else {}


def decode_text(blob: bytes) -> str:
    return blob.decode("utf-8-sig", errors="replace")


def scalar(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, list):
        return scalar(value[-1]) if value else None
    if isinstance(value, dict):
        return None
    return str(value)


def prefab_list(value: Any) -> list[str]:
    if not value:
        return []
    if isinstance(value, list):
        result: list[str] = []
        for part in value:
            result.extend(prefab_list(part))
        return result
    return str(value).split()


def merge_props(left: dict[str, Any], right: dict[str, Any]) -> dict[str, Any]:
    merged = dict(left)
    for key, value in right.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = merge_props(merged[key], value)
        else:
            merged[key] = value
    return merged


def parse_localization(blob: bytes) -> dict[str, str]:
    root, parsed = parse_keyvalues(decode_text(blob))
    tokens = parsed.get("Tokens") if root == "lang" else None
    if not isinstance(tokens, dict):
        return {}
    result: dict[str, str] = {}
    for key, value in tokens.items():
        text = scalar(value)
        if text is not None:
            result[key] = text
            result.setdefault(key.lower(), text)
    return result


def parse_steam_inf(path: Path) -> OrderedDict[str, str]:
    result: OrderedDict[str, str] = OrderedDict()
    if not path.exists():
        return result
    for raw_line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        result[key] = value
    return result


def localize(token: str | None, localizations: dict[str, dict[str, str]]) -> dict[str, str | None]:
    if not token:
        return {language: None for language in localizations}
    key = token[1:] if token.startswith("#") else token
    lower = key.lower()
    return {language: mapping.get(key) or mapping.get(lower) for language, mapping in localizations.items()}


def build_ranges(ids: list[int]) -> list[list[int]]:
    ranges: list[list[int]] = []
    start: int | None = None
    previous: int | None = None
    for value in ids:
        if start is None:
            start = previous = value
        elif previous is not None and value == previous + 1:
            previous = value
        else:
            ranges.append([start, previous if previous is not None else start])
            start = previous = value
    if start is not None:
        ranges.append([start, previous if previous is not None else start])
    return ranges


def generate(cs2_root: Path, snapshot_date: str) -> OrderedDict[str, Any]:
    vpk = VpkDirectory(cs2_root)
    missing = [target for target in VPK_TARGETS if target not in vpk.entries]
    if missing:
        raise FileNotFoundError(f"missing VPK entries: {missing}")

    root_key, items_game = parse_keyvalues(decode_text(vpk.read("scripts/items/items_game.txt")))
    if root_key != "items_game":
        raise ValueError(f"unexpected items_game root {root_key!r}")

    prefabs = merge_sections(items_game.get("prefabs", {}))
    items = merge_sections(items_game.get("items", {}))
    localizations = {
        language: parse_localization(vpk.read(target))
        for language, target in LOCALIZATION_TARGETS.items()
    }

    resolved_prefabs: dict[str, dict[str, Any]] = {}

    def resolve_prefab(name: str, stack: tuple[str, ...] = ()) -> dict[str, Any]:
        if name in resolved_prefabs:
            return resolved_prefabs[name]
        if name in stack or not isinstance(prefabs.get(name), dict):
            return {}
        prefab = prefabs[name]
        base: dict[str, Any] = {}
        for parent in prefab_list(prefab.get("prefab")):
            base = merge_props(base, resolve_prefab(parent, stack + (name,)))
        resolved = merge_props(base, {key: value for key, value in prefab.items() if key != "prefab"})
        resolved_prefabs[name] = resolved
        return resolved

    def prefab_chain_from_prefab(name: str, stack: tuple[str, ...] = ()) -> list[str]:
        if name in stack or not isinstance(prefabs.get(name), dict):
            return []
        result: list[str] = []
        for parent in prefab_list(prefabs[name].get("prefab")):
            result.append(parent)
            result.extend(prefab_chain_from_prefab(parent, stack + (name,)))
        return result

    def resolve_item(item: dict[str, Any]) -> dict[str, Any]:
        base: dict[str, Any] = {}
        for parent in prefab_list(item.get("prefab")):
            base = merge_props(base, resolve_prefab(parent))
        return merge_props(base, {key: value for key, value in item.items() if key != "prefab"})

    def item_prefab_chain(item: dict[str, Any]) -> list[str]:
        result: list[str] = []
        for parent in prefab_list(item.get("prefab")):
            result.append(parent)
            result.extend(prefab_chain_from_prefab(parent))
        return result

    def slot_sources(resolved: dict[str, Any]) -> list[str]:
        return [field for field in SLOT_FIELDS if scalar(resolved.get(field)) == "flair0"]

    mapping: OrderedDict[str, Any] = OrderedDict()
    for item_id in sorted(int(key) for key in items if str(key).isdigit()):
        item = items[str(item_id)]
        if not isinstance(item, dict):
            continue
        resolved = resolve_item(item)
        sources = slot_sources(resolved)
        if not sources:
            continue
        token = scalar(resolved.get("item_name"))
        names = localize(token, localizations)
        mapping[str(item_id)] = OrderedDict([
            ("defidx", item_id),
            ("schema_name", scalar(item.get("name")) or scalar(resolved.get("name"))),
            ("item_name_token", token),
            ("english", names["en"]),
            ("schinese", names["zh_hans"]),
            ("tchinese", names["zh_hant"]),
            ("item_class", scalar(resolved.get("item_class"))),
            ("item_type_name", scalar(resolved.get("item_type_name"))),
            ("prefab", scalar(item.get("prefab"))),
            ("prefab_chain", item_prefab_chain(item)),
            ("slot_sources", sources),
            ("hidden", scalar(resolved.get("hidden"))),
        ])

    source_entries = OrderedDict()
    for target in VPK_TARGETS:
        entry = vpk.entries[target]
        source_entries[target] = OrderedDict([
            ("archive", entry["archive"]),
            ("offset", entry["offset"]),
            ("length", entry["length"]),
            ("preload_length", entry["preload_length"]),
            ("crc32", entry["crc32"]),
        ])

    ids = [int(key) for key in mapping]
    return OrderedDict([
        ("name", "cs2-scoreboard-flair-defidx"),
        ("description", "Unofficial Counter-Strike 2 scoreboard flair item definition index map."),
        ("snapshot_date", snapshot_date),
        ("source", OrderedDict([
            ("game", "Counter-Strike 2"),
            ("vpk_dir", "game/csgo/pak01_dir.vpk"),
            ("schema_entry", "scripts/items/items_game.txt"),
            ("localization_entries", list(LOCALIZATION_TARGETS.values())),
            ("steam_inf", parse_steam_inf(cs2_root / "steam.inf")),
            ("entries", source_entries),
            ("rule", "Include item definitions whose resolved inv_display_slot, flexible_loadout_slot, or flexible_loadout_category is flair0. Value 0 is reserved as a clear/no-flair sentinel and is not included as an item."),
            ("note", "Generated from a local CS2 VPK snapshot; local filesystem paths are intentionally omitted."),
        ])),
        ("count", len(mapping)),
        ("id_ranges", build_ranges(ids)),
        ("items", mapping),
    ])


def compact_from_full(full: dict[str, Any]) -> OrderedDict[str, Any]:
    compact_items: OrderedDict[str, Any] = OrderedDict()
    for key, item in full["items"].items():
        compact_items[key] = OrderedDict([
            ("name", item.get("english") or item.get("schema_name")),
            ("en", item.get("english")),
            ("zh_hans", item.get("schinese")),
            ("zh_hant", item.get("tchinese")),
        ])
    return OrderedDict([
        ("name", "cs2-scoreboard-flair-defidx-compact"),
        ("description", "Compact Counter-Strike 2 scoreboard flair defidx name map."),
        ("snapshot_date", full["snapshot_date"]),
        ("count", full["count"]),
        ("note", "Keys are item definition indices. Value 0 is reserved as a clear/no-flair sentinel and is not included."),
        ("items", compact_items),
    ])


def write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate CS2 scoreboard flair defidx JSON files.")
    parser.add_argument("--cs2-root", required=True, type=Path, help="Path to the CS2 game/csgo directory containing pak01_dir.vpk")
    parser.add_argument("--output", type=Path, default=Path("data/scoreboard-flair-defidx.json"))
    parser.add_argument("--compact-output", type=Path, default=Path("data/scoreboard-flair-defidx.compact.json"))
    parser.add_argument("--snapshot-date", default=date.today().isoformat(), help="Snapshot date to record in JSON metadata")
    args = parser.parse_args()

    full = generate(args.cs2_root, args.snapshot_date)
    compact = compact_from_full(full)
    write_json(args.output, full)
    write_json(args.compact_output, compact)
    print(f"wrote {args.output} ({full['count']} items)")
    print(f"wrote {args.compact_output} ({compact['count']} items)")


if __name__ == "__main__":
    main()
