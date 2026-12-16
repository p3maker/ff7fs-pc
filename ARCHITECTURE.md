# Architecture

How the PC version of the *Final Fantasy VII: The First Soldier* preservation project (UE 4.25, v1.0.28)
is put together.

## 1. Overview

```mermaid
flowchart LR
    subgraph Guest["Android 15 emulator (FF7FS_API35, port 5558)"]
        UE["libUE4.so (patched; ARM code runs through the image's ARM translation)"]
        SLUA["slua (Lua 5.3) + pakchunk9976_luamod_P"]
        PAKS["pakchunk0 + 35 DLC paks + project paks"]
        IPT["iptables + local root certificate"]
    end

    subgraph Host["Windows host"]
        LAUNCH["Play FF7FS.bat / Play FF7FS.exe / iniciar.ps1 / FF7FSMouse.exe"]
        DNS["server/ff7fs_dns.py (:15354)"]
        SRV["server/ff7fs_server.py (:18080 / :18443)"]
        LOBBY["server/lobby.py + mp_state.py + ninja_codec.py"]
        LAYA["server/laya_brain.py (:18099, optional)"]
        DB["userdata/player.json + multiplayer.db"]
    end

    LAUNCH --> Guest
    UE --> SLUA
    SLUA --> PAKS
    UE --> IPT
    IPT --> DNS
    IPT --> SRV
    SRV --> LOBBY
    LOBBY --> DB
    SLUA -. "telemetry and Laya requests" .-> LAYA
```

Game logic (gameplay, AI, bosses, rules) stays in the client: `libUE4.so`, Blueprints, Lua scripts and
DataTables. The server only replaces what the official online services did.

## 2. Subsystems

### 2.1 Build and key reading (`bootstrap/`)

The repository contains no game files, scripts or keys; everything game-derived is built locally from the
user's backup in `game/`.
- `bootstrap/extract_keys.py` reads `lib/arm64-v8a/libUE4.so` from `game/ff7fs-1.0.28-dlc.zip` →
  `ff7fs-1.0.28.xapk` (unwrapped once into `build/cache/`) → `config.arm64_v8a.apk`, checks its v1.0.28
  SHA-256, and reads the Pak and Lua AES keys **in memory only**.
- `bootstrap/nox_backup.py` is used when `game/` holds a NoxPlayer backup (`.npbk`) instead of the zip. It
  reads the backup read-only (uncompressed 7z → sparse VMDK → ext4 `/data`), copies only the three installed
  splits (checked against the official v1.0.28 size and CRC-32) and `PersistentDownloadDir/`, and writes
  the standard `game/ff7fs-1.0.28-dlc.zip` once. Nothing else in the backup is read.
- `bootstrap/fetch_runtime.py` downloads the portable tools into `runtime/` and checks their SHA-256
  (Python 3.12 embeddable, Temurin JDK 21, Android SDK platform-tools, build-tools, emulator and Android 15
  `google_apis` x86_64 image, apktool, luac 5.3).
- `bootstrap/build_all.py` builds everything into `build/` and records fingerprints of its inputs in
  `build/.provisioned.json`, so later runs only rebuild what changed.
- Tools that fail on non-ASCII Windows paths (`aapt2`, `apktool`, `zipalign`) run in `%TEMP%\ff7fs_build_*`.

### 2.2 Network and Ninja protocol (`server/`)

- **DNS and TLS:** `server/gen_certs.py` creates a root certificate and a TLS certificate per machine in
  `build/certs/`. At launch, `launcher/iniciar.ps1` installs the root certificate in the emulator and adds
  `iptables` rules that send the official endpoints to `10.0.2.2:18080/18443` and the DNS to
  `10.0.2.2:15354`.
- **Ninja protocol (`server/ninja_codec.py`):** MessagePack payloads in the game's Ninja frame
  (AES-128-CBC, SHA-256-based MAC); see [docs/PROTOCOL.md](docs/PROTOCOL.md).
- **Lobby and multiplayer (`server/lobby.py`, `mp_state.py`, `mp_db.py`, `player_db.py`):** `@route("/...")`
  handlers for profile, Barracks, Chocobo Farm, Shop, Collection, Season Pass 1–5, match results and
  matchmaking, using `build/data/catalog.json` (built from the user's v1.0.28 DataTables). The profile and
  LAN accounts, friends, chat and rooms are stored in `userdata/player.json` and `userdata/multiplayer.db`.

### 2.3 APK and `libUE4.so` patches (`patches/apk/`, `patches/binary/`)

- **AppGuard removal (`patches/apk/patch_base.py`):** decodes the base APK, removes the AppGuard libraries
  (`libloader.so`, `libdiresu.so`) and assets (`agconfig`, `agmetainfo`, `m8a`), stubs its hooks in
  `Diresu.smali` and `GameActivity.smali`, and re-signs the splits (`base`, `config.arm64_v8a`, `obbassets`)
  with a keystore generated on the user's machine (`build/keystore/local-preservation.jks`).
- **`libUE4.so` patches (`patches/binary/patch_libue4.py`, `patch_manifest.json`):**
  - level streaming of Midgar without the dedicated game server;
  - pins the outbound Ninja cipher to AES-128-CBC;
  - guards missing World references and restores dynamic NavMesh generation for bots.

  Each patch checks the exact original bytes first and stops if the binary is not v1.0.28.

### 2.4 Lua changes (`patches/lua/`, `mods/lua/`, `mods/paks/build_lua_pak.py`)

The client loads its Lua 5.3 scripts from `pakchunk0` (AES-256 encrypted). UE 4.25 gives priority to
`*_P.pak` files in `Saved/Paks/`. The Lua pak is built like this:
1. Read the scripts that have a patch directly from the XAPK (`obbassets.apk` → `pakchunk0`) through
   `nested_pak.py`, without extracting the 1.2 GB OBB.
2. Apply the unified diffs in `patches/lua/` with `tools/apply_lua_patches.py`, keeping CRLF line endings.
3. Add the modules written for this project from `mods/lua/` (for example `System/LayaDirector.lua`).
4. Check every script with `luac53 -p`.
5. Encrypt with the in-memory Lua key, pad with spaces (`0x20`; `0x00` breaks the native loader) and write
   `build/mods/pakchunk9976_luamod-Android_ASTC_P.pak`.

Every change inside a game script is marked `-- [FF7FS local preservation]`.

### 2.5 Data paks and catalog (`mods/paks/`)

| Pak | Content |
|---|---|
| `pakchunk9812_Costa` | Optional, locally built scenery. The launcher verifies its SHA-256 and disables ANGLE's `preferDeviceLocalMemoryHostVisible` for the AVD session to avoid exhausting the 256 MiB heap observed on Radeon. The mode button requires the mounted `/Game/ScenarioMods/Costa/M_Costa` material. Selecting it streams the map during Training and waits for a solid floor. |
| `pakchunk9814_CostaGameplay` | Optional dynamic navigation for Training, Costa navigation bounds, sky and debug collision materials. The local builder derives the Training override from DLC 7993. The Lua mod reads the authored `System/CostaGameplayData.lua` layout for 12 bots and 56 pickup locations. |
| `pakchunk9976_luamod` | Patched Lua scripts (2.4) |
| `pakchunk9977_seasonart` | Season 1–4 header art for the season selector. 1.0.28 ships only the Final Season atlas; Seasons 1–4 are generated (marked as generated in `build_season_art_pak.py`), or taken from older XAPKs placed in `game/optional/` |
| `pakchunk9978_nativebots` | Bot settings with the official `DT_BotSettingByMapMaster` dive rates (40% Slums / 30% City) |
| `pakchunk9979_navbounds` | NavMesh bounds copied from `MidgarSlum_Tutorial_NavMesh` and widened for `MidgarSlumS4` and `MidgarCityS4`, so bots can navigate with runtime NavMesh generation |
| `pakchunk9981_ptbr` | Brazilian Portuguese text (`patches/ptbr_overrides.json`) |

Bosses and events (Bahamut, Extra Missions such as Cloud Shadow, Guard Scorpion, Retro and MWAM) have no
override: they follow the game's own systems and the official 1.0.28 DataTables.

`build/data/catalog.json` is built by `dump_masters.py`, `build_asset_index.py` and `build_catalog.py`
from the v1.0.28 DataTables and the assets present in `pakchunk0` and the 35 DLC paks.

### 2.6 Laya (optional, `mods/lua/System/LayaDirector.lua`, `server/laya_brain.py`)

An AI player added by this project; it is off by default.
- **In the game (`LayaDirector.lua`):** line-of-sight and collision traces, door/window/stair detection,
  A\* path following, looting, healing and combat.
- **On the host (`server/laya_brain.py`, `127.0.0.1:18099`):** picks tactics with a heuristic by default,
  or with an optional local neural model (`bootstrap/fetch_laya_model.py`).
- **Telemetry:** matches can send JSONL telemetry to `/mp/telemetry` (`userdata/logs/telemetry/latest.jsonl`),
  readable with `tools/analyze_laya_match.py`.

## 3. Folders

| Folder | Lifecycle | Safe to delete? |
|---|---|---|
| `server/`, `patches/`, `mods/`, `bootstrap/`, `launcher/`, `tools/`, `docs/` | In Git | No |
| `game/` | Supplied once by the user | No (needed for rebuilds) |
| `runtime/` | Downloaded by `fetch_runtime.py` | Yes (downloaded again) |
| `build/` | Built from `game/` and the patches | Yes (rebuilt on next launch) |
| `userdata/` | Saves, multiplayer database, logs | Back it up first: it holds your progress |
