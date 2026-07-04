#!/usr/bin/env python3
"""Generate CS2 econ ID reference JSON files from a local CS2 VPK snapshot.

Generated JSON intentionally omits local filesystem paths. It records only
VPK-internal paths, Steam build metadata, and derived schema IDs.
"""

from __future__ import annotations

import argparse
import json
import struct
from collections import Counter, OrderedDict
from datetime import date
from pathlib import Path
from typing import Any

VPK_TARGETS = [
    "scripts/items/items_game.txt",
    "resource/csgo_english.txt",
    "resource/csgo_schinese.txt",
    "resource/csgo_tchinese.txt",
]
LOCALIZATION_TARGETS = OrderedDict(
    [
        ("en", "resource/csgo_english.txt"),
        ("zh_hans", "resource/csgo_schinese.txt"),
        ("zh_hant", "resource/csgo_tchinese.txt"),
    ]
)
SLOT_FIELDS = (
    "inv_display_slot",
    "flexible_loadout_slot",
    "flexible_loadout_category",
)
LOADOUT_FIELDS = (
    "inv_display_slot",
    "flexible_loadout_category",
    "flexible_loadout_group",
    "flexible_loadout_slot",
)
ITEM_SCALAR_FIELDS = (
    "quality",
    "item_quality",
    "rarity",
    "item_rarity",
    "baseitem",
    "image_inventory",
    "model_player",
    "model_world",
)
PAINT_SCALAR_FIELDS = (
    "style",
    "wear_default",
    "wear_remap_min",
    "wear_remap_max",
    "pattern",
    "vmt_path",
    "vmt_path_holo",
    "finish_style",
)
STICKER_SCALAR_FIELDS = (
    "material",
    "image_inventory",
    "item_rarity",
    "sticker_type",
    "tournament_event_id",
    "tournament_team_id",
    "tournament_player_id",
    "tournament_event_name",
    "tournament_team_name",
    "tournament_player_name",
)
MUSIC_SCALAR_FIELDS = (
    "image_inventory",
    "pedestal_display_model",
    "sound",
    "sound_bomb_planted",
    "sound_round_ten_second_countdown",
)
KEYCHAIN_SCALAR_FIELDS = (
    "rarity",
    "item_rarity",
    "image_inventory",
    "pedestal_display_model",
    "model",
)
LOCAL_PATH_MARKERS = (
    "C:\\",
    "C:/",
    "Users\\",
    "Users/",
    "SteamLibrary",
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
                    if path in ("", " "):
                        full_path = name + (f".{extension}" if extension else "")
                    elif extension:
                        full_path = f"{path}/{name}.{extension}"
                    else:
                        full_path = f"{path}/{name}"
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


def as_int(value: Any) -> int | None:
    text = scalar(value)
    if text is None:
        return None
    try:
        return int(text)
    except ValueError:
        return None


def numeric_or_text(value: Any) -> int | str | None:
    number = as_int(value)
    if number is not None:
        return number
    return scalar(value)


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


def localize(token: str | None, localizations: dict[str, dict[str, str]]) -> dict[str, str | None]:
    if not token:
        return {language: None for language in localizations}
    key = token[1:] if token.startswith("#") else token
    lower = key.lower()
    return {language: mapping.get(key) or mapping.get(lower) for language, mapping in localizations.items()}


def localized_block(token: str | None, localizations: dict[str, dict[str, str]]) -> OrderedDict[str, str | None]:
    names = localize(token, localizations)
    return OrderedDict(
        [
            ("token", token),
            ("en", names["en"]),
            ("zh_hans", names["zh_hans"]),
            ("zh_hant", names["zh_hant"]),
        ]
    )


def add_if_present(target: OrderedDict[str, Any], key: str, value: Any) -> None:
    if value is None:
        return
    if value == {} or value == []:
        return
    target[key] = value


def copy_scalar_fields(source: dict[str, Any], fields: tuple[str, ...]) -> OrderedDict[str, Any]:
    result: OrderedDict[str, Any] = OrderedDict()
    for field in fields:
        value = numeric_or_text(source.get(field))
        if value is not None:
            result[field] = value
    return result


class SchemaContext:
    def __init__(self, cs2_root: Path, snapshot_date: str) -> None:
        self.cs2_root = cs2_root
        self.snapshot_date = snapshot_date
        self.vpk = VpkDirectory(cs2_root)
        missing = [target for target in VPK_TARGETS if target not in self.vpk.entries]
        if missing:
            raise FileNotFoundError(f"missing VPK entries: {missing}")

        root_key, items_game = parse_keyvalues(decode_text(self.vpk.read("scripts/items/items_game.txt")))
        if root_key != "items_game":
            raise ValueError(f"unexpected items_game root {root_key!r}")

        self.items_game = items_game
        self.prefabs = merge_sections(items_game.get("prefabs", {}))
        self.items = merge_sections(items_game.get("items", {}))
        self.localizations = {
            language: parse_localization(self.vpk.read(target))
            for language, target in LOCALIZATION_TARGETS.items()
        }
        self._resolved_prefabs: dict[str, dict[str, Any]] = {}

    def source_entries(self) -> OrderedDict[str, Any]:
        result: OrderedDict[str, Any] = OrderedDict()
        for target in VPK_TARGETS:
            entry = self.vpk.entries[target]
            result[target] = OrderedDict(
                [
                    ("archive", entry["archive"]),
                    ("offset", entry["offset"]),
                    ("length", entry["length"]),
                    ("preload_length", entry["preload_length"]),
                    ("crc32", entry["crc32"]),
                ]
            )
        return result

    def source(self, include_entries: bool = False) -> OrderedDict[str, Any]:
        result = OrderedDict(
            [
                ("game", "Counter-Strike 2"),
                ("snapshot_date", self.snapshot_date),
                ("vpk_dir", "game/csgo/pak01_dir.vpk"),
                ("schema_entry", "scripts/items/items_game.txt"),
                ("localization_entries", list(LOCALIZATION_TARGETS.values())),
                ("steam_inf", parse_steam_inf(self.cs2_root / "steam.inf")),
                (
                    "note",
                    "Generated from a local CS2 VPK snapshot; local filesystem paths are intentionally omitted.",
                ),
            ]
        )
        if include_entries:
            result["entries"] = self.source_entries()
        return result

    def resolve_prefab(self, name: str, stack: tuple[str, ...] = ()) -> dict[str, Any]:
        if name in self._resolved_prefabs:
            return self._resolved_prefabs[name]
        if name in stack or not isinstance(self.prefabs.get(name), dict):
            return {}
        prefab = self.prefabs[name]
        base: dict[str, Any] = {}
        for parent in prefab_list(prefab.get("prefab")):
            base = merge_props(base, self.resolve_prefab(parent, stack + (name,)))
        resolved = merge_props(base, {key: value for key, value in prefab.items() if key != "prefab"})
        self._resolved_prefabs[name] = resolved
        return resolved

    def prefab_chain_from_prefab(self, name: str, stack: tuple[str, ...] = ()) -> list[str]:
        if name in stack or not isinstance(self.prefabs.get(name), dict):
            return []
        result: list[str] = []
        for parent in prefab_list(self.prefabs[name].get("prefab")):
            result.append(parent)
            result.extend(self.prefab_chain_from_prefab(parent, stack + (name,)))
        return result

    def resolve_item(self, item: dict[str, Any]) -> dict[str, Any]:
        base: dict[str, Any] = {}
        for parent in prefab_list(item.get("prefab")):
            base = merge_props(base, self.resolve_prefab(parent))
        return merge_props(base, {key: value for key, value in item.items() if key != "prefab"})

    def item_prefab_chain(self, item: dict[str, Any]) -> list[str]:
        result: list[str] = []
        for parent in prefab_list(item.get("prefab")):
            result.append(parent)
            result.extend(self.prefab_chain_from_prefab(parent))
        return result


def slot_sources(resolved: dict[str, Any]) -> list[str]:
    return [field for field in SLOT_FIELDS if scalar(resolved.get(field)) == "flair0"]


def loadout_block(resolved: dict[str, Any]) -> OrderedDict[str, str]:
    result: OrderedDict[str, str] = OrderedDict()
    for field in LOADOUT_FIELDS:
        value = scalar(resolved.get(field))
        if value is not None:
            result[field] = value
    return result


def used_by_classes_block(resolved: dict[str, Any]) -> OrderedDict[str, str]:
    used = resolved.get("used_by_classes")
    result: OrderedDict[str, str] = OrderedDict()
    if not isinstance(used, dict):
        return result
    for key in sorted(used):
        value = scalar(used[key])
        if value is not None:
            result[key] = value
    return result


def categorize_item(schema_name: str | None, item_class: str | None, item_type_name: str | None, chain: list[str], sources: list[str]) -> str:
    schema = schema_name or ""
    item_class = item_class or ""
    item_type_name = item_type_name or ""
    chain_text = " ".join(chain)
    combined = f"{schema} {item_class} {item_type_name} {chain_text}".lower()

    if item_class == "map_token" or "map_token" in combined:
        return "map_token"
    if sources:
        return "scoreboard_flair"
    if item_class.startswith("customplayer") or "#csgo_type_customplayer" in combined or "customplayer" in combined:
        return "agent"
    if "glove" in combined or "#csgo_type_hands" in combined:
        return "gloves"
    if item_class == "container" or "capsule" in combined or "weapon_case" in combined or "#csgo_type_weaponcase" in combined:
        return "container"
    if item_class == "tool" or "tool" in chain_text.lower() or item_type_name.startswith("#CSGO_Tool"):
        return "tool"
    if item_class.startswith("weapon_") or schema.startswith("weapon_") or "#csgo_type_knife" in combined:
        return "weapon_or_knife"
    if "equipment" in combined or schema in {"c4", "defuser", "vest", "vesthelm"}:
        return "equipment"
    return "other"


def categorize_sticker(kit: dict[str, Any]) -> str:
    schema_name = scalar(kit.get("name")) or ""
    material = scalar(kit.get("material")) or ""
    token = scalar(kit.get("item_name")) or ""
    combined = f"{schema_name} {material} {token}".lower()
    if as_int(kit.get("tournament_player_id")) is not None:
        return "tournament_player_signature"
    if as_int(kit.get("tournament_team_id")) is not None:
        return "tournament_team"
    if as_int(kit.get("tournament_event_id")) is not None:
        return "tournament_other"
    if token.lower().startswith("#patchkit_") or schema_name.startswith("patch_") or "/patch" in material:
        return "patch"
    if "spray" in combined or "graffiti" in combined:
        return "graffiti_spray"
    return "sticker_other"


def numeric_dataset(
    ctx: SchemaContext,
    name: str,
    description: str,
    id_space: str,
    items: OrderedDict[str, Any],
) -> OrderedDict[str, Any]:
    ids = [int(key) for key in items]
    return OrderedDict(
        [
            ("name", name),
            ("description", description),
            ("snapshot_date", ctx.snapshot_date),
            ("id_space", id_space),
            ("source", ctx.source()),
            ("count", len(items)),
            ("id_ranges", build_ranges(ids)),
            ("items", items),
        ]
    )


def keyed_dataset(
    ctx: SchemaContext,
    name: str,
    description: str,
    id_space: str,
    items: OrderedDict[str, Any],
) -> OrderedDict[str, Any]:
    return OrderedDict(
        [
            ("name", name),
            ("description", description),
            ("snapshot_date", ctx.snapshot_date),
            ("id_space", id_space),
            ("source", ctx.source()),
            ("count", len(items)),
            ("items", items),
        ]
    )


def generate_scoreboard_flair(ctx: SchemaContext) -> OrderedDict[str, Any]:
    mapping: OrderedDict[str, Any] = OrderedDict()
    for item_id in sorted(int(key) for key in ctx.items if str(key).isdigit()):
        item = ctx.items[str(item_id)]
        if not isinstance(item, dict):
            continue
        resolved = ctx.resolve_item(item)
        sources = slot_sources(resolved)
        if not sources:
            continue
        token = scalar(resolved.get("item_name"))
        names = localize(token, ctx.localizations)
        mapping[str(item_id)] = OrderedDict(
            [
                ("defidx", item_id),
                ("schema_name", scalar(item.get("name")) or scalar(resolved.get("name"))),
                ("item_name_token", token),
                ("english", names["en"]),
                ("schinese", names["zh_hans"]),
                ("tchinese", names["zh_hant"]),
                ("item_class", scalar(resolved.get("item_class"))),
                ("item_type_name", scalar(resolved.get("item_type_name"))),
                ("prefab", scalar(item.get("prefab"))),
                ("prefab_chain", ctx.item_prefab_chain(item)),
                ("slot_sources", sources),
                ("hidden", scalar(resolved.get("hidden"))),
            ]
        )

    ids = [int(key) for key in mapping]
    return OrderedDict(
        [
            ("name", "cs2-scoreboard-flair-defidx"),
            (
                "description",
                "Unofficial Counter-Strike 2 scoreboard flair item definition index map.",
            ),
            ("snapshot_date", ctx.snapshot_date),
            (
                "source",
                OrderedDict(
                    [
                        *ctx.source(include_entries=True).items(),
                        (
                            "rule",
                            "Include item definitions whose resolved inv_display_slot, flexible_loadout_slot, or flexible_loadout_category is flair0. Value 0 is reserved as a clear/no-flair sentinel and is not included as an item.",
                        ),
                    ]
                ),
            ),
            ("count", len(mapping)),
            ("id_ranges", build_ranges(ids)),
            ("items", mapping),
        ]
    )


def compact_from_full(full: dict[str, Any]) -> OrderedDict[str, Any]:
    compact_items: OrderedDict[str, Any] = OrderedDict()
    for key, item in full["items"].items():
        compact_items[key] = OrderedDict(
            [
                ("name", item.get("english") or item.get("schema_name")),
                ("en", item.get("english")),
                ("zh_hans", item.get("schinese")),
                ("zh_hant", item.get("tchinese")),
            ]
        )
    return OrderedDict(
        [
            ("name", "cs2-scoreboard-flair-defidx-compact"),
            ("description", "Compact Counter-Strike 2 scoreboard flair defidx name map."),
            ("snapshot_date", full["snapshot_date"]),
            ("count", full["count"]),
            (
                "note",
                "Keys are item definition indices. Value 0 is reserved as a clear/no-flair sentinel and is not included.",
            ),
            ("items", compact_items),
        ]
    )


def generate_item_definitions(ctx: SchemaContext) -> OrderedDict[str, Any]:
    items: OrderedDict[str, Any] = OrderedDict()
    for item_id in sorted(int(key) for key in ctx.items if str(key).isdigit()):
        item = ctx.items[str(item_id)]
        if not isinstance(item, dict):
            continue
        resolved = ctx.resolve_item(item)
        chain = ctx.item_prefab_chain(item)
        sources = slot_sources(resolved)
        schema_name = scalar(item.get("name")) or scalar(resolved.get("name"))
        item_class = scalar(resolved.get("item_class"))
        item_type_name = scalar(resolved.get("item_type_name"))
        entry = OrderedDict(
            [
                ("defidx", item_id),
                ("category", categorize_item(schema_name, item_class, item_type_name, chain, sources)),
                ("schema_name", schema_name),
                ("item_class", item_class),
                ("item_type_name", item_type_name),
                ("name", localized_block(scalar(resolved.get("item_name")), ctx.localizations)),
                (
                    "description",
                    localized_block(
                        scalar(resolved.get("item_description")) or scalar(resolved.get("description_string")),
                        ctx.localizations,
                    ),
                ),
                ("prefab", scalar(item.get("prefab"))),
                ("prefab_chain", chain),
            ]
        )
        for key, value in copy_scalar_fields(resolved, ITEM_SCALAR_FIELDS).items():
            add_if_present(entry, key, value)
        add_if_present(entry, "loadout", loadout_block(resolved))
        add_if_present(entry, "used_by_classes", used_by_classes_block(resolved))
        if sources:
            entry["scoreboard_flair"] = True
            entry["slot_sources"] = sources
        items[str(item_id)] = entry
    return numeric_dataset(
        ctx,
        "cs2-econ-id-index/item-definitions",
        "CS2 item definition indices from items_game.txt.",
        "item_defidx",
        items,
    )


def generate_paint_kits(ctx: SchemaContext) -> OrderedDict[str, Any]:
    section = merge_sections(ctx.items_game.get("paint_kits", {}))
    items: OrderedDict[str, Any] = OrderedDict()
    for paint_id in sorted(int(key) for key in section if str(key).isdigit()):
        kit = section[str(paint_id)]
        if not isinstance(kit, dict):
            continue
        entry = OrderedDict(
            [
                ("paint_kit", paint_id),
                ("schema_name", scalar(kit.get("name"))),
                (
                    "name",
                    localized_block(
                        scalar(kit.get("description_tag")) or scalar(kit.get("item_name")),
                        ctx.localizations,
                    ),
                ),
                ("description", localized_block(scalar(kit.get("description_string")), ctx.localizations)),
            ]
        )
        for key, value in copy_scalar_fields(kit, PAINT_SCALAR_FIELDS).items():
            add_if_present(entry, key, value)
        items[str(paint_id)] = entry
    return numeric_dataset(
        ctx,
        "cs2-econ-id-index/paint-kits",
        "CS2 paint kit IDs used by weapon finishes.",
        "paint_kit",
        items,
    )


def generate_sticker_kits(ctx: SchemaContext) -> OrderedDict[str, Any]:
    section = merge_sections(ctx.items_game.get("sticker_kits", {}))
    items: OrderedDict[str, Any] = OrderedDict()
    for sticker_id in sorted(int(key) for key in section if str(key).isdigit()):
        kit = section[str(sticker_id)]
        if not isinstance(kit, dict):
            continue
        entry = OrderedDict(
            [
                ("sticker_id", sticker_id),
                ("category", categorize_sticker(kit)),
                ("schema_name", scalar(kit.get("name"))),
                ("name", localized_block(scalar(kit.get("item_name")), ctx.localizations)),
                ("description", localized_block(scalar(kit.get("description_string")), ctx.localizations)),
            ]
        )
        for key, value in copy_scalar_fields(kit, STICKER_SCALAR_FIELDS).items():
            add_if_present(entry, key, value)
        items[str(sticker_id)] = entry
    return numeric_dataset(
        ctx,
        "cs2-econ-id-index/sticker-kits",
        "CS2 sticker, patch, graffiti spray, and tournament signature kit IDs.",
        "sticker_kit",
        items,
    )


def generate_music_definitions(ctx: SchemaContext) -> OrderedDict[str, Any]:
    section = merge_sections(ctx.items_game.get("music_definitions", {}))
    items: OrderedDict[str, Any] = OrderedDict()
    for music_id in sorted(int(key) for key in section if str(key).isdigit()):
        item = section[str(music_id)]
        if not isinstance(item, dict):
            continue
        entry = OrderedDict(
            [
                ("music_kit_id", music_id),
                ("schema_name", scalar(item.get("name"))),
                (
                    "name",
                    localized_block(
                        scalar(item.get("loc_name")) or scalar(item.get("item_name")) or scalar(item.get("name")),
                        ctx.localizations,
                    ),
                ),
                (
                    "description",
                    localized_block(
                        scalar(item.get("description_string")) or scalar(item.get("loc_description")),
                        ctx.localizations,
                    ),
                ),
            ]
        )
        for key, value in copy_scalar_fields(item, MUSIC_SCALAR_FIELDS).items():
            add_if_present(entry, key, value)
        items[str(music_id)] = entry
    return numeric_dataset(
        ctx,
        "cs2-econ-id-index/music-definitions",
        "CS2 music kit IDs.",
        "music_kit_id",
        items,
    )


def generate_keychains(ctx: SchemaContext) -> OrderedDict[str, Any]:
    section = merge_sections(ctx.items_game.get("keychain_definitions", {}))
    items: OrderedDict[str, Any] = OrderedDict()
    for keychain_id in sorted(int(key) for key in section if str(key).isdigit()):
        item = section[str(keychain_id)]
        if not isinstance(item, dict):
            continue
        entry = OrderedDict(
            [
                ("keychain_id", keychain_id),
                ("schema_name", scalar(item.get("name"))),
                ("name", localized_block(scalar(item.get("item_name")), ctx.localizations)),
                (
                    "description",
                    localized_block(
                        scalar(item.get("description_string")) or scalar(item.get("item_description")),
                        ctx.localizations,
                    ),
                ),
            ]
        )
        for key, value in copy_scalar_fields(item, KEYCHAIN_SCALAR_FIELDS).items():
            add_if_present(entry, key, value)
        items[str(keychain_id)] = entry
    return numeric_dataset(
        ctx,
        "cs2-econ-id-index/keychains",
        "CS2 weapon charm / keychain IDs.",
        "keychain_id",
        items,
    )


def generate_graffiti_tints(ctx: SchemaContext) -> OrderedDict[str, Any]:
    section = merge_sections(ctx.items_game.get("graffiti_tints", {}))
    items: OrderedDict[str, Any] = OrderedDict()
    for tint_id in sorted(section):
        value = section[tint_id]
        entry = OrderedDict([("id", tint_id)])
        if isinstance(value, dict):
            for key in sorted(value):
                output_key = "schema_id" if key == "id" else key
                add_if_present(entry, output_key, numeric_or_text(value[key]))
        else:
            entry["hex_color"] = scalar(value)
        items[tint_id] = entry
    return keyed_dataset(
        ctx,
        "cs2-econ-id-index/graffiti-tints",
        "CS2 graffiti tint identifiers and colors.",
        "graffiti_tint",
        items,
    )


def generate_pro_players(ctx: SchemaContext) -> OrderedDict[str, Any]:
    section = merge_sections(ctx.items_game.get("pro_players", {}))
    items: OrderedDict[str, Any] = OrderedDict()
    for player_id in sorted(int(key) for key in section if str(key).isdigit()):
        player = section[str(player_id)]
        if not isinstance(player, dict):
            continue
        entry = OrderedDict([("player_id", player_id)])
        for key in ("name", "code", "geo", "first_name", "last_name"):
            add_if_present(entry, key, scalar(player.get(key)))
        items[str(player_id)] = entry
    return numeric_dataset(
        ctx,
        "cs2-econ-id-index/pro-players",
        "CS2 tournament pro player IDs used by autographs and event items.",
        "pro_player_id",
        items,
    )


def generate_pro_teams(ctx: SchemaContext) -> OrderedDict[str, Any]:
    section = merge_sections(ctx.items_game.get("pro_teams", {}))
    items: OrderedDict[str, Any] = OrderedDict()
    for team_id in sorted(int(key) for key in section if str(key).isdigit()):
        team = section[str(team_id)]
        if not isinstance(team, dict):
            continue
        entry = OrderedDict([("team_id", team_id)])
        for key in ("tag", "name", "geo", "flag_image", "logo_image"):
            add_if_present(entry, key, scalar(team.get(key)))
        items[str(team_id)] = entry
    return numeric_dataset(
        ctx,
        "cs2-econ-id-index/pro-teams",
        "CS2 tournament team IDs used by stickers and event items.",
        "pro_team_id",
        items,
    )


def generate_item_sets(ctx: SchemaContext) -> OrderedDict[str, Any]:
    section = merge_sections(ctx.items_game.get("item_sets", {}))
    items: OrderedDict[str, Any] = OrderedDict()
    for set_id in sorted(section):
        item_set = section[set_id]
        if not isinstance(item_set, dict):
            continue
        members = item_set.get("items")
        entry = OrderedDict(
            [
                ("schema_name", set_id),
                ("name", localized_block(scalar(item_set.get("name")), ctx.localizations)),
                ("description", localized_block(scalar(item_set.get("description_string")), ctx.localizations)),
            ]
        )
        add_if_present(entry, "is_collection", numeric_or_text(item_set.get("is_collection")))
        if isinstance(members, dict):
            entry["item_count"] = len(members)
        items[set_id] = entry
    return keyed_dataset(
        ctx,
        "cs2-econ-id-index/item-sets",
        "CS2 item set and collection identifiers.",
        "item_set",
        items,
    )


def generate_summary(
    ctx: SchemaContext,
    datasets: OrderedDict[str, OrderedDict[str, Any]],
    item_definitions: OrderedDict[str, Any],
    sticker_kits: OrderedDict[str, Any],
) -> OrderedDict[str, Any]:
    item_categories = Counter(
        item.get("category", "unknown")
        for item in item_definitions["items"].values()
        if isinstance(item, dict)
    )
    sticker_categories = Counter(
        item.get("category", "unknown")
        for item in sticker_kits["items"].values()
        if isinstance(item, dict)
    )
    counts = OrderedDict(
        (filename.removesuffix(".json").replace("-", "_"), dataset["count"])
        for filename, dataset in datasets.items()
    )
    return OrderedDict(
        [
            ("name", "cs2-econ-id-index"),
            (
                "description",
                "Unofficial split index of CS2 econ-related IDs. ID spaces are intentionally separate.",
            ),
            ("snapshot_date", ctx.snapshot_date),
            ("source", ctx.source(include_entries=True)),
            ("counts", counts),
            ("item_definition_categories", OrderedDict(sorted(item_categories.items()))),
            ("sticker_kit_categories", OrderedDict(sorted(sticker_categories.items()))),
            (
                "warning",
                "Do not mix ID spaces: item defidx, paint kit, sticker kit, music kit, keychain, team id, and player id are different domains.",
            ),
        ]
    )


def generate_all(cs2_root: Path, snapshot_date: str) -> OrderedDict[str, OrderedDict[str, Any]]:
    ctx = SchemaContext(cs2_root, snapshot_date)
    item_definitions = generate_item_definitions(ctx)
    paint_kits = generate_paint_kits(ctx)
    sticker_kits = generate_sticker_kits(ctx)
    music_definitions = generate_music_definitions(ctx)
    keychains = generate_keychains(ctx)
    graffiti_tints = generate_graffiti_tints(ctx)
    pro_players = generate_pro_players(ctx)
    pro_teams = generate_pro_teams(ctx)
    item_sets = generate_item_sets(ctx)
    scoreboard_flair = generate_scoreboard_flair(ctx)
    scoreboard_flair_compact = compact_from_full(scoreboard_flair)

    broad = OrderedDict(
        [
            ("item-definitions.json", item_definitions),
            ("paint-kits.json", paint_kits),
            ("sticker-kits.json", sticker_kits),
            ("music-definitions.json", music_definitions),
            ("keychains.json", keychains),
            ("graffiti-tints.json", graffiti_tints),
            ("pro-players.json", pro_players),
            ("pro-teams.json", pro_teams),
            ("item-sets.json", item_sets),
        ]
    )
    summary = generate_summary(ctx, broad, item_definitions, sticker_kits)
    return OrderedDict(
        [
            ("summary.json", summary),
            *broad.items(),
            ("scoreboard-flair-defidx.json", scoreboard_flair),
            ("scoreboard-flair-defidx.compact.json", scoreboard_flair_compact),
        ]
    )


def write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def assert_no_local_paths(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    found = [marker for marker in LOCAL_PATH_MARKERS if marker in text]
    if found:
        raise AssertionError(f"{path} contains local path markers: {found}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate CS2 econ ID reference JSON files.")
    parser.add_argument(
        "--cs2-root",
        required=True,
        type=Path,
        help="Path to the CS2 game/csgo directory containing pak01_dir.vpk",
    )
    parser.add_argument("--output-dir", type=Path, default=Path("data"))
    parser.add_argument(
        "--snapshot-date",
        default=date.today().isoformat(),
        help="Snapshot date to record in JSON metadata",
    )
    args = parser.parse_args()

    outputs = generate_all(args.cs2_root, args.snapshot_date)
    for filename, data in outputs.items():
        path = args.output_dir / filename
        write_json(path, data)
        assert_no_local_paths(path)
        print(f"wrote {path} ({data.get('count', 'summary')} items)")


if __name__ == "__main__":
    main()
