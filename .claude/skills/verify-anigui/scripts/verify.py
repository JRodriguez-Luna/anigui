#!/usr/bin/env python3
"""Drive the real AniGUI on disposable data. `verify.py <command> -h` explains each command."""
import argparse
import datetime as dt
import json
import os
import re
import secrets
import shutil
import signal
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL_REPO = HERE.parents[3]                     # .claude/skills/verify-anigui/scripts -> the checkout
BASE = Path(tempfile.gettempdir()) / "anigui-verify"
# Everything the person's own AniGUI keeps. The app under test runs in a macOS sandbox that can't
# read or write any of it, and `stop` checks that none of it changed.
REAL = [Path.home() / p for p in (
    "Library/Application Support/AniGUI", "Library/Caches/AniGUI", "Library/Logs/AniGUI", "Movies/AniGUI",
    ".local/share/anigui", ".local/state/ani-cli", "Library/Preferences/com.anigui.AniGUI.plist")]
REAL_SETTINGS = "com.anigui.AniGUI"              # QSettings("AniGUI", "AniGUI"), as macOS names it
SEEDS = {"setup_done": "true", "welcomed": "true", "player": "anigui", "player_offer_seen": "true",
         "alerts": "false", "notify": "false", "check_updates": "false", "import_history": "false",
         "media_keys": "false", "holiday_theme": "off"}


def die(text: str, code: int = 1):
    print(text, file=sys.stderr)
    raise SystemExit(code)


# -- runs --------------------------------------------------------------------------------------

def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except (ProcessLookupError, PermissionError):
        return False


def ours(run: dict) -> bool:
    """Is this run's pid still the process we started (not a reused number)?"""
    if not alive(run["pid"]):
        return False
    cmd = subprocess.run(["ps", "-ww", "-o", "command=", "-p", str(run["pid"])], capture_output=True, text=True).stdout
    return f"--run={run['id']}" in cmd


def runs() -> list[dict]:
    return [json.loads(p.read_text()) for p in sorted(BASE.glob("*/run.json"))]


def save(run: dict) -> None:
    Path(run["dir"], "run.json").write_text(json.dumps(run, indent=1))


def current(args) -> dict:
    wanted = args.run or os.environ.get("ANIGUI_VERIFY_RUN")
    found = [r for r in runs() if (r["id"] == wanted if wanted else ours(r))]
    if not found:
        die(f"no run {wanted!r}" if wanted else "AniGUI isn't running under verify.py. Start it with: verify.py start")
    if len(found) > 1:
        die("several runs are going; add --run ID: " + ", ".join(r["id"] for r in found))
    return found[0]


def note(run: dict, text: str) -> None:
    with open(Path(run["evidence"], "actions.log"), "a") as fh:
        fh.write(f"{dt.datetime.now():%H:%M:%S} {text}\n")


def ask(run: dict, timeout: float = 20, **msg) -> dict:
    s = socket.socket(socket.AF_UNIX)
    s.settimeout(timeout)
    try:
        s.connect(run["sock"])
        s.sendall((json.dumps(msg) + "\n").encode())
        data = b""
        while not data.endswith(b"\n"):
            chunk = s.recv(1 << 16)
            if not chunk:
                break
            data += chunk
    except OSError as exc:
        raise ConnectionError(f"AniGUI didn't answer ({exc}). Try: verify.py doctor") from exc
    finally:
        s.close()
    if not data:
        raise ConnectionError("AniGUI closed the connection without answering. Try: verify.py log")
    return json.loads(data)


def tracebacks(run: dict) -> int:
    log = Path(run["dir"], "app.log")
    return log.read_text(errors="replace").count("Traceback (most recent call last)") if log.exists() else 0


def brief(st: dict) -> str:
    bits = [st.get("page") or "?"]
    for key, label in (("in_front", "in front"), ("other_windows", "other windows"), ("player", "player"),
                       ("playing", "playing"), ("toast", "toast"), ("banner", "banner")):
        if st.get(key):
            bits.append(f"{label}: {st[key]}")
    if st.get("loading"):
        bits.append("loading…")
    return "  |  ".join(bits)


def do(args, said: str, **msg) -> dict:
    """One action: send it, write it in the transcript, print what the app looks like after it."""
    run = current(args)
    before = tracebacks(run)
    try:
        got = ask(run, **msg)
    except ConnectionError as exc:
        note(run, f"{said}  ->  {exc}")
        die(str(exc))
    if got.get("error"):
        note(run, f"{said}  ->  FAILED: {got['error']}")
        die(got["error"])
    print(brief(got))
    note(run, f"{said}  ->  {brief(got)}")
    if tracebacks(run) > before:
        note(run, "  the app logged an error (app.log)")
        print("! the app logged an error: verify.py log", file=sys.stderr)
    return got


# -- the person's own data --------------------------------------------------------------------

def sandbox() -> list[str]:
    """The command prefix that keeps the app away from REAL (files, and settings through macOS's
    settings service, which file rules alone don't cover)."""
    if sys.platform != "darwin":
        return []                        # (no AniGUI of the person's own there)
    if not shutil.which("sandbox-exec"):
        die("macOS's sandbox-exec is missing, so your own AniGUI data can't be kept safe. Not starting.")
    files = " ".join(f"(subpath {json.dumps(str(p))})" for p in REAL)
    profile = (f"(version 1)(allow default)(deny file* {files})"
               f"(deny user-preference-read user-preference-write (preference-domain {json.dumps(REAL_SETTINGS)}))")
    return ["sandbox-exec", "-p", profile]


def real_state() -> dict[str, list[int]]:
    """Size and times of every real file. Only looked at from outside: nothing is opened."""
    out = {}
    for top in REAL:
        for p in [top, *(top.rglob("*") if top.is_dir() else [])]:
            try:
                s = p.lstat()
            except FileNotFoundError:
                continue
            out[str(p)] = [s.st_size, s.st_mtime_ns, s.st_ctime_ns, s.st_ino]
    return out


def real_changes(run: dict) -> list[str]:
    before, now = json.loads(Path(run["dir"], "real.json").read_text()), real_state()
    return sorted(p for p in before.keys() | now.keys() if before.get(p) != now.get(p))


# -- start / stop ----------------------------------------------------------------------------------

def find_python(repo: Path) -> Path:
    places = [repo]
    common = subprocess.run(["git", "-C", str(repo), "rev-parse", "--path-format=absolute", "--git-common-dir"],
                            capture_output=True, text=True).stdout.strip()
    if common:
        places.append(Path(common).parent)        # a worktree uses the main checkout's .venv
    for p in places:
        py = p / ".venv" / "bin" / "python"
        if py.exists():
            return py
    die(f"no .venv in {' or '.join(map(str, places))}. Make one: python3 -m venv .venv && .venv/bin/pip install -r requirements.txt")


def make_clips(folder: Path) -> dict[str, str]:
    """Two saved episodes: short videos with a counter burned in. {} when ffmpeg is missing."""
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return {}
    folder.mkdir()
    out = {}
    for ep, src, tone in (("4", "testsrc", 330), ("5", "testsrc2", 440)):
        path = folder / f"Starfall Academy - {ep}.mp4"
        subprocess.run([ffmpeg, "-v", "error", "-f", "lavfi", "-i", f"{src}=size=1280x720:rate=24:duration=120",
                        "-f", "lavfi", "-i", f"sine=frequency={tone}:duration=120", "-c:v", "libx264", "-preset", "ultrafast", "-g", "24",
                        "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(path)], check=True)
        out[ep] = str(path)
    return out


def launch(run: dict) -> None:
    cfg = {k: run[k] for k in ("repo", "fixture", "fresh", "ini", "sock", "sound", "clips", "dir")}
    cfg["real"] = str(REAL[0])
    env = {k: v for k, v in os.environ.items() if not k.startswith(("ANIGUI_", "QT_"))}
    env.update({"ANIGUI_VERIFY": json.dumps(cfg), "ANIGUI_HOME": run["home"], "PYTHONDONTWRITEBYTECODE": "1",
                "PYTHONUNBUFFERED": "1", "ANI_CLI_HIST_DIR": str(Path(run["home"], "ani-cli-history")),
                # what AniGUI and Qt keep outside ANIGUI_HOME (the ani-cli shim, compiled QML) goes there too
                "HOME": run["home"], "QML_DISK_CACHE_PATH": str(Path(run["home"], "qml")), "QSG_RHI_DISABLE_DISK_CACHE": "1"})
    if run["offscreen"]:
        env["QT_QPA_PLATFORM"] = "offscreen"
    env.update(run["env"])
    Path(run["sock"]).unlink(missing_ok=True)
    log = open(Path(run["dir"], "app.log"), "ab")
    p = subprocess.Popen([*sandbox(), run["python"], str(HERE / "inside.py"), f"--run={run['id']}"], cwd=run["repo"], env=env,
                         stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)
    run["pid"] = p.pid
    save(run)
    end = time.time() + 60
    quiet = 0
    while time.time() < end:
        if p.poll() is not None:
            tail = Path(run["dir"], "app.log").read_text(errors="replace")[-3000:]
            die(f"AniGUI quit while starting (exit {p.returncode}):\n{tail}")
        try:
            st = ask(run, cmd="info", timeout=5)
            # ready: Home's rows are in, and start-up dialogs (Setup, Welcome) had time to open
            quiet = quiet + 1 if not st.get("loading") else 0
            if quiet >= 6:
                run["ipc"] = st["ipc"]
                save(run)
                return
        except ConnectionError:
            pass
        time.sleep(0.3)
    try:
        ask(run, cmd="shot", base=str(Path(run["evidence"], "start-failed")))
    except ConnectionError:
        pass
    die("AniGUI opened but Home was still loading after 60 s (see start-failed.png, app.log)")


def discard(folder: Path) -> None:
    shutil.rmtree(folder, ignore_errors=True)
    try:
        BASE.rmdir()                        # only when this was the last run
    except OSError:
        pass


def open_app(run: dict) -> None:
    """launch(), leaving nothing behind when it fails or is interrupted."""
    try:
        launch(run)
    except BaseException:
        finish(run)
        raise


def cmd_start(args):
    repo = args.repo.resolve()
    if not (repo / "main.py").exists() or not (repo / "ui" / "main_window.py").exists():
        die(f"{repo} isn't an AniGUI checkout")
    for r in runs():
        if not ours(r) and not r.get("kept"):          # crashed, or quit by itself after 30 quiet minutes
            print(f"(cleaning up after run {r['id']}, which had ended by itself)", file=sys.stderr)
            finish(r)
    others = [r["id"] for r in runs() if ours(r)]
    if others:
        print(f"(also running: {', '.join(others)}; use --run on every command)", file=sys.stderr)
    rid = f"{dt.datetime.now():%m%d-%H%M}-{secrets.token_hex(2)}"
    folder = BASE / rid
    try:
        run = prepare(args, repo, rid, folder)
    except BaseException:
        discard(folder)
        raise
    open_app(run)
    st = ask(run, cmd="info")
    note(run, f"ready  ->  {brief(st)}")
    print(f"run {rid}: AniGUI {st['version']} from {repo} ({run['commit']})\n{brief(st)}\nevidence: {run['evidence']}")


def prepare(args, repo: Path, rid: str, folder: Path) -> dict:
    """The run's own folder: settings, saved episodes, and what `stop` needs to know."""
    home = folder / "home"
    (home / "data" / "bin").mkdir(parents=True)
    os.chmod(folder, 0o700)
    evidence = (args.evidence or SKILL_REPO / "shots" / "verify" / rid).resolve()
    evidence.mkdir(parents=True, exist_ok=True)

    seeds = {} if args.fresh else dict(SEEDS)
    if not args.fresh:
        seeds["last_version"] = re.search(r'__version__ = "([^"]+)"', (repo / "core" / "__init__.py").read_text()).group(1)
    for kv in args.pref:
        key, _, value = kv.partition("=")
        seeds[key] = value
    ini = folder / "settings.ini"
    ini.write_text("[General]\n" + "".join(f"{k}={v}\n" for k, v in seeds.items()))

    fixture = not args.live
    cli = home / "data" / "bin" / "ani-cli"
    if fixture and not args.fresh:
        cli.write_text('#!/bin/sh\n# stand-in for verification: Setup only asks its version\nversion_number="5.1.8"\n'
                       'if [ "$1" = "-V" ]; then echo "$version_number"; else echo "stand-in ani-cli" >&2; exit 1; fi\n')
        cli.chmod(0o755)
    elif args.live and not args.fresh:               # the way Setup gets it: pinned, checksum-verified
        got = subprocess.run([str(find_python(repo)), "-c", "from core import setup; setup.install_ani_cli()"], cwd=repo,
                             env={**os.environ, "ANIGUI_HOME": str(home), "PYTHONDONTWRITEBYTECODE": "1"},
                             capture_output=True, text=True)
        if got.returncode:
            print(f"(couldn't get ani-cli, the last fallback: {got.stderr.strip().splitlines()[-1]})", file=sys.stderr)
    clips = {}
    if fixture and not args.fresh:
        clips = make_clips(home / "downloads")
        if not clips:
            print("(no ffmpeg: there's no saved episode to play in this run)", file=sys.stderr)

    sock = folder / "ctl.sock"
    if len(str(sock)) > 100:
        die(f"{sock} is too long for a socket; set TMPDIR to something shorter")
    head = subprocess.run(["git", "-C", str(repo), "log", "-1", "--format=%h %s"], capture_output=True, text=True).stdout.strip()
    dirty = subprocess.run(["git", "-C", str(repo), "status", "--porcelain", "-uno"], capture_output=True, text=True).stdout.strip()
    run = {"id": rid, "dir": str(folder), "home": str(home), "ini": str(ini), "sock": str(sock), "evidence": str(evidence),
           "repo": str(repo), "commit": head + (" + uncommitted changes" if dirty else ""), "python": str(find_python(repo)),
           "fixture": fixture, "fresh": args.fresh, "sound": args.sound, "offscreen": args.offscreen, "clips": clips,
           "env": dict(kv.split("=", 1) for kv in args.env), "pid": 0, "ipc": None}
    Path(folder, "real.json").write_text(json.dumps(real_state()))
    note(run, f"start {'fixture' if fixture else 'live'}{' fresh' if args.fresh else ''} {repo} @ {run['commit']} prefs={args.pref} env={args.env}")
    return run


def end_process(run: dict) -> str:
    if not ours(run):
        return "had already quit"
    how = "quit normally"
    try:
        ask(run, cmd="quit", timeout=5)
    except ConnectionError:
        how = "didn't answer"
    for sig, wait in ((None, 8), (signal.SIGTERM, 4), (signal.SIGKILL, 2)):
        if sig is not None and ours(run):
            how = f"had to be stopped ({sig.name})"
            os.kill(run["pid"], sig)
        end = time.time() + wait
        while time.time() < end:
            if not ours(run):
                return how
            time.sleep(0.1)
    return "is STILL RUNNING"


def cmd_restart(args):
    run = current(args)
    how = end_process(run)
    open_app(run)
    st = ask(run, cmd="info")
    note(run, f"restart (it {how})  ->  {brief(st)}")
    print(f"AniGUI {how} and opened again on the same data\n{brief(st)}")


def finish(run: dict, keep: bool = False) -> bool:
    """Quit AniGUI and delete the run's data, keeping its log with the evidence. False when
    something is wrong: it won't quit, or the person's own AniGUI files changed meanwhile."""
    how = end_process(run)
    log = Path(run["dir"], "app.log")
    if log.exists():
        shutil.copyfile(log, Path(run["evidence"], "app.log"))
    errors, gone, changed = tracebacks(run), not ours(run), real_changes(run)
    if keep or not gone:
        run["kept"] = True
        save(run)
        print(f"run {run['id']}: AniGUI {how}; data kept in {run['dir']}")
    else:
        discard(Path(run["dir"]))
        print(f"run {run['id']}: AniGUI {how}; its data is gone")
    real = "unchanged" if not changed else f"{len(changed)} file(s) CHANGED"
    note(run, f"stop  ->  AniGUI {how}; {errors} error(s) in app.log; your own AniGUI data: {real}")
    print(f"errors in app.log: {errors}\nyour own AniGUI data and settings: {real}")
    if changed:
        print("\n".join(f"  {p}" for p in changed[:10]))
        print("  Was your own AniGUI open meanwhile? Then that's why. If not, verify.py has a leak: say so.")
    print(f"evidence: {run['evidence']}")
    for f in sorted(Path(run["evidence"]).iterdir()):
        print(f"  {f.name}")
    return gone and not changed


def cmd_stop(args):
    wanted = args.run or os.environ.get("ANIGUI_VERIFY_RUN")
    chosen = runs() if args.all else [r for r in runs() if r["id"] == wanted] if wanted else [current(args)]
    if not chosen:
        print("nothing to stop")
    good = [finish(run, args.keep_data) for run in chosen]
    if args.all:
        for p in BASE.glob("*"):            # a start that was killed outright, before it was a run
            if not (p / "run.json").exists():
                discard(p)
    raise SystemExit(0 if all(good) else 1)


def cmd_runs(_args):
    for r in runs():
        print(f"{r['id']}  {'running' if ours(r) else 'not running'}  {r['commit']}  {r['repo']}")


def cmd_doctor(args):
    run = current(args)
    bad = []

    def check(ok, text):
        print(("ok   " if ok else "BAD  ") + text)
        if not ok:
            bad.append(text)

    check(ours(run), f"process {run['pid']} is the AniGUI this run started")
    try:
        st = ask(run, cmd="info", timeout=8)
    except ConnectionError as exc:
        check(False, str(exc))
        st = None
    if st:
        check(st["main_file"] == str(Path(run["repo"], "main.py")), f"code: {st['main_file']} (AniGUI {st['version']}, {run['commit']})")
        check(st["database"].startswith(run["home"]), f"data: {st['database']}")
        check(st["settings_file"] == run["ini"], f"settings: {st['settings_file']}")
        check(st["qt_platform"] == ("offscreen" if run["offscreen"] else "cocoa" if sys.platform == "darwin" else st["qt_platform"]),
              f"window: {st['qt_platform']} {st['window'][0]}x{st['window'][1]}")
        if sys.platform == "darwin":
            check(st["real_data"] in ("blocked", "absent"), f"your own AniGUI data: {st['real_data']} for this app")
            check(not st["real_settings"], f"your own AniGUI settings: {'READABLE' if st['real_settings'] else 'blocked'} for this app")
        if not run["offscreen"]:
            check(bool(st["libmpv"]), f"built-in player: {st['libmpv'] or 'libmpv not loaded'}")
        if not run["fresh"]:
            check(not st["banner"].startswith("AniGUI needs a quick setup"), "Setup isn't asking for anything")
        print(f"     outside world: {'stand-ins, network off' if run['fixture'] else 'REAL sites'}")
        print(f"     now: {brief(st)}")
    n = tracebacks(run)
    check(n == 0, f"errors in app.log: {n}")
    note(run, f"doctor  ->  {'not worth driving: ' + '; '.join(bad) if bad else 'ok'}")
    raise SystemExit(1 if bad else 0)


# -- looking -------------------------------------------------------------------------------------

def line(i: dict) -> str:
    return (f"{i['role']:<9} {i['name'][:90]!r}" + (f"  [{i['extra'][:110]}]" if i["extra"] else "")
            + (f"  in {i['section']!r}" if i["section"] else "") + ("" if i["on_screen"] else "  (scrolled out)"))


def cmd_ui(args):
    got = ask(current(args), cmd="ui")
    print(brief(got))
    win = None
    for i in got["items"]:
        if not (i["on_screen"] or args.all) or (args.role and i["role"] != args.role):
            continue
        if args.window and args.window.lower() not in i["window"].lower():
            continue
        text = line(i)
        if args.grep and args.grep.lower() not in text.lower():
            continue
        if i["window"] != win:
            win = i["window"]
            print(f"-- {win}")
        print(text)


def cmd_wait(args):
    run = current(args)
    end = time.time() + args.timeout
    while True:
        got = ask(run, cmd="find", name=args.text, role=args.role, section=args.section, window=args.window)
        hits = got["items"]
        in_toast = not args.role and not args.section and args.text.lower() in (got["toast"] + " " + got["banner"]).lower()
        if (not hits and not in_toast) if args.gone else (hits or in_toast):
            text = f"{'gone' if args.gone else 'there'}: {args.text!r}" + (f"  {line(hits[0])}" if hits else "")
            print(text)
            note(run, f"wait {args.text!r}{' gone' if args.gone else ''}  ->  {text}")
            return
        if time.time() > end:
            note(run, f"wait {args.text!r}{' gone' if args.gone else ''}  ->  FAILED after {args.timeout:g} s; {brief(got)}")
            die(f"{args.text!r} was {'still there' if args.gone else 'not there'} after {args.timeout:g} s\n{brief(got)}")
        time.sleep(0.25)


def cmd_shot(args):
    run = current(args)
    n = max((int(p.name[:2]) for p in Path(run["evidence"]).glob("[0-9][0-9]-*.png")), default=0) + 1
    base = Path(run["evidence"], f"{n:02d}-{re.sub(r'[^A-Za-z0-9]+', '-', args.name).strip('-')}")
    time.sleep(args.after)
    got = ask(run, cmd="shot", base=str(base))
    if got.get("error"):
        die(got["error"])
    for s in got["shots"]:
        print(f"{s['path']}  ({s['window']}, {s['size'][0]}x{s['size'][1]})")
    st = ask(run, cmd="info")
    note(run, f"shot {', '.join(Path(s['path']).name for s in got['shots'])}  ->  {brief(st)}")


def cmd_sql(args):
    run = current(args)
    db = sqlite3.connect(f"file:{run['home']}/data/anigui.db?mode=ro", uri=True, timeout=5)
    db.row_factory = sqlite3.Row
    rows = [dict(r) for r in db.execute(args.query).fetchall()]
    db.close()
    text = "\n".join(json.dumps(r, ensure_ascii=False) for r in rows) or "(no rows)"
    print(text)
    note(run, f"sql {args.query}\n  " + text.replace("\n", "\n  "))


def cmd_prefs(args):
    run = current(args)
    time.sleep(1.5)                      # Qt writes the file a moment after a change
    text = "\n".join(x for x in Path(run["ini"]).read_text().splitlines()
                     if not args.grep or args.grep.lower() in x.lower()) or "(none)"
    print(text)
    note(run, f"prefs {args.grep or ''}\n  " + text.replace("\n", "\n  "))


def mpv(path: str, *props: str) -> dict:
    s = socket.socket(socket.AF_UNIX)
    s.settimeout(4)
    s.connect(path)
    out, buf = {}, b""
    for n, prop in enumerate(props, 1):
        s.sendall((json.dumps({"command": ["get_property", prop], "request_id": n}) + "\n").encode())
        while n not in out:
            while b"\n" not in buf:
                chunk = s.recv(1 << 16)
                if not chunk:
                    raise OSError("the player closed its socket")
                buf += chunk
            raw, buf = buf.split(b"\n", 1)
            msg = json.loads(raw)
            if msg.get("request_id") == n and "error" in msg:
                out[n] = msg.get("data")
    s.close()
    return {p: out[n] for n, p in enumerate(props, 1)}


def cmd_player(args):
    """Ask mpv itself (not AniGUI's idea of it), twice, so you can see it's moving."""
    run = current(args)
    props = ("media-title", "path", "time-pos", "duration", "pause", "mute", "volume", "speed", "width", "height", "hwdec-current")
    try:
        one = mpv(run["ipc"], *props)
        time.sleep(args.over)
        two = mpv(run["ipc"], "time-pos", "pause")
    except OSError as exc:
        note(run, f"player  ->  nothing playing ({exc})")
        die(f"nothing is playing ({exc})")
    moved = None if None in (one["time-pos"], two["time-pos"]) else round(two["time-pos"] - one["time-pos"], 2)
    one.update({"time-pos": two["time-pos"], "pause": two["pause"], f"moved in {args.over:g} s": moved})
    text = "\n".join(f"{k}: {v}" for k, v in one.items())
    print(text)
    note(run, "player\n  " + text.replace("\n", "\n  "))


def cmd_log(args):
    print("\n".join(Path(current(args)["dir"], "app.log").read_text(errors="replace").splitlines()[-args.lines:]))


# -- doing -------------------------------------------------------------------------------------------

def where(args) -> dict:
    return {"role": args.role, "section": args.section, "window": args.window, "nth": args.nth}


def said(args, verb: str) -> str:
    extra = "".join(f" --{k} {v!r}" for k, v in (("role", args.role), ("in", args.section), ("window", args.window), ("nth", args.nth)) if v)
    return f"{verb} {args.name!r}{extra}"


def cmd_click(args):
    button = "right" if args.right else "left"
    do(args, said(args, f"{'right-' if args.right else 'double-' if args.double else ''}click"), cmd="click", name=args.name,
       button=button, double=args.double, settle=args.settle, **where(args))


def cmd_hover(args):
    do(args, said(args, "hover"), cmd="hover", name=args.name, settle=args.settle, **where(args))


def cmd_type(args):
    msg = where(args) if args.name else {}
    do(args, f"type {args.text!r}" + (f" into {args.name!r}" if args.name else ""), cmd="type", text=args.text, name=args.name,
       clear=args.clear, settle=args.settle, **msg)


def cmd_key(args):
    for k in args.keys:
        do(args, f"key {k}", cmd="key", key=k, settle=args.settle)


def cmd_menu(args):
    if not args.path:
        print("\n".join(ask(current(args), cmd="menu")["menu"]))
        return
    do(args, f"menu {args.path!r}", cmd="menu", path=args.path, settle=args.settle)


def cmd_scroll(args):
    do(args, f"scroll {args.pixels}", cmd="scroll", pixels=args.pixels, settle=args.settle)


def cmd_resize(args):
    do(args, f"resize {args.w}x{args.h}", cmd="resize", w=args.w, h=args.h, settle=args.settle)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="command", required=True)

    def add(name, fn, help, target=None, acts=False):
        p = sub.add_parser(name, help=help, description=help)
        p.add_argument("--run", help="which run (only needed when several are going)")
        if target:
            p.add_argument("--role", help="button, card, episode, field, combo, checkbox, menuitem, item, player, text…")
            p.add_argument("--in", dest="section", help="only in this row or section (Trending Now…)")
            p.add_argument("--window", help="only in this window (Settings…)")
            if target != "wait":
                p.add_argument("--nth", type=int, help="which one, when several match")
        if acts:
            p.add_argument("--settle", type=int, default=400, help="ms to wait before reporting (default 400)")
        p.set_defaults(fn=fn)
        return p

    p = add("start", cmd_start, "open AniGUI on new, disposable data and wait until it can be used")
    p.add_argument("--live", action="store_true", help="real sites (AniList, Miruro, hianime) instead of the offline stand-ins")
    p.add_argument("--fresh", action="store_true", help="a first launch: nothing watched, Setup not done")
    p.add_argument("--repo", type=Path, default=SKILL_REPO, help="the checkout to run (default: this one)")
    p.add_argument("--pref", action="append", default=[], metavar="KEY=VALUE", help="a setting to start with (keys: ui/context.py DEFAULTS)")
    p.add_argument("--env", action="append", default=[], metavar="KEY=VALUE", help="an environment variable for the app (ANIGUI_SOURCE=hianime…)")
    p.add_argument("--sound", action="store_true", help="play sound (silent by default)")
    p.add_argument("--offscreen", action="store_true", help="no window (no video either)")
    p.add_argument("--evidence", type=Path, help="where proof goes (default: shots/verify/<run> in this checkout)")
    add("doctor", cmd_doctor, "is this run worth driving? (changes nothing)")
    add("runs", cmd_runs, "list runs")
    add("restart", cmd_restart, "quit and open again on the same data")
    p = add("stop", cmd_stop, "quit AniGUI and delete the run's data; the evidence stays")
    p.add_argument("--all", action="store_true", help="every run, also ones that crashed")
    p.add_argument("--keep-data", action="store_true")

    p = add("ui", cmd_ui, "list what's on screen: role, name, state")
    p.add_argument("--all", action="store_true", help="also what's scrolled out of sight")
    p.add_argument("--role")
    p.add_argument("--window")
    p.add_argument("--grep")
    p = add("wait", cmd_wait, "wait until something is there (a label, card, button, toast)", target="wait")
    p.add_argument("text")
    p.add_argument("--gone", action="store_true", help="wait until it's not there")
    p.add_argument("--timeout", type=float, default=10)
    p = add("shot", cmd_shot, "save a picture of every open window to the evidence folder")
    p.add_argument("name")
    p.add_argument("--after", type=float, default=0.6, help="seconds to let animations finish (default 0.6)")
    p = add("sql", cmd_sql, "read the run's database (read-only)")
    p.add_argument("query")
    p = add("prefs", cmd_prefs, "show the run's saved settings")
    p.add_argument("grep", nargs="?")
    p = add("player", cmd_player, "ask the video player itself: file, position, paused…")
    p.add_argument("--over", type=float, default=1.5, help="seconds between two looks (default 1.5)")
    p = add("log", cmd_log, "the app's log")
    p.add_argument("-n", dest="lines", type=int, default=40)

    p = add("click", cmd_click, "click something by its name", target=True, acts=True)
    p.add_argument("name")
    p.add_argument("--right", action="store_true")
    p.add_argument("--double", action="store_true")
    p = add("hover", cmd_hover, "move the pointer over something (your real pointer doesn't move)", target=True, acts=True)
    p.add_argument("name")
    p = add("type", cmd_type, "type text, into a field or wherever the keyboard is", target=True, acts=True)
    p.add_argument("text")
    p.add_argument("--into", dest="name")
    p.add_argument("--clear", action="store_true", help="empty the field first")
    p = add("key", cmd_key, "press keys: Space, Esc, Return, N, Cmd+2…", acts=True)
    p.add_argument("keys", nargs="+")
    p = add("menu", cmd_menu, "choose from the menu bar (\"Go > Stats\"); with no name, list it", acts=True)
    p.add_argument("path", nargs="?")
    p = add("scroll", cmd_scroll, "scroll the page: pixels down (negative: up)", acts=True)
    p.add_argument("pixels", type=int)
    p = add("resize", cmd_resize, "resize the main window", acts=True)
    p.add_argument("w", type=int)
    p.add_argument("h", type=int)

    args = ap.parse_args()
    signal.signal(signal.SIGTERM, lambda *_: sys.exit("stopped"))     # (a command timeout): clean up too
    try:
        args.fn(args)
    except ConnectionError as exc:
        die(str(exc))


if __name__ == "__main__":
    main()
