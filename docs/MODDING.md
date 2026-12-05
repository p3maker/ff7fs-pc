# Modding

Mods are written so that no game content is ever committed or distributed: they are diffs or builders that
run on the user's own backup. Commands use `runtime\python\python.exe`, downloaded on first launch.

## 1. Lua

There are two places for Lua code:

1. **`patches/lua/<path>.lua.patch`** — unified diffs applied on top of the original v1.0.28 scripts, which
   are extracted from the user's XAPK.
2. **`mods/lua/<path>.lua`** — new modules written for this project (for example
   `mods/lua/System/LayaDirector.lua`).

The edit loop is described in [CONTRIBUTING.md](../CONTRIBUTING.md#2-changing-lua-scripts).

Things to know about slua and UE 4.25:
- Lua 5.3: `goto` and `::label::` are supported.
- Keep **CRLF** line endings.
- The Lua pak is padded with spaces (`0x20`), never `0x00`, which breaks the native loader;
  `mods/paks/build_lua_pak.py` handles this.
- `widget:GetName()` does not exist in slua; use `tostring(widget)`. Position widgets through `widget.Slot`
  (`SetAnchors(FAnchors())`, `SetAlignment`, `SetPosition`).
- `K2_GetActorLocation().Z` of a character is the capsule center (about 88 cm above the ground).
- New globals are blocked by the game's Lua environment; store shared values in an existing table such as
  `Global`.
- Use `ff7fsLog("...")` to write to the game's Lua log (`files/ff7fs_lua.log` on the device).

## 2. DataTables and data paks (`mods/paks/`)

Never commit `.uasset` or `.uexp` files. Write a Python builder in `mods/paks/` that reads the original
DataTable from the XAPK (`nested_pak.open_obb_pak`) or from a DLC pak (`nested_pak.open_dlc_pak`), both read
from `game/ff7fs-1.0.28-dlc.zip`, changes only the needed properties in memory, and writes an unencrypted
UE 4.25 Pak v9 (`*_P.pak`) into `build/mods/`.

Examples: `mods/paks/build_native_bots_pak.py` (`pakchunk9978_nativebots`) and
`mods/paks/build_navmesh_pak.py` (`pakchunk9979_navbounds`).

Official DataTables are the reference for gameplay values; an override should reproduce official data or
replace what only existed on the official servers.

## 3. `libUE4.so` patches (`patches/binary/`)

Every patch checks the exact original bytes before writing. Never commit a patched `.so`; describe patches
as offset and byte rules in `patches/binary/`.
