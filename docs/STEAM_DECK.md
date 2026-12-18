# Final Fantasy VII: The First Soldier — Steam Deck (SteamOS + Waydroid) Setup Guide

> **Credits & Attribution:**
> Built on **[p3maker](https://github.com/p3maker)**'s [`ff7fs-pc`](https://github.com/p3maker/ff7fs-pc) offline preservation server, ListenServer patches, AI bot director (`LayaDirector`), dynamic bot navmeshes, and Lua mod pipeline. This is a non-commercial fan preservation project unaffiliated with Square Enix.

---

## 1. Architecture Overview

Running *FF7: The First Soldier* (`v1.0.28`) natively in SteamOS Gaming Mode combines four layers:

1. **Host Offline Backend (`ff7fs-pc`):**
   - `ff7fs_dns.py` (UDP `15354`) — local DNS resolution
   - `ff7fs_server.py` (HTTP `18080` / HTTPS `18443`) — offline login, lobby, and match server
   - `laya_brain.py` (Port `18099`) — neural & behavior-tree AI bot controller
2. **Display & Container (`Gamescope` + `cage` + `Waydroid`):**
   - Launches Waydroid running LineageOS 20.0 (`Android 13`, `waydroid_x86_64`) inside Gamescope via `cage`.
3. **Android Boot Hook (user-created, e.g. `/usr/local/bin/ff7fs-waydroid-hook.sh`):**
   - Redirects `waydroid0` DNS (`53`) and HTTP/HTTPS (`80`, `443`, `8080`) traffic to `192.168.240.1` via `iptables` NAT, enables `net.ipv4.conf.waydroid0.route_localnet=1` (scoped to `waydroid0`), disables Private DNS, and bind-mounts the local Root CA (`f6dccb90.0`).
4. **UE4 Client Mods (`Saved/Paks`):**
   - `pakchunk9976_luamod-Android_ASTC_P.pak` (Patched Lua scripts + L2/R2 trigger bindings)
   - `pakchunk9977_seasonart-Android_ASTC_P.pak` (Season artwork)
   - `pakchunk9978_nativebots-Android_ASTC_P.pak` (Native bot support)
   - `pakchunk9979_navbounds-Android_ASTC_P.pak` (Dynamic bot navmesh bounds)
   - `pakchunk9981_ptbr-Android_ASTC_P.pak` (Localization)

---

## 2. SteamOS & Waydroid Fixes

### A. Resolving the `C02` Network Connection Error
- **Cause:** Android 13 ignores user-installed SSL certificates for app HTTPS traffic and defaults to Private DNS.
- **Fix:** On Android boot, bind-mount the local Root CA (`f6dccb90.0`) directly into `/system/etc/security/cacerts` and `/apex/com.android.conscrypt/cacerts`, disable Private DNS (`settings put global private_dns_mode off`), and route `waydroid0` traffic via `iptables` NAT to `192.168.240.1`.

### B. PipeWire Audio Routing (Title Screen, 3D Lobby & Matches)
- **Cause:** Waydroid's LXC container lacks `/run/user/1000/pulse`, `/dev/pulse` defaults to `0700` permissions blocking Android's `audioserver` user, and SteamOS PipeWire can default to an unused HDMI output.
- **Fix:**
  1. Add `lxc.mount.entry = /run/user/1000/pulse dev/pulse none bind,create=dir 0 0` to `/var/lib/waydroid/lxc/waydroid/config` and `config_session`.
  2. Add an Android init `.rc` overlay (`/var/lib/waydroid/overlay/system/etc/init/audio.rc`) to `chmod 0755 /dev/pulse`, export `PULSE_SERVER=unix:/dev/pulse/native`, and maximize `STREAM_MUSIC`.
  3. Disable unused HDMI audio profiles (`alsa_card.pci-0000_04_00.1 off`) and pin PipeWire sink-inputs to the Steam Deck internal speakers (`alsa_output.pci-0000_04_00.5-platform-acp5x_mach.0.HiFi__Speaker__sink`).

### C. Thumbsticks & Face Buttons (Gaming Mode)
- **Cause:** Android 13 classifies Steam Deck's virtual Xbox 360 controller (`045e:028e` / `28de:11ff`) as an internal keyboard/touch device, `persist.waydroid.fake_touch="*"` steals focus from the gamepad, and UE4 expects right-stick axes on `Z`/`RZ` rather than Xbox `ABS_RX`/`ABS_RY` (`0x03`/`0x04`).
- **Fix:**
  1. Set `persist.waydroid.fake_touch = ` (empty) in `waydroid.cfg`.
  2. Copy the ready-made `.idc` and `.kl` overlay files from `contrib/steamdeck/waydroid-overlay/usr/` into `/var/lib/waydroid/overlay/system/usr/` (covers `045e:028e`, `28de:11ff`, and `28de:11fe`). The `.idc` files mark the virtual gamepad as an external non-keyboard device:
     ```ini
     device.internal = 0
     keyboard.builtIn = 0
     cursor.mode = navigation
     ```
  3. The matching `.kl` files under `contrib/steamdeck/waydroid-overlay/usr/keylayout/` map the right stick (`axis 0x03 Z`, `axis 0x04 RZ`) and triggers (`axis 0x02 BRAKE`, `axis 0x05 GAS`) into `/var/lib/waydroid/overlay/system/usr/keylayout/`.

---

## 3. Full L2 / R2 Trigger Support (Aim & Fire)

### Why This Is Needed
Steam Deck's virtual `xpad` driver sends L2 and R2 as single-ended analog axes (`ABS_Z 0x02` / `ABS_RZ 0x05`), which Android `.kl` files cannot convert into digital `BUTTON_L2` / `BUTTON_R2` presses. Meanwhile, keyboard events sent over `wayland_keyboard` are only recognized in battle if explicitly bound in `System/KeyConfig.lua`.

### Step 1: `System/KeyConfig.lua` (included in `patches/lua/System/KeyConfig.lua.patch`)
Inside `ff7fsBindArrowCamera` in `System/KeyConfig.lua`, `LeftBracket` (`[`) is mapped to **Aim** (`Define.InputActionType.HOLD_AIM`) and `RightBracket` (`]`) to **Fire** (`Define.InputActionType.ATTACK`), alongside all existing PC keyboard/mouse and gamepad bindings:

```lua
-- [FF7FS local preservation] LeftBracket ([) = Aim (HOLD_AIM), RightBracket (]) = Fire (ATTACK)
StKeyConfigLibrary.UpdateActionMappingByKeyName( Define.InputActionType.HOLD_AIM, "LeftBracket", "None", "LeftBracket", "None", playerController, UEDataStore.getWorldContext() )
StKeyConfigLibrary.UpdateActionMappingByKeyName( Define.InputActionType.ATTACK, "RightBracket", "None", "RightBracket", "None", playerController, UEDataStore.getWorldContext() )
```

### Step 2: Configure Steam Input (Gaming Mode)
Open **Steam Controller Settings** for FF7FS:
- **L2 (Left Trigger):** Bind Soft Pull / Full Pull to **`[` (Left Bracket)** (`Analog Output: Off`) -> **Aim (ADS)**
- **R2 (Right Trigger):** Bind Soft Pull / Full Pull to **`]` (Right Bracket)** (`Analog Output: Off`) -> **Fire**
- **Existing Lua Keyboard Bindings (`p3maker`):** `PageUp`/`PageDown` (Camera axes), `X` (Melee Attack), `F` (Multi-Action / Chests / Buster Sword).

---

## 4. Performance Tuning (`Engine.ini` & Frame Generation)

To provide rock-solid 33.33 ms frame pacing for **30 FPS -> 60 FPS** 2x frame generation (Mako / Lossless Scaling) while running the local Python server and AI bots on the Steam Deck APU:

### `Engine.ini` (`[ConsoleVariables]`)

> [!IMPORTANT]
> Merge **only** the `[ConsoleVariables]` values below into `patches/config/Engine.ini` — keep the `[/Script/NavigationSystem.*]` and `[/Script/Stand.StRecastNavMesh*]` sections at the bottom of `patches/config/Engine.ini` intact, or dynamic bot navmeshes will revert to the heavy default tile settings. `OpenGL.UseMapBuffer=0` is Steam Deck / Waydroid-specific (do not enable it on NVIDIA Windows PCs).

```ini
[/Script/Engine.GarbageCollectionSettings]
gc.MaxObjectsInGame=2097152

[OnlineSubsystem]
DefaultPlatformService=Null
NativePlatformService=Null

[ConsoleVariables]
Android.NewKeyboard=1
Android.EnableHardwareKeyboard=1
OpenGL.UseMapBuffer=0
t.MaxFPS=30
r.ScreenPercentage=85
r.ShadowQuality=0
r.PostProcessAAQuality=2
r.BloomQuality=0
r.MotionBlurQuality=0
r.LightFunctionQuality=0
r.RefractionQuality=0
r.MaterialQualityLevel=1
r.DetailMode=1
r.MaxAnisotropy=2
r.ParticleLODBias=1
r.Streaming.PoolSize=1024
r.Streaming.LimitPoolSizeToVRAM=1
r.Streaming.MipBias=0
r.TranslucencyLightingVolumeDim=16
```

### SteamOS Quick Access Menu (`...`) Settings
- **Refresh Rate:** `60 Hz`
- **Frame Limit:** `Off` (lets `t.MaxFPS=30` pace frames without double-buffering latency)
- **Allow Tearing:** `On`
- **Manual GPU Clock:** `1100–1200 MHz` (prevents Mesa/Waydroid downclocking during gunfights)
