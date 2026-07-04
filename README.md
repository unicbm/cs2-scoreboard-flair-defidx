# CS2 Scoreboard Flair Defidx

Unofficial Counter-Strike 2 scoreboard flair item definition index map.

This repository maps CS2 scoreboard flair / medal display values to item definition indices (`defidx`). It is intended for plugin and tooling authors who need to understand values written to `CCSPlayerController_InventoryServices.m_rank`.

## Data

- [`data/scoreboard-flair-defidx.json`](data/scoreboard-flair-defidx.json): full schema-derived table with prefab, token, class, slot-source, and localized names.
- [`data/scoreboard-flair-defidx.compact.json`](data/scoreboard-flair-defidx.compact.json): small lookup table for UI/tools.
- Snapshot date: `2026-07-04`
- Item count: `621`
- Value `0` is reserved as a clear / no-flair sentinel and is not included as an item.

The map was generated from a CS2 VPK snapshot by resolving item definitions whose `inv_display_slot`, `flexible_loadout_slot`, or `flexible_loadout_category` is `flair0`.

## Format

Each full entry is keyed by the item definition index:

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

The compact file keeps only display names:

```json
{
  "874": {
    "name": "5 Year Veteran Coin",
    "en": "5 Year Veteran Coin",
    "zh_hans": "5 年老兵硬币",
    "zh_hant": "5 年老兵硬幣"
  }
}
```

## CounterStrikeSharp Note

`CCSPlayerController_InventoryServices.m_rank` is commonly exposed as a `MedalRank_t` array by generated CS2 schema bindings. In observed CS2 demo and scoreboard behavior, the displayed flair values are item definition indices such as `874`, `4974`, `5313`, and `6132`, not only the small `MedalRank_t` enum values `0..4`.

A plugin that intentionally controls a bot or replay presentation layer can write a raw defidx by casting it through the generated enum type, then marking the array element changed:

```csharp
var inventory = player.InventoryServices;
if (inventory != null)
{
    var ranks = inventory.Rank;
    var defidx = 874u;

    for (var i = 0; i < ranks.Length; i++)
    {
        ranks[i] = (MedalRank_t)defidx;
        Utilities.SetStateChanged(
            player,
            "CCSPlayerController_InventoryServices",
            "m_rank",
            i * sizeof(uint));
    }
}
```

Treat this as display-state manipulation, not as real inventory ownership. Avoid applying cosmetic or identity changes to real players without a very clear reason and server-policy review.

## Ownership And License

No license is granted for Valve / Counter-Strike 2 derived data.

Counter-Strike, Counter-Strike 2, and the original item schema and localization data are property of Valve Corporation. This repository is unofficial and is not affiliated with Valve.
