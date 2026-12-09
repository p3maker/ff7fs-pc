# Troubleshooting

Commands below use the portable Python that the launcher downloads on first launch
(`runtime\python\python.exe`); run them from the repository folder in PowerShell.

## 1. "Missing v1.0.28 game archive" on launch

`game/` must hold one of:
- `ff7fs-1.0.28-dlc.zip`, with `PersistentDownloadDir/` (35 DLC paks) and `ff7fs-1.0.28.xapk` at its root;
- a NoxPlayer backup (`.npbk`) of your own install.

If the build says the zip "does not contain the v1.0.28 XAPK", add `ff7fs-1.0.28.xapk` to the root of the
zip (stored, without compression, is fastest). See [game/README.md](../game/README.md).

If a NoxPlayer backup cannot be converted:
- *"not the 64-bit (arm64-v8a) build"*: the backup comes from a 32-bit Nox instance (Android 5/7). Use a
  backup of a 64-bit instance (Android 9).
- *"compressed"*: open the `.npbk` with 7-Zip, extract the `*-disk2.vmdk` file and put it in `game/` in place of the backup.
- *"DLC was never downloaded"*: the game in that backup never downloaded the 35 DLC paks.

## 2. The emulator does not start (virtualization)

The Android 15 `x86_64` emulator needs hardware virtualization:
1. Enable **Intel VT-x** or **AMD-V (SVM)** in the BIOS/UEFI.
2. In Windows, **Turn Windows features on or off** → enable **Windows Hypervisor Platform** and restart.
3. Start with `launcher\console.bat` to see the launcher output in a console window.

## 2b. First launch fails with `CERTIFICATE_VERIFY_FAILED`

The setup downloads its tools with Python, which only trusts root certificates already installed in Windows.
When a certificate check fails, it retries automatically, first with the certifi CA bundle and then with
Windows' own `curl.exe`. Certificate checks are never turned off. If all three fail:
- Check the date, time and time zone of your PC.
- An antivirus or firewall that scans HTTPS traffic (often called "HTTPS scanning" or "web shield") can
  cause this. Pause that feature during the first launch, then turn it back on.
- Send `userdata\logs\setup.log` and `setup_err.log` when you report the problem.

## 3. Black screen or graphics glitches

- The emulator renders through the host GPU (Vulkan). Update the GPU driver.
- Try `graphics_preset = low` and a lower `render_scale` in `settings.ini`.
- Check `userdata\logs\emulator_out.log` and `emulator_err.log`.

### Black 3D world (menus, sound and cutscenes work)

This happens on **NVIDIA** graphics cards (confirmed on RTX 3060 Ti with drivers 621.x). AMD GPUs work.

**Workaround:** in the `[Emulator]` section of `settings.ini`, set `gpu_mode = swiftshader_indirect`, close the game
completely and start it again with `Play FF7FS.bat`. The emulator then renders on the CPU: the 3D world shows up, but
it is slow. Lowering `render_scale` in `[Display]` helps. Set `gpu_mode = host` again once a fix is released.

**What is known so far.** The game renders with OpenGL ES 3.1 (it ships no Vulkan or ES 3.0 shaders), which ANGLE
translates to Vulkan inside the emulator; gfxstream then passes it to the host's Vulkan driver.

| Test | `gpu_mode` | `gpu_features` | Result on NVIDIA |
|---|---|---|---|
| Default | `host` | `auto` | black |
| Emulator defaults | `host` | `GuestAngle,QtRawKeyboardInput` | black |
| Software Vulkan (lavapipe) | `swiftshader_indirect` | `auto` | **3D renders** (slow) |
| Emulator GLES translator | `host` | `-GuestAngle,GLESDynamicVersion,QtRawKeyboardInput` | game refuses to start (only ES 3.0) |
| gfxstream submission | `host` | `GuestAngle,QtRawKeyboardInput,-VulkanQueueSubmitWithCommands,-VulkanVirtualQueue` | black |
| gfxstream descriptors | `host` | `GuestAngle,QtRawKeyboardInput,VulkanBatchedDescriptorSetUpdate` | black |
| Emulator 37.3.10 (stable) instead of 37.4.2 | `host` | `auto` | black |

So the problem sits between gfxstream and NVIDIA's Vulkan driver. If you have an NVIDIA card and experience with
gfxstream, ANGLE or Vulkan debugging (validation layers, RenderDoc), help is very welcome: open an issue on GitHub.

When you report a result, include `userdata\logs\emulator_out.log`, `launcher.log` and your GPU model and driver
version. A log taken while the black screen is showing also helps (in PowerShell, from the repository folder):

```powershell
.\runtime\sdk\platform-tools\adb.exe -s emulator-5558 logcat -d > logcat.txt
```

## 4. The game stays on "Network unstable" or times out

- `userdata\logs\server_out.log` should show the server listening on `18080` and `18443`, and
  `dns_out.log` the DNS on `15354`. Errors go to `server_err.log` and `dns_err.log`.
- If Windows Firewall asks about `runtime\python\python.exe`, allow it on private networks.
- If an old server instance is still running on port `18443`, close it and launch again.

## 5. Project path with accents or other non-ASCII characters

The build already runs `aapt2`, `apktool` and `zipalign` in `%TEMP%`. If the emulator still fails to open
from such a path, move the repository to a plain path such as `C:\Games\ff7fs-pc\`.

## 6. Not enough space on the emulator's `/data`

The emulator's `/data` partition is fixed at 8 GB and encrypted, so it cannot be resized. If an update fails
with `INSTALL_FAILED_INSUFFICIENT_STORAGE`, reinstall the APK while keeping the game data:

```powershell
.\runtime\python\python.exe bootstrap\provision_avd.py --reinstall-apk
```

## 7. Logs and diagnostics

- Launcher, setup, server, DNS, emulator and mouse logs: `userdata\logs\` (`launcher.log`, `setup.log`,
  `server_out.log`, `dns_out.log`, `emulator_out.log`, `mouse.log`, plus the matching `*_err.log`).
- Launch with a visible console: `launcher\console.bat`.
- On-screen FPS counter: `settings.ini`, `[HUD] show_fps = true`.
- Game (Lua) log inside the emulator:
  ```powershell
  .\runtime\sdk\platform-tools\adb.exe -s emulator-5558 shell cat /data/data/com.square_enix.android_googleplay.ff7fsww/files/ff7fs_lua.log
  ```
