# FF7: The First Soldier — Offline Preservation (PC)

Final Fantasy VII: The First Soldier shut down in January 2023. This is the first fan preservation project brings version 1.0.28 back, offline, with native OpenXR VR and the game's own bots, bosses and events.

> **Language:** English | [Português (Brasil)](README.pt-BR.md)

[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)](LICENSE)
[![Platform: Windows 10/11](https://img.shields.io/badge/Platform-Windows%2010%2F11%20x64-0078D6.svg)](#system-requirements)
[![Game version: 1.0.28](https://img.shields.io/badge/Game%20version-1.0.28%20(UE%204.25)-informational.svg)](#quick-start)

A local server, patcher and launcher that let *Final Fantasy VII: The First Soldier*
(`com.square_enix.android_googleplay.ff7fsww`, version **1.0.28**) run on a Windows PC after its official
servers were shut down in January 2023. The Android game runs unmodified in logic inside an Android
emulator; a local Python server answers the requests the official servers used to handle (account,
lobby, shop, match results).

> ### Legal notice
> - This project is **not affiliated with or endorsed by Square Enix / Ateam**.
> - This repository **contains no game files, scripts or keys**. Changes to the game's own scripts are
>   kept as diffs (`patches/lua/*.patch`) and applied on your computer to your own copy.
> - You need your own backup of version **1.0.28** (see [Quick start](#quick-start)).
> - Non-commercial preservation project, licensed under [GPL-3.0](LICENSE).

<p align="center">
  <img src="docs/images/screenshot-01.jpg" width="49%" alt="Squad in the helicopter before the drop">
  <img src="docs/images/screenshot-02.jpg" width="49%" alt="Battle Royale match in Midgar">
</p>
<p align="center">
  <img src="docs/images/screenshot-04.jpg" width="98.5%" alt="Sephiroth in the Midgar Slums">
</p>
<p align="center">
  <img src="docs/images/screenshot-05.jpg" width="49%" alt="Seventh Heaven in the Midgar Slums">
  <img src="docs/images/screenshot-06.jpg" width="49%" alt="First-person view in VR">
</p>

---

## Quick start

1. Download or clone this repository.
2. Put your **v1.0.28** backup in [`game/`](game/README.md), either:
   - `ff7fs-1.0.28-dlc.zip`, holding `PersistentDownloadDir/` (the 35 DLC paks) and `ff7fs-1.0.28.xapk` at its root, or
   - a NoxPlayer backup (`.npbk`) of your own 64-bit install, converted into that archive on the first run.
3. Double-click **`Play FF7FS.bat`**.

The first launch downloads the portable tools into `runtime/` (Python 3.12, Temurin JDK 21, Android SDK,
emulator and Android 15 system image, apktool, luac 5.3), builds the patched game into `build/`, creates a
dedicated Android emulator (`FF7FS_API35`, port 5558), installs the game and its DLC, and opens it. This can
take a while depending on your connection. Later launches reuse everything and only rebuild what changed.

No separate Python installation is needed: the launcher downloads its own portable copy.

---

## Status and limitations

What works:
- Lobby and menus offline: Barracks, Shop, Collection, Chocobo Farm, Profile, Season Pass 1–5.
- Battle Royale matches against the game's native bots on Midgar Slums (S4) and Midgar Upper Plate (S4).
  Bosses and events run on the game's own systems and official 1.0.28 tables.
- Post-match result screens, records and progression, saved in `userdata/`.
- Keyboard and mouse. Gamepads are not working on PC yet (see [Controls](docs/CONTROLS.md#gamepad)).
- Multiplayer on the local network (LAN), experimental.

Limitations:
- No online multiplayer over the internet (multiplayer matches on the same server worked, but are still under development)
- Post-match reward amounts (XP, Gil, Moogle Medals, Season Pass stars) are **estimates**: the original
  formulas ran on the official server and were not preserved. Other reconstructed data is marked as
  inferred in the code (facial color ranges, appearance presets).
- Only version 1.0.28 is supported. Windows only; hardware virtualization is required.

Additions that are not part of the original game, all optional:
- **Laya**, an AI teammate/player (Lobby toggle, off by default; optional neural model via `Setup Laya.bat`).
- **Buster Sword Mimic** ornaments (`settings.ini`, `[Gameplay] buster_sword`).
- **Legend hero transformation** when landing with the FF7 body skins (see [docs/CONTROLS.md](docs/CONTROLS.md#legend-heroes)).
- **Brazilian Portuguese** translation (`settings.ini`, `[Gameplay] language`).

---

## Settings

Edit `settings.ini` in the repository folder and restart the game. It covers resolution, render scale,
frame-rate cap, graphics preset, window mode, on-screen FPS counter, volume, Laya, game language, mouse
sensitivity and the emulator's RAM and CPU cores. Each option is documented in the file.

---

## System requirements

| Component | Minimum | Recommended |
|---|---|---|
| **OS** | Windows 10 64-bit (2004 or later) | Windows 11 64-bit |
| **CPU** | 4 cores with virtualization (VT-x / AMD-V) and Windows Hypervisor Platform | 6+ cores |
| **RAM** | 12 GB (8 GB go to the emulator by default) | 16 GB or more |
| **GPU** | Vulkan 1.1 | AMD or NVIDIA (tested on Radeon integrated graphics and RTX 3060 Ti) |
| **Disk** | ~20 GB free (`game/`, `runtime/`, `build/`, emulator) | SSD |

---

## Repository layout

| Folder | In Git | Purpose |
|---|:---:|---|
| `server/` | Yes | Local server: lobby routes, Ninja protocol codec, DNS, LAN multiplayer, Laya service |
| `patches/` | Yes | `libUE4.so` patches, AppGuard removal from the APK, `Engine.ini`, Lua diffs |
| `mods/` | Yes | Lua modules written for this project and the pak/catalog builders |
| `bootstrap/` | Yes | Runtime download, key reading, emulator creation, incremental build |
| `launcher/` | Yes | Windows launcher (`iniciar.ps1`), C# sources of the launcher and mouse helper, key layouts |
| `tools/` | Yes | Contributor tools (`dev_lua.py`, patch applier, repository audit) |
| `docs/` | Yes | [Controls](docs/CONTROLS.md), [Protocol](docs/PROTOCOL.md), [Modding](docs/MODDING.md), [Troubleshooting](docs/TROUBLESHOOTING.md) |
| `game/` | No | Your game backup |
| `runtime/` | No | Downloaded portable tools |
| `build/` | No | Built APKs, paks, catalog, certificates, keystore, executables |
| `userdata/` | No | Saves (`player.json`, `multiplayer.db`) and logs; kept across updates |

---

## Documentation

- [ARCHITECTURE.md](ARCHITECTURE.md) — how the pieces fit together.
- [CONTRIBUTING.md](CONTRIBUTING.md) — development workflow and rules for pull requests.
- [docs/CONTROLS.md](docs/CONTROLS.md) — keyboard, mouse and gamepad.
- [docs/PROTOCOL.md](docs/PROTOCOL.md) — network layout and the Ninja protocol.
- [docs/MODDING.md](docs/MODDING.md) — Lua, server and DataTable changes.
- [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) — common problems.

---

## Contributing

Contributions are welcome. Read [CONTRIBUTING.md](CONTRIBUTING.md) first; every pull request is checked by
`tools/verify_clean_repo.py` so that no game files or keys enter the repository.

### Special thanks

To the players who helped solve the black 3D world on NVIDIA graphics cards (fixed in v1.1.0):

- **DylShock**, who found the cause and the fix.
- **KaiserLn**, who tested emulator settings and versions one by one on an NVIDIA card.
- **Apprehensive_Fan_700**, who ran the Vulkan validation on NVIDIA that narrowed the problem down.

---

## Credits

- Developed by **[p3maker](https://github.com/p3maker)**.
- *Final Fantasy VII: The First Soldier* was developed by Ateam Entertainment and published by Square Enix.
- Third-party tools downloaded at first launch: Python, Eclipse Temurin, the Android SDK and Emulator,
  apktool and Lua 5.3, each under its own license. The optional Laya model
  (`convaiinnovations/laya-multilingual`) is downloaded only if you run `Setup Laya.bat`.

## License

Copyright (C) 2026 p3maker. The source code in this repository is licensed under the
**GNU General Public License v3.0** — see [LICENSE](LICENSE).
*Final Fantasy VII: The First Soldier* and all related names, trademarks and assets belong to
Square Enix Co., Ltd. and Ateam Entertainment Inc.
