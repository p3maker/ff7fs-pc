# Controls

The game's own keyboard and gamepad layout (from its `DefaultKeyConfigMaster` table) is used, with a few
changes made by this project, marked *(project)* below. The emulator screen is `2400x1080` by default
(`settings.ini`, `[Display] resolution`).

## Mouse

The Android emulator turns the PC mouse into a finger on the touch screen, so the game has no mouse look
of its own. `FF7FSMouse.exe` (built from `launcher/src/FF7FSMouse.cs`) adds it *(project)*:

| Input | Action |
|---|---|
| `V` (emulator window focused) | Capture / release the mouse for mouse look |
| Mouse movement (captured) | Camera |
| Left button (captured) | Fire (sends the game's `P`) |
| Right button (captured) | Aim (sends the game's `I`) |
| Middle button (captured) | Release the mouse |
| `F11` (emulator window focused) | Borderless fullscreen on/off |

Sensitivity and Y inversion: `settings.ini`, `[Controls]`.

## Keyboard (in battle)

| Key | Action |
|---|---|
| `W` `A` `S` `D` | Move |
| Arrow keys | Camera *(project: Left/Up are remapped so held keys are not swallowed by the UI)* |
| `Space` | Jump |
| `C` / `Z` | Crouch / prone |
| `Left Shift` | Sprint (boost when riding) |
| `P` / `I` | Fire / aim (also on the mouse buttons above) |
| `X` | Melee attack *(project; the game's default is `;`)* |
| `R` | Reload |
| `E` | Pick up item |
| `F` | Interact: nearest chest or death box; hold to take a Buster Sword ornament *(project; the game's keyboard `F` had no target)* |
| `T` | Open door |
| `1` / `2` | Primary / secondary weapon |
| `7` `8` `9` | Charge materia 1–3 (the game's table also binds `9` to signal and marker) |
| `0` | **Leaves the match.** The game binds `0` to both "charge materia 4" and "leave battle", and leave battle wins, so don't press it during a match. Materia 4 has no working key yet |
| `Q` | Summon attack |
| `V` | Summon charge in the game, but taken by the mouse helper while the emulator window is focused |
| `Tab` | Inventory |
| `M` | Map |
| `Left Alt` | Look around |
| `Left Alt` + `1` | Use item |
| `J` / `L` / `B` | Ride or drive / leave vehicle / brake |
| `Esc` | Back / close window |

A better default keyboard layout for PC is planned.

## Gamepad

> [!NOTE]
> **Not working on PC yet.** Players report that controllers connected to Windows (Xbox-compatible or
> DualShock 4, wired or wireless) do not reach the game inside the Android emulator. This is being
> investigated; use keyboard and mouse for now.

For reference, this is the game's own controller layout:

| Button | Action |
|---|---|
| Right trigger | Fire |
| Left trigger | Aim |
| A (bottom) | Jump |
| B (right) | Crouch / prone / dodge |
| X (left) | Reload, interact |
| Y (top) | Melee attack, summon attack |
| Left bumper | Boost, materia (hold) |
| Right bumper | Bangle materia |
| D-pad | Items (up), emotes (down), change weapon (left), chat (right), scope zoom (up/down) |
| View / Menu | Map / inventory and options |

## Legend heroes

*(project)* Equip one of the low-poly FF7 body skins in **Barracks** before a Battle Royale match to turn
into the full Legend hero when you land:

| Barracks body skin | Item ID | Legend hero |
|---|---:|---|
| Cloud (FF7) | `75303103` | Cloud Strife (`10006`) |
| Zack (FF7) | `75403051` | Zack Fair (`10004`) |
| Sephiroth (FF7) | `75303110` | Sephiroth (`30001`) |
