#!/usr/bin/env python3
"""
Automated Laya Match Telemetry Analyzer & Mistake Finder.

Reads structured JSONL telemetry recorded by ff7fs_server.py (/mp/telemetry)
from emulador/logs/telemetry/latest.jsonl (or a specific match file) and prints:
  - Full match scorecard (duration, distance, HP, gear upgrades, drop accuracy)
  - Tactic distribution & combat encounters (Human vs NPC)
  - Parkour wall-climb & auto-heal success rates
  - Automatic Mistake / Bottleneck Detector (stuck/wall collisions, shots in back,
    failed heals, ignored DeathBoxes/chests, wasted ammo, Lua errors)
  - Compact chronological event timeline

Usage:
  python tools/analyze_laya_match.py
  python tools/analyze_laya_match.py emulador/logs/telemetry/match_20261202_023000_p100002.jsonl
  python tools/analyze_laya_match.py --timeline 40
"""

import argparse
import collections
import json
import math
import os
import sys


DEFAULT_TELEMETRY = os.path.join("userdata", "logs", "telemetry", "latest.jsonl")


def load_records(path):
    records = []
    if not os.path.exists(path):
        return records
    with open(path, "r", encoding="utf-8") as f:
        for lineno, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                records.append(json.loads(line))
            except Exception:
                pass
    return records


def analyze(path, timeline_limit=30):
    records = load_records(path)
    if not records:
        print(f"[Analyzer] No telemetry records found in: {path}")
        return 1

    frames = [r for r in records if r.get("kind") == "frame"]
    events = [r for r in records if r.get("kind") == "event"]

    t_start = records[0].get("t", 0.0)
    t_end = records[-1].get("t", 0.0)
    dur_s = max(0.0, t_end - t_start)

    # Compute distance traveled, speed, tactic histogram, HP stats, gear progression
    dist_m = 0.0
    prev_pos = None
    tactic_counts = collections.Counter()
    hp_vals = []
    max_pri_r = 0
    max_sec_r = 0
    stuck_episodes = []
    cur_stuck = None
    missed_db_frames = 0
    missed_orn_frames = 0
    firing_no_ammo_frames = 0
    zone_damage_events = 0
    human_sightings = 0
    npc_sightings = 0

    for fr in frames:
        pl = fr.get("player") or {}
        ly = fr.get("laya") or {}
        zn = fr.get("zone") or {}
        en = fr.get("enemies") or []
        t = fr.get("t", 0.0)

        x, y, z = pl.get("x", 0), pl.get("y", 0), pl.get("z", 0)
        if prev_pos is not None:
            step = math.hypot(x - prev_pos[0], y - prev_pos[1]) / 100.0
            if step < 40.0:  # ignore teleports
                dist_m += step
        prev_pos = (x, y, z)

        tactic = ly.get("tactic", "none")
        tactic_counts[tactic] += 1
        hp_vals.append(pl.get("hp", 100))
        max_pri_r = max(max_pri_r, int(pl.get("pri_r", 0)))
        max_sec_r = max(max_sec_r, int(pl.get("sec_r", 0)))

        # Detect prolonged wall-rubbing / stuck episodes (>=2s moving with speed < 100 cm/s)
        if pl.get("mov") and not pl.get("clmb") and not pl.get("heal") and pl.get("spd", 0) < 100:
            if cur_stuck is None:
                cur_stuck = {
                    "t0": t, "t1": t, "sec": 1, "x": x, "y": y, "z": z,
                    "tactic": tactic, "goal_m": ly.get("goal_m", -1),
                }
            else:
                cur_stuck["t1"] = t
                cur_stuck["sec"] += 1
        else:
            if cur_stuck is not None and cur_stuck["sec"] >= 2:
                stuck_episodes.append(cur_stuck)
            cur_stuck = None

        if ly.get("db_n", 0) > 0 and not ly.get("uf"):
            missed_db_frames += 1
        if ly.get("orn_n", 0) > 0 and not ly.get("uf"):
            missed_orn_frames += 1
        if pl.get("fire") and pl.get("ammo", 1) == 0 and pl.get("gun"):
            firing_no_ammo_frames += 1

        for e in en:
            if not e.get("ally"):
                if e.get("hum"):
                    human_sightings += 1
                else:
                    npc_sightings += 1

    if cur_stuck is not None and cur_stuck["sec"] >= 2:
        stuck_episodes.append(cur_stuck)

    # Event summaries
    ev_counts = collections.Counter(e.get("event") for e in events)
    heal_starts = [e for e in events if e.get("event") == "HEAL_START"]
    heal_results = [e for e in events if e.get("event") == "HEAL_RESULT"]
    heal_ok = sum(1 for e in heal_results if e.get("success"))
    heal_fail = [e for e in heal_results if not e.get("success")]

    climb_starts = [e for e in events if e.get("event") == "PARKOUR_CLIMB"]
    climb_results = [e for e in events if e.get("event") == "PARKOUR_RESULT"]
    climb_ok = sum(1 for e in climb_results if e.get("success"))
    climb_fail = [e for e in climb_results if not e.get("success")]

    under_fire_ev = [e for e in events if e.get("event") == "UNDER_FIRE"]
    shot_behind = [e for e in under_fire_ev if e.get("from_behind")]
    dmg_ev = [e for e in events if e.get("event") == "DAMAGE_TAKEN"]
    zone_damage_events = sum(1 for e in dmg_ev if e.get("zone_out"))
    lua_errs = [e for e in events if e.get("event") == "LUA_ERR"]
    landed_ev = [e for e in events if e.get("event") == "LANDED"]
    match_end_ev = [e for e in events if e.get("event") == "MATCH_END"]

    last_pl = (frames[-1].get("player") or {}) if frames else {}
    last_kills = last_pl.get("kills", 0)
    last_alive = last_pl.get("alive", 0)

    print("=" * 72)
    print(f"LAYA MATCH TELEMETRY REPORT  |  {os.path.basename(path)}")
    print("=" * 72)
    if match_end_ev:
        me = match_end_ev[-1]
        win_tag = " *** VICTORY #1 *** " if me.get("win") else ""
        print(f"MATCH RESULT    : RANK #{me.get('rank')}  kills={me.get('kills')}  alive_sec={me.get('alive_sec')}s  reason={me.get('reason')}{win_tag}")
    print(f"Duration        : {dur_s:.1f}s ({len(frames)} frames @ ~1Hz, {len(events)} events)  |  Live Kills={last_kills}  Alive={last_alive}")
    print(f"Distance moved  : {dist_m:.0f}m (avg {dist_m / max(1.0, dur_s):.1f} m/s)")
    if hp_vals:
        print(f"HP              : min={min(hp_vals)}%  avg={sum(hp_vals)/len(hp_vals):.0f}%  last={hp_vals[-1]}%")
    print(f"Best Gear Rarity: Primary={max_pri_r}  Secondary={max_sec_r}")
    if landed_ev:
        errs = ", ".join(f"{e.get('drop_err_m', '?')}m" for e in landed_ev)
        print(f"Helicopter Drop : landed error = {errs}")
    print(f"Radar Contacts  : Human-frames={human_sightings}  NPC-frames={npc_sightings}")

    print("\n--- TACTIC BREAKDOWN ---")
    total_f = max(1, len(frames))
    for tac, cnt in tactic_counts.most_common():
        pct = 100.0 * cnt / total_f
        bar = "#" * int(pct / 3.0)
        print(f"  {tac:14s}: {cnt:4d}s ({pct:5.1f}%) {bar}")

    print("\n--- ACTION METRICS ---")
    print(f"  Boxes Opened     : {ev_counts['OPEN_BOX']}   DeathBoxes Opened: {ev_counts['OPEN_DEATHBOX']}")
    print(f"  Items Picked     : {ev_counts['LOOT_PICKUP']}   Rarity Upgrades  : {ev_counts['LOOT_UPGRADE']}")
    print(f"  Heals            : started={len(heal_starts)}  ok={heal_ok}  failed={len(heal_fail)}")
    print(f"  Parkour Climbs   : started={len(climb_starts)}  ok={climb_ok}  failed={len(climb_fail)}")
    print(f"  Anti-Stuck Fires : {ev_counts['ANTI_STUCK']}   Under-Fire Events: {len(under_fire_ev)} (from behind: {len(shot_behind)})")

    print("\n--- AUTOMATIC MISTAKE & BOTTLENECK DETECTOR ---")
    issues = 0
    if lua_errs:
        issues += len(lua_errs)
        print(f"  [!] LUA ERRORS ({len(lua_errs)}):")
        for e in lua_errs[:5]:
            print(f"      t={e.get('t')}s: {e.get('detail')}")
    if stuck_episodes:
        issues += len(stuck_episodes)
        print(f"  [!] STUCK / WALL-RUBBING EPISODES ({len(stuck_episodes)}):")
        for ep in stuck_episodes[:8]:
            print(f"      t={ep['t0']:.0f}s..{ep['t1']:.0f}s ({ep['sec']}s) tactic={ep['tactic']} goal={ep['goal_m']}m pos=({ep['x']},{ep['y']},{ep['z']})")
    if heal_fail:
        issues += len(heal_fail)
        print(f"  [!] FAILED / CANCELLED HEALS ({len(heal_fail)}):")
        for e in heal_fail[:5]:
            print(f"      t={e.get('t')}s: {e.get('detail')}")
    if shot_behind:
        issues += len(shot_behind)
        print(f"  [!] SHOT FROM BEHIND ({len(shot_behind)}):")
        for e in shot_behind[:5]:
            print(f"      t={e.get('t')}s: {e.get('detail')}")
    if climb_fail:
        print(f"  [*] Un-climbable walls attempted ({len(climb_fail)}):")
        for e in climb_fail[:5]:
            print(f"      t={e.get('t')}s: {e.get('detail')}")
    if firing_no_ammo_frames > 2:
        issues += 1
        print(f"  [!] Firing with 0 ammo for {firing_no_ammo_frames}s")
    if zone_damage_events > 0:
        issues += 1
        print(f"  [!] Took damage outside Safe Zone {zone_damage_events}x")
    if missed_db_frames > 4:
        print(f"  [*] Near DeathBox without immediately clearing ({missed_db_frames}s)")
    if issues == 0:
        print("  (No critical errors detected!)")

    if events:
        print(f"\n--- EVENT TIMELINE (last {min(len(events), timeline_limit)} of {len(events)}) ---")
        for e in events[-timeline_limit:]:
            print(f"  [{e.get('ts_iso', '--:--:--')} t={e.get('t', 0):5.1f}s] {e.get('event', ''):15s} {e.get('detail', '')}")

    print("=" * 72)
    return 0


def main():
    ap = argparse.ArgumentParser(description="Analyze Laya match telemetry JSONL")
    ap.add_argument("path", nargs="?", default=DEFAULT_TELEMETRY, help="Path to telemetry JSONL file")
    ap.add_argument("--timeline", type=int, default=30, help="Number of recent events to print")
    args = ap.parse_args()
    sys.exit(analyze(args.path, args.timeline))


if __name__ == "__main__":
    main()
