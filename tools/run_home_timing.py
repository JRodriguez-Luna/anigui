"""How long Home takes from launch until its visible posters are fully shown.

Runs tools/home_timing.py several times per checkout and scenario, alternating between them,
each time on a fresh copy of your data. Your real data, picture cache and settings are only
read. Run it on a Mac with the window visible (macOS slows down windows it can't see).

    python tools/run_home_timing.py                       # this checkout, 5 runs per scenario
    python tools/run_home_timing.py -n 5 --repo before=../base --repo after=.
    python tools/run_home_timing.py --summary /tmp/anigui-home-timing/results

From source, IINA's libmpv doesn't load (it can't find its libass), so the built-in player
check fails in 2 ms. To load libmpv the way the shipped app does, use the installed app's copy:

    ANIGUI_LIBMPV=/Applications/AniGUI.app/Contents/Frameworks/libmpv/libmpv.2.dylib python tools/run_home_timing.py

scenarios
  cold      your library, with no saved AniList answers and no saved pictures (a new Mac)
  asis      a copy of your data, picture cache and settings as they are now
  relaunch  asis, launched a second time in the same folder (everything saved)
  plain     asis, with the default look: Ember accent, holiday theme off
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sqlite3
import statistics as st
import subprocess
import sys
import tempfile
import time
from collections import defaultdict
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
REAL_DATA = Path.home() / "Library" / "Application Support" / "AniGUI"
REAL_CACHE = Path.home() / "Library" / "Caches" / "AniGUI"
SCENARIOS = ("cold", "asis", "relaunch", "plain")


def export_settings(py: Path, ini: Path, plain: bool) -> None:
    code = ("import sys;from PySide6.QtCore import QSettings;a=QSettings('AniGUI','AniGUI');"
            "b=QSettings(sys.argv[1],QSettings.Format.IniFormat);[b.setValue(k,a.value(k)) for k in a.allKeys()];"
            "sys.argv[2]=='1' and (b.setValue('accent','ember'),b.setValue('holiday_theme','off'));b.sync()")
    subprocess.run([py, "-c", code, str(ini), "1" if plain else "0"], check=True)


def prepare(home: Path, cold: bool) -> None:
    shutil.rmtree(home, ignore_errors=True)
    home.mkdir(parents=True)
    subprocess.run(["cp", "-cR", str(REAL_DATA), str(home / "data")], check=True)   # -c: APFS clone, instant
    if cold:
        (home / "cache" / "covers").mkdir(parents=True)
        db = sqlite3.connect(home / "data" / "anigui.db")
        db.execute("DELETE FROM cache")
        db.commit()
        db.close()
    else:
        subprocess.run(["cp", "-cR", str(REAL_CACHE), str(home / "cache")], check=True)


def launch(py: Path, repo: Path, home: Path, ini: Path, out: Path) -> dict:
    out.unlink(missing_ok=True)
    env = {**os.environ, "ANIGUI_HOME": str(home), "HT_REPO": str(repo), "HT_OUT": str(out),
           "HT_SETTINGS": str(ini), "HT_SPAWN": repr(time.time())}
    p = subprocess.run([py, str(TOOLS / "home_timing.py")], env=env, capture_output=True, text=True, timeout=120)
    if not out.exists():
        print(p.stdout[-2000:], p.stderr[-4000:])
        raise SystemExit(f"launch failed ({p.returncode})")
    return json.loads(out.read_text())


def milestones(r: dict) -> dict:
    m: dict = {}
    for e in r["events"]:
        if e["ev"] == "step":
            m[e["name"] + " ends"] = e["start"] + e["dur"]
        elif e["ev"] in ("first_paint", "event_loop_running"):
            m.setdefault(e["ev"], e["t"])
    themes = [e for e in r["events"] if e["ev"] == "apply_theme"]
    m["stylesheet passes"] = sum(e["restyled"] for e in themes)
    m["stylesheet ms"] = round(sum(e["dur"] for e in themes), 1)
    loads = [e for e in r["events"] if e["ev"] == "libmpv_load"]
    m["libmpv load on UI ms"] = round(sum(e["dur"] for e in loads if e["ui_thread"]), 1)
    m["libmpv load on worker ms"] = round(sum(e["dur"] for e in loads if not e["ui_thread"]), 1)
    status = [c["dur"] for c in r["callbacks"] if c["fn"] == "MainWindow._on_status"]
    m["_on_status ms"] = status[0] if status else 0.0
    cards = [i for i in r["images"] if i["caller"].startswith("CardDelegate")]
    done = [i for i in cards if "done" in i]
    m["posters on screen"] = len(cards)
    m["posters failed"] = sum("failed" in i for i in cards)
    m["posters downloaded"] = sum("fetch_ms" in i for i in cards)
    if done:
        m["first poster in"] = min(i["done"] for i in done)
        m["poster waits for UI ms"] = st.median(i["done"] - i["work_end"] for i in done)
    final = r.get("final_at") or {}
    if final:                       # every poster drawn on screen, fully faded in
        m["posters drawn"] = len(final)
        m["POSTERS FULLY SHOWN"] = max(final.values())
    m["UI stall max ms"] = max([s["gap"] for s in r["stalls"]] + [0])
    return m


def summary(results: Path) -> None:
    by: dict[str, list[dict]] = defaultdict(list)
    errors = 0
    for p in sorted(results.glob("*.json")):
        r = json.loads(p.read_text())
        errors += r["timed_out"] or r["toplevels"] != ["MainWindow"] or not r["home_visible"]
        by[p.stem.rsplit("-", 1)[0]].append(milestones(r))
    for group, ms in sorted(by.items(), key=lambda kv: (kv[0].split("-", 1)[-1], kv[0])):
        print(f"\n## {group}  (n={len(ms)})")
        keys = list(dict.fromkeys(k for m in ms for k in m))
        for k in keys:
            vals = [m[k] for m in ms if k in m]
            print(f"  {k:<26} median {st.median(vals):>8.1f}   range {min(vals):.1f} to {max(vals):.1f}")
    print(f"\nruns that timed out, opened a dialog, or left Home: {errors}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-n", type=int, default=5, help="runs per checkout and scenario")
    ap.add_argument("--repo", action="append", help="NAME=PATH of a checkout (default: this one)")
    ap.add_argument("--scenarios", default=",".join(SCENARIOS))
    ap.add_argument("--work", type=Path, default=Path(tempfile.gettempdir()) / "anigui-home-timing")
    ap.add_argument("--python", type=Path, help="default: the .venv next to tools/")
    ap.add_argument("--summary", type=Path, help="only print the summary of a results folder")
    args = ap.parse_args()
    if args.summary:
        return summary(args.summary)
    repos = [(r.split("=", 1)[0], Path(r.split("=", 1)[1]).resolve()) for r in (args.repo or [f"this={TOOLS.parent}"])]
    py = args.python or (TOOLS.parent / ".venv" / "bin" / "python")
    if not py.exists():
        py = Path.home() / "Development" / "anigui" / ".venv" / "bin" / "python"
    results = args.work / "results"
    shutil.rmtree(results, ignore_errors=True)
    results.mkdir(parents=True)
    for _name, repo in repos:       # a checkout's first launch would also compile every .pyc
        subprocess.run([py, "-m", "compileall", "-q", str(repo / "core"), str(repo / "ui"), str(repo / "main.py")],
                       check=True)
    print(f"load average {os.getloadavg()[0]:.1f} on {os.cpu_count()} cores; results in {results}", flush=True)
    for i in range(args.n):
        for scen in args.scenarios.split(","):
            for name, repo in repos:
                home, ini = args.work / "home", args.work / "settings.ini"
                export_settings(py, ini, plain=scen == "plain")
                prepare(home, cold=scen == "cold")
                if scen == "relaunch":
                    launch(py, repo, home, ini, args.work / "primer.json")
                    time.sleep(2)        # as between all runs: no one reopens the app the instant it quits
                r = launch(py, repo, home, ini, results / f"{name}-{scen}-{i}.json")
                print(f"{name} {scen} #{i}: {milestones(r).get('POSTERS FULLY SHOWN', -1):.0f} ms", flush=True)
                time.sleep(2)
    shutil.rmtree(args.work / "home", ignore_errors=True)       # the data copy
    summary(results)


if __name__ == "__main__":
    sys.exit(main())
