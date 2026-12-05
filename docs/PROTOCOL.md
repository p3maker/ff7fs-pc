# Network and Protocol

## 1. Transport

Inside the emulator, `iptables` rules and a local DNS send the game's traffic for the official hostnames
to the Windows host (`10.0.2.2` from the emulator's point of view). A root certificate generated on your
machine (`build/certs/`) is installed in the emulator so the game accepts the local HTTPS server.

| Service | Host port | Protocol | Role |
|---|---:|---|---|
| `server/ff7fs_dns.py` | `15354` | UDP | Resolves the official hostnames to the host |
| `server/ff7fs_server.py` | `18080` | HTTP / WebSocket | Lobby API, LAN multiplayer, telemetry (`/mp/telemetry`) |
| `server/ff7fs_server.py` | `18443` | HTTPS / WSS | Same, over TLS |
| `server/laya_brain.py` | `18099` | HTTP | Optional Laya service (`127.0.0.1` only) |

## 2. Ninja codec (`server/ninja_codec.py`)

Lobby requests and responses are MessagePack payloads inside the game's **Ninja** frame, reimplemented from
the transport code in `libUE4.so` (addresses are listed in the module's docstring):

- Frame: 24-byte scrambled header, ciphertext, 32-byte SHA-256-based MAC trailer.
- Cipher: AES-128-CBC with a PRNG-derived IV, a masked length prefix and `0xFF` padding. A patch in
  `patches/binary/patch_libue4.py` pins the client's outbound cipher to AES-128-CBC.
- Shared token: SHA-256 of the session's `sharedSecurityKey` + `nativeSessionId`, as the client computes it.

## 3. Lobby routes (`server/lobby.py`)

A route is a function registered with `@route("/path")`. It receives the decoded request as a dict and
returns the response fields as a dict. To report a failure to the client, raise `LobbyError(state_code)`.

```python
@route("/lobby/example")
def lobby_example(req):
    return {"items": []}
```

### Fields the client expects

A field the client reads but the response lacks becomes `nil` in Lua and can break a screen. Check the
fields read by the client's `PK_*` handler first:

```powershell
.\runtime\python\python.exe tools\dev_lua.py unpack
.\runtime\python\python.exe tools\packet_fields.py PK_LOBBY_...
```

### Testing a route without the emulator

```powershell
.\runtime\python\python.exe -c "import sys; sys.path.insert(0, 'server'); import lobby; print(lobby.handle('/profile/load', {}))"
```

## 4. Saved data (`userdata/`)

- `userdata/player.json` — local profile, equipment, presets, Chocobos, owned items (`server/player_db.py`).
- `userdata/multiplayer.db` — SQLite database for LAN accounts, sessions, friends, chat and rooms (`server/mp_db.py`).
- `userdata/logs/telemetry/latest.jsonl` — optional match telemetry posted to `/mp/telemetry`, readable with `tools/analyze_laya_match.py`.
