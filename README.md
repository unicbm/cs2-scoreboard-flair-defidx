# CS2 Scoreboard Flair Defidx

Unofficial Counter-Strike 2 scoreboard flair item definition index map.

This repository maps CS2 scoreboard flair / medal display values to item definition indices (`defidx`). It is intended for plugin and tooling authors who need to understand values written to `CCSPlayerController_InventoryServices.m_rank`.

## Data

- [`data/scoreboard-flair-defidx.json`](data/scoreboard-flair-defidx.json)
- Snapshot date: `2026-07-04`
- Item count: `621`
- Value `0` is reserved as a clear / no-flair sentinel and is not included as an item.

The map was generated from a CS2 VPK snapshot by resolving item definitions whose `inv_display_slot`, `flexible_loadout_slot`, or `flexible_loadout_category` is `flair0`.

## Format

Each entry is keyed by the item definition index:

```json
{
  "874": {
    "defidx": 874,
    "schema_name": "Five Year Service Coin",
    "item_name_token": "#CSGO_CollectibleCoin_FiveYearService",
    "english": "5 Year Veteran Coin",
    "schinese": "5 年老兵硬币",
    "tchinese": "5 年老兵硬幣",
    "item_class": "collectible_item",
    "item_type_name": "#CSGO_Type_Collectible",
    "prefab": "collectible_untradable_coin",
    "prefab_chain": ["collectible_untradable_coin", "collectible_untradable", "collectible"],
    "slot_sources": ["inv_display_slot", "flexible_loadout_slot", "flexible_loadout_category"],
    "hidden": null
  }
}
```

## Notes

`CCSPlayerController_InventoryServices.m_rank` is commonly exposed as a `MedalRank_t` array by generated CS2 schema bindings. In observed CS2 demo and scoreboard behavior, the displayed flair values are item definition indices such as `874`, `4974`, `5313`, and `6132`, not only the small `MedalRank_t` enum values `0..4`.

This repository does not claim that every listed item is safe or appropriate to apply on a public server. Treat it as a schema-derived reference table.

## Ownership And License

No license is granted for Valve / Counter-Strike 2 derived data.

Counter-Strike, Counter-Strike 2, and the original item schema and localization data are property of Valve Corporation. This repository is unofficial and is not affiliated with Valve.
