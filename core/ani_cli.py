"""Running ani-cli headlessly to resolve stream links.

How it works: ANI_CLI_PLAYER points at a small shim whose path contains "mpv".
ani-cli then calls it exactly like a real mpv (URL, Referer, audio, subtitles,
ani-skip flags), and the shim writes those arguments to a capture file instead
of playing anything. `--exit-after-play` makes ani-cli exit right after, so it
never opens its interactive fzf menu.

This module has no Qt dependency; cli_bridge.py wraps it in QProcess for the UI.
"""

from __future__ import annotations

import os
import re
import subprocess
import tempfile
from dataclasses import dataclass, field
from urllib.parse import urlparse
from pathlib import Path

from . import privacy
from .env import child_env, find_curl, find_player, which
from . import paths
from .hianime import UNREACHABLE_MESSAGE, normalize_query

SUPPORTED_VERSIONS = ("5.2",)  # major.minor prefixes this parser was verified against
DEFAULT_TIMEOUT = 60.0

_SHIM_SOURCE = Path(__file__).parent / "bin" / "anigui-mpv-shim"
_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]|\x1b[78]|\r")


class AniCliError(RuntimeError):
    pass


@dataclass(frozen=True)
class ResolveRequest:
    query: str             # the search the user ran (normalized before use)
    index: int             # 1-based position in that search's results
    episode: str           # episode number as listed, e.g. "1" or "12.5"
    dub: bool = False
    quality: str = "best"  # best | worst | 1080 | 720 | 480 ...
    skip_intro: bool = False


@dataclass(frozen=True)
class StreamInfo:
    url: str
    referrer: str | None
    title: str | None
    audio_url: str | None = None
    subtitle_url: str | None = None
    extra_args: tuple[str, ...] = field(default_factory=tuple)  # e.g. ani-skip flags
    show_subtitles: bool = True  # False: load the subtitle track but leave it off (dubs)
    origin: str | None = None    # an Origin header the stream needs (Miruro's servers, 3.0)


_SAFE_ORIGIN = re.compile(r"^https?://[A-Za-z0-9.-]+(:\d+)?$")


def origin_header(info: StreamInfo) -> str | None:
    """'Origin: https://host' for mpv's http-header-fields, or None. Checked strictly, since
    mpv splits that option on commas."""
    if info.origin and _SAFE_ORIGIN.match(info.origin):
        return f"Origin: {info.origin}"
    return None


# -- Discovery ------------------------------------------------------------------

def find_ani_cli() -> str:
    """AniGUI's own copy (installed by Setup) first, then any ani-cli on PATH."""
    managed = paths.bin_dir() / "ani-cli"
    if managed.is_file() and os.access(managed, os.X_OK):
        return str(managed)
    path = which("ani-cli")
    if not path:
        raise AniCliError("ani-cli isn't installed. Open Setup in AniGUI to install it.")
    return path


def ani_cli_version(path: str | None = None) -> str:
    path = path or find_ani_cli()
    # ANI_CLI_PLAYER=debug: without it ani-cli dies on "no player found" before -V runs.
    proc = subprocess.run(
        [path, "-V"], capture_output=True, text=True, timeout=15,
        stdin=subprocess.DEVNULL, env=child_env(ANI_CLI_PLAYER="debug"),
    )
    version = clean_output(proc.stdout).strip().splitlines()
    if proc.returncode != 0 or not version:
        raise AniCliError(f"Could not read ani-cli version: {error_message(proc.stdout, proc.stderr)}")
    return version[-1].strip()


def is_supported(version: str) -> bool:
    return any(version == v or version.startswith(v + ".") for v in SUPPORTED_VERSIONS)


def install_shim() -> str:
    """Copy the shim somewhere whose path has no spaces.

    ani-cli expands $player_function unquoted, so a path with spaces would split.
    """
    candidates = [Path.home() / ".local" / "share" / "anigui" / "bin", Path(tempfile.gettempdir()) / "anigui-bin"]
    for directory in candidates:
        target = directory / "anigui-mpv-shim"
        if any(ch.isspace() for ch in str(target)) or "flatpak" in str(target):
            continue
        directory.mkdir(parents=True, exist_ok=True)
        src = _SHIM_SOURCE.read_bytes()
        if not target.exists() or target.read_bytes() != src:
            target.write_bytes(src)
        target.chmod(0o755)
        return str(target)
    raise AniCliError("No space-free location available for the player shim")


def doctor() -> list[tuple[str, bool, str]]:
    """Startup self-test. Returns (check, ok, detail) rows."""
    rows: list[tuple[str, bool, str]] = []
    try:
        path = find_ani_cli()
        rows.append(("ani-cli", True, path))
        try:
            version = ani_cli_version(path)
            ok = is_supported(version)
            detail = version if ok else f"{version} (tested with {', '.join(SUPPORTED_VERSIONS)}.x; may still work)"
            rows.append(("ani-cli version", ok, detail))
        except AniCliError as exc:
            rows.append(("ani-cli version", False, str(exc)))
    except AniCliError as exc:
        rows.append(("ani-cli", False, str(exc)))

    try:
        curl = find_curl()
        impersonating = not os.path.basename(curl) == "curl"
        rows.append(("curl", True, curl + ("" if impersonating else " (plain curl; install curl-impersonate if Cloudflare blocks)")))
    except FileNotFoundError as exc:
        rows.append(("curl", False, str(exc)))

    player = find_player()
    rows.append(("player", bool(player), f"{player[0]} at {player[1]}" if player else "Open Setup in AniGUI to install IINA"))
    return rows


# -- Command building and parsing ----------------------------------------------

def build_command(
    req: ResolveRequest, ani_cli: str, shim: str, capture_path: str
) -> tuple[list[str], dict[str, str]]:
    query = normalize_query(req.query).lstrip("-").strip()
    if not query:
        raise AniCliError("Empty search query")
    if req.index < 1:
        raise AniCliError("Result index must be 1 or higher")

    args = [
        "-S", str(req.index),
        "-e", req.episode,
        "-q", req.quality,
        "--exit-after-play",
    ]
    if req.dub:
        args.append("--dub")
    if req.skip_intro:
        args.append("--skip")
    args.append(query)

    env = child_env(
        ANI_CLI_PLAYER=shim,
        ANIGUI_CAPTURE=capture_path,
        ANI_CLI_LOG="0",
        ANI_CLI_EXACT="0",
        # Headless runs never open ani-cli's menu, so any existing command satisfies
        # its menu dependency check; this removes the need to install fzf.
        ANI_CLI_MENU="true",
        ANI_CLI_PLAYER_FLAGS="",
        ANI_CLI_SKIP_INTRO="0",
    )
    env.pop("ANI_CLI_MODE", None)
    env.pop("ANI_CLI_QUALITY", None)
    return [ani_cli, *args], env


def parse_capture(data: bytes) -> StreamInfo:
    args = [a.decode("utf-8", "replace") for a in data.split(b"\0") if a]
    if not args:
        raise AniCliError("ani-cli did not hand a stream to the player")

    url = args[-1]
    referrer = title = audio = subs = None
    for arg in args[:-1]:
        if arg.startswith("--referrer="):
            referrer = arg.split("=", 1)[1] or None
        elif arg.startswith("--force-media-title="):
            title = arg.split("=", 1)[1] or None
        elif arg.startswith("--audio-file="):
            audio = arg.split("=", 1)[1] or None
        elif arg.startswith("--sub-file="):
            subs = arg.split("=", 1)[1] or None
        # Anything else is dropped: only these four values ever reach the player, so a
        # hostile page can't smuggle player options (like --script) through ani-cli.

    if not is_web_url(url):
        raise AniCliError(f"Unexpected stream URL from ani-cli: {url[:120]}")
    audio = audio if audio and is_web_url(audio) else None
    subs = subs if subs and is_web_url(subs) else None
    referrer = referrer if referrer and is_web_url(referrer) else None
    return StreamInfo(url, referrer, title, audio, subs, ())


def is_web_url(value: str) -> bool:
    """An http(s) link with nothing a player could read as an option or a second value."""
    if not value.startswith(("https://", "http://")) or len(value) > 4096:
        return False
    return not any(ord(c) < 32 or c in ' "\\' or ord(c) == 127 for c in value)


MEDIA_EXTS = {".ts", ".mp4", ".m4a", ".aac", ".mkv", ".vtt", ".ass", ".srt"}


def is_download(value: str | None) -> bool:
    """A file AniGUI saved (Downloads, 2.0): a full path to a media file that exists, with
    nothing in it a player could read as an option."""
    if not value or not os.path.isabs(value) or len(value) > 4096:
        return False
    if any(ord(c) < 32 or ord(c) == 127 for c in value):
        return False
    return Path(value).suffix.lower() in MEDIA_EXTS and os.path.isfile(value)


def is_playable(value: str) -> bool:
    """A web link, or an episode saved on this Mac."""
    return is_web_url(value) or is_download(value)


def clean_output(text: str) -> str:
    return _ANSI.sub("", text)


_FETCH_FAILED = re.compile(r"could not fetch (https?://\S+)", re.IGNORECASE)


def blocked_message(url: str) -> str:
    """Message for a server ani-cli couldn't reach. hianime's video servers live on other domains."""
    host = urlparse(url).hostname or ""
    if host and "hianime" not in host:
        return (f"Can't reach {host} (hianime's video server) from your network. Some internet providers "
                "block it. Turn on a VPN such as Cloudflare WARP, then try again.")
    return UNREACHABLE_MESSAGE


def error_message(stdout: str, stderr: str, code: int | None = None) -> str:
    # ani-cli prints "Connection error: could not fetch <url>" and then a generic
    # "No sources found"; the connection error is the real cause, so look for it first.
    m = _FETCH_FAILED.search(clean_output(stderr + "\n" + stdout))
    if m and "no http response" in (stderr + stdout).lower():
        return blocked_message(m.group(1).rstrip(").,"))
    for stream in (stderr, stdout):
        lines = [ln.strip() for ln in clean_output(stream).splitlines() if ln.strip()]
        lines = [ln for ln in lines if not ln.startswith("tput:")]
        if lines:
            return friendly(lines[-1])
    return f"ani-cli exited with code {code}" if code is not None else "ani-cli failed"


def friendly(message: str) -> str:
    """Turn ani-cli's network errors into something a person can act on."""
    low = message.lower()
    if "connection error" in low or "no http response" in low or "could not fetch" in low:
        return UNREACHABLE_MESSAGE
    if "blocked by cloudflare" in low:
        return "hianime answered with Cloudflare's bot check. Install curl-impersonate (brew install curl-impersonate) and try again."
    return message


# -- Synchronous resolve (used by tests and the terminal tool) -----------------

_NO_SOURCES = re.compile(r"no sources found", re.IGNORECASE)


def _diagnose_blocked(req: ResolveRequest) -> str | None:
    """ani-cli 5.2+ hides the server it couldn't reach (just "No sources found").
    Read the same Miruro episode page to find which stream host didn't answer."""
    from urllib.parse import quote

    from .miruro import WATCH_URL, MiruroClient, MiruroError, candidates

    query = normalize_query(req.query).lstrip("-").strip()
    try:
        client = MiruroClient()
        shows = client.search(query)
        if not 1 <= req.index <= len(shows):
            return None
        show = shows[req.index - 1]
        page = client._get(WATCH_URL.format(quote(show.miruro_id, safe=""), quote(req.episode, safe=".")))
        found = candidates(page, req.dub)
    except (MiruroError, OSError, ValueError):
        return None
    for cand in found:
        status, _body = client.fetch(cand.url, cand.referrer, cand.origin)
        if status is None:
            return blocked_message(cand.url)
        if 200 <= status < 300:
            return None
    return None


def resolve_stream(req: ResolveRequest, timeout: float = DEFAULT_TIMEOUT) -> StreamInfo:
    privacy.LOG.record("https://miruro.cx/")   # ani-cli 5.2+ asks Miruro for the video
    ani_cli = find_ani_cli()
    shim = install_shim()
    fd, capture = tempfile.mkstemp(prefix="anigui-", suffix=".args")
    os.close(fd)
    try:
        cmd, env = build_command(req, ani_cli, shim, capture)
        try:
            proc = subprocess.run(
                cmd, env=env, capture_output=True, text=True,
                stdin=subprocess.DEVNULL, timeout=timeout,
            )
        except subprocess.TimeoutExpired as exc:
            raise AniCliError(f"ani-cli timed out after {timeout:.0f}s") from exc

        data = Path(capture).read_bytes()
        if proc.returncode != 0 or not data:
            message = error_message(proc.stdout, proc.stderr, proc.returncode)
            if _NO_SOURCES.search(message):
                blocked = _diagnose_blocked(req)
                if blocked:
                    raise AniCliError(blocked)
            raise AniCliError(message)
        return parse_capture(data)
    finally:
        try:
            os.unlink(capture)
        except OSError:
            pass


__all__ = [
    "AniCliError", "ResolveRequest", "StreamInfo", "SUPPORTED_VERSIONS",
    "find_ani_cli", "ani_cli_version", "is_supported", "install_shim", "doctor",
    "build_command", "parse_capture", "clean_output", "error_message", "resolve_stream",
]
