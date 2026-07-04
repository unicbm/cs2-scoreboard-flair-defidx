# CS2 Econ ID Spaces

CS2 econ data contains several independent numeric domains. The same integer can be meaningful in more than one domain, so callers should carry the domain name with the value.

## Domains

| Domain | File | Key field | Meaning |
| --- | --- | --- | --- |
| Item definition | `data/item-definitions.json` | `defidx` | Base item definitions such as weapons, knives, gloves, agents, containers, tools, coins, pins, and map tokens. |
| Paint kit | `data/paint-kits.json` | `paint_kit` | Weapon finish / skin pattern ID. |
| Sticker kit | `data/sticker-kits.json` | `sticker_id` | Stickers, patches, graffiti sprays, team stickers, and autograph stickers. |
| Music kit | `data/music-definitions.json` | `music_kit_id` | Music kit definition ID. |
| Keychain | `data/keychains.json` | `keychain_id` | Weapon charm / keychain definition ID. |
| Graffiti tint | `data/graffiti-tints.json` | `id` | Named graffiti color tint. |
| Pro player | `data/pro-players.json` | `player_id` | Tournament player metadata referenced by autograph stickers. |
| Pro team | `data/pro-teams.json` | `team_id` | Tournament team metadata referenced by team stickers. |
| Item set | `data/item-sets.json` | `schema_name` | Collection / set identifier. |

## Practical Rules

- Do not compare IDs across files without checking the domain first.
- `scoreboard-flair-defidx.json` values are item definition indices, not a separate medal enum.
- `0` can be a valid ID in some domains, such as the default paint kit and default sticker kit, but it is the clear / no-flair sentinel for scoreboard flair.
- Tournament sticker rows can reference `tournament_event_id`, `tournament_team_id`, and `tournament_player_id`; those are metadata references, not sticker IDs.
- The JSON files are generated from a local CS2 VPK snapshot and intentionally omit local filesystem paths.

## Example

A weapon skin usually needs at least two domains:

```json
{
  "defidx": 7,
  "paint_kit": 711
}
```

`7` identifies the AK-47 item definition. `711` identifies the Code Red paint kit. Treating `711` as an item `defidx` would be a domain error.
