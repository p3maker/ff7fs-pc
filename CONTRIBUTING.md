# Contributing

Thank you for helping preserve *Final Fantasy VII: The First Soldier*. The project is licensed under
**GPL-3.0**. It must stay free of game content, so please read the rules below before opening a pull request.

Commands use the portable Python that the launcher downloads on first launch
(`runtime\python\python.exe`); run them from the repository folder in PowerShell.

## 1. What must never be committed

- Anything from `game/`, `build/`, `runtime/` or `userdata/`.
- `.xapk`, `.apk`, `.pak`, `.obb`, `.uasset`, `.uexp`, `.ubulk`, `.so`, `.jks`, `.pem`, `.key`, `.crt`, `.db`
  or `.img` files.
- Any original game script in full. Changes to the game's scripts go in minimal unified diffs under
  `patches/lua/<path>.lua.patch`.
- Any key or secret (Pak or Lua AES key, keystore password, private key).
- Any file larger than 2 MB.

Every pull request is checked by `tools/verify_clean_repo.py` in GitHub Actions. Run it before committing:

```powershell
.\runtime\python\python.exe tools\verify_clean_repo.py --strict
```

## 2. Changing Lua scripts

The game's scripts are never stored in Git; `tools/dev_lua.py` extracts them from your own backup.

1. Extract the original scripts and apply the existing patches:
   ```powershell
   .\runtime\python\python.exe tools\dev_lua.py unpack
   ```
   Originals go to `build/work_lua/orig/`, editable patched copies to `build/work_lua/mod/`. To start
   changing a script that has no patch yet:
   ```powershell
   .\runtime\python\python.exe tools\dev_lua.py add Battle/SomeScript.lua
   ```
2. Edit the files in `build/work_lua/mod/` (or in `mods/lua/` for modules written for this project).
   - Mark every change inside a game script with `-- [FF7FS local preservation]`.
   - Keep CRLF line endings.
3. Build the Lua pak and send it to the running emulator (`emulator-5558`), then restart the game:
   ```powershell
   .\runtime\python\python.exe tools\dev_lua.py build --push
   ```
4. Write the diffs back to `patches/lua/`:
   ```powershell
   .\runtime\python\python.exe tools\dev_lua.py export-patches
   ```

## 3. Server routes (`server/`)

- Lobby routes live in `server/lobby.py`, registered with `@route("/path")`; see
  [docs/PROTOCOL.md](docs/PROTOCOL.md).
- Before adding or changing a response, check which fields the client reads; a missing field becomes `nil`
  in Lua and can break a screen:
  ```powershell
  .\runtime\python\python.exe tools\packet_fields.py PK_LOBBY_...
  ```

## 4. Conventions

- Code, comments, commit messages and log output in English.
- `launcher/*.ps1`: 7-bit ASCII only (Windows PowerShell 5.1 reads files without a BOM as ANSI).
- Lua: Lua 5.3 (`goto` and labels are allowed), CRLF line endings. In slua, widgets have no `GetName()`
  (use `tostring(widget)`), and widgets are positioned through `widget.Slot`.
- Always target the project's emulator, `emulator-5558` (`FF7FS_API35`); never touch other AVDs.
- Do not assume the repository path is ASCII: run `aapt2`, `apktool` and `zipalign` in `%TEMP%`.
- Game logic belongs to the client. Prefer making the original code path work offline over reimplementing
  it; values that cannot be traced to the game's tables or binary must be marked as inferred.

## 5. Before opening a pull request

1. `tools\verify_clean_repo.py --strict` passes.
2. Modified Python files compile (`python -m py_compile`).
3. `tools\dev_lua.py verify` passes if you changed `patches/lua/` (every patch applies without fuzz and
   passes `luac53 -p`).
4. The pull request describes the user-facing changes.
