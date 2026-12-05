---
name: Bug Report
about: Report a bug in the emulator, server, bootstrapper, or Lua patches
title: "[Bug]: "
labels: bug
---

### Summary
A concise description of what went wrong.

### Environment
- **Windows version:** (e.g., Windows 11 23H2)
- **GPU & driver:** (e.g., NVIDIA RTX 3060 / AMD RX 6700 XT)
- **RAM:** (e.g., 16 GB)
- **Virtualization enabled (WHPX/Hyper-V):** Yes / No
- **Repo commit SHA:** (output of `git rev-parse --short HEAD`)

### Steps to Reproduce
1. ...
2. ...
3. ...

### Expected vs Actual Behavior
- **Expected:**
- **Actual:**

### Logs (do not attach game files or keys)
Relevant parts of:
- `userdata/logs/launcher.log` and `setup.log`
- `userdata/logs/server_out.log` and `server_err.log`
- `userdata/logs/emulator_out.log` (emulator problems)
- the game's Lua log (`files/ff7fs_lua.log`), for in-game errors
