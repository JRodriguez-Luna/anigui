"""Playback: resolve streams, run the player, track progress, auto-play the next episode.

    PlaybackController.play(anime_id, title, episode)
        -> StreamResolver: locate the show for ani-cli -S, resolve with ani-cli
        -> live Session? load into the open player : launch IINA/mpv with an IPC socket
        -> Session: save position every few seconds, mark watched at 90%,
           prefetch the next episode near the end, count down and load it at EOF.

Without IPC (the player never opened its socket) playback still works; it just
isn't tracked, same as Step 3.
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass, field, replace
from typing import Callable

from PySide6.QtCore import QObject, QTimer, Signal

from core import aniskip, sharper
from core.ani_cli import StreamInfo, is_playable, origin_header
from core.catalog import MIRURO_EPISODE, CatalogError, anilist_id_of
from core.hianime import HianimeError
from core.mpv_ipc import MpvIpc
from core.resolver import ResolveError, Resolver
from core.player import PLAYER_NAMES
from core.stills import number_key

from .showprefs import show_pref, sub_style
from .context import AppContext
from .downloads import offline_stream

SAVE_EVERY_S = 5.0
PREFETCH_REMAINING_S = 120.0
COUNTDOWN_S = 5
RESUME_MIN_S = 30.0          # don't bother resuming the first 30 seconds
RESUME_TAIL_S = 60.0         # or the last minute (credits)
MAX_TICK_S = 10.0            # a bigger jump in position is a seek, not watching
IPC_TIMEOUT_MS = 12_000


def media_title(title: str, episode: str) -> str:
    return f"{title} — Episode {episode}"


def resume_point(p) -> float | None:
    """Where an episode you're partway through resumes (a core.store.Progress), or None: not
    in the first 30 seconds, nor in the last minute (credits)."""
    if not p or p.completed or p.position < RESUME_MIN_S:
        return None
    if p.duration and p.position > p.duration - RESUME_TAIL_S:
        return None
    return p.position


# -- Resolving ----------------------------------------------------------------------------

@dataclass
class ResolveJob:
    anime_id: str
    title: str
    episode: str
    on_ready: Callable[[StreamInfo], None]
    on_fail: Callable[[str], None]
    on_status: Callable[[str], None] = lambda _s: None
    retried: bool = False
    cancelled: bool = False
    request_id: str | None = None
    dub: bool | None = None          # None = follow the Sub/Dub preference
    fell_back_to_sub: bool = False
    in_app_failed: bool = False      # the 3.0 resolver gave up: ani-cli finds it instead
    started_at: float = field(default_factory=time.monotonic)
    found_by: str = "ani-cli"

    def cancel(self) -> None:
        self.cancelled = True


LINK_TTL_S = 15 * 60          # a found stream link is reused this long (pre-resolved on hover, 3.0)
WARM_AT_ONCE = 2


def in_app_resolver_on() -> bool:
    """3.0 finds streams inside AniGUI; ANIGUI_RESOLVER=ani-cli goes back to ani-cli for every Play."""
    return os.environ.get("ANIGUI_RESOLVER", "").lower() != "ani-cli"


class StreamResolver(QObject):
    """Turns (show, episode) into a StreamInfo. Several jobs can run at once.

    3.0: the stream is found inside AniGUI (core.resolver, three requests, the show's episode
    id already known), and ani-cli takes over by itself if that fails. Found links are kept for
    a while, and warm() finds one before you click (an episode under the cursor, the next
    episode near the end), so most Plays start without waiting."""

    def __init__(self, ctx: AppContext, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self._jobs: dict[str, ResolveJob] = {}
        self._links: dict[tuple, tuple[float, StreamInfo]] = {}
        self._warming: set[tuple] = set()
        self._in_app = Resolver(ctx.catalog.hianime) if hasattr(ctx.catalog, "hianime") else None
        ctx.bridge.streamResolved.connect(self._on_resolved)
        ctx.bridge.failed.connect(self._on_failed)

    def prepare(self, anime_id: str, title: str, episode: str, on_ready, on_fail, on_status=None,
                online: bool = False) -> ResolveJob:
        """online: always find the stream, even for an episode saved on this Mac (Downloads)."""
        job = ResolveJob(anime_id, title, episode, on_ready, on_fail, on_status or (lambda _s: None))
        local = None if online else offline_stream(self.ctx, anime_id, episode)
        if local is not None:          # saved on this Mac (2.0): no internet needed
            QTimer.singleShot(0, lambda: job.cancelled or job.on_ready(local))
            return job
        self._locate(job)
        return job

    def cancel(self, job: ResolveJob | None) -> None:
        if job is None:
            return
        job.cancel()
        if job.request_id:
            self._jobs.pop(job.request_id, None)
            self.ctx.bridge.cancel(job.request_id)

    # -- 3.0: inside AniGUI ------------------------------------------------------------------

    def _choice(self, job: ResolveJob) -> tuple[bool, str]:
        dub = bool(show_pref(self.ctx, job.anime_id, "dub")) if job.dub is None else job.dub
        return dub, str(show_pref(self.ctx, job.anime_id, "quality") or "best")

    def _key(self, anime_id: str, episode: str, dub: bool, quality: str) -> tuple:
        return (anime_id, episode, dub, quality)

    def cached_link(self, anime_id: str, episode: str, dub: bool, quality: str) -> StreamInfo | None:
        hit = self._links.get(self._key(anime_id, episode, dub, quality))
        if hit and time.monotonic() - hit[0] < LINK_TTL_S:
            return hit[1]
        return None

    def _find(self, anime_id: str, title: str, episode: str, dub: bool, quality: str) -> tuple[StreamInfo, str]:
        """Worker thread: Miruro first, then hianime (2.1.0: Miruro answered more episodes, faster,
        in tools/bench_resolve.py); ANIGUI_SOURCE=hianime asks hianime first. Returns (stream,
        where it came from); when every source fails, the error names each one."""
        sources = [("Miruro", self._on_miruro), ("hianime", self._on_hianime)]
        if os.environ.get("ANIGUI_SOURCE", "").lower() == "hianime":
            sources.reverse()
        failed: dict[str, Exception] = {}
        for name, find in sources:
            try:
                info = find(anime_id, title, episode, dub, quality)
            except (HianimeError, OSError) as exc:
                failed[name] = exc
                continue
            if info is not None:
                if failed:
                    print(f"resolver: {', '.join(f'{n} failed ({e})' for n, e in failed.items())}; "
                          f"found on {name}", flush=True)
                return info, name
        if not failed:
            raise ResolveError(f"Episode {episode} isn't listed for this show.")
        if len(failed) == 1:
            raise next(iter(failed.values()))
        raise ResolveError(f"{failed['hianime']} Miruro: {failed['Miruro']}")

    def _on_miruro(self, anime_id: str, title: str, episode: str, dub: bool, quality: str) -> StreamInfo | None:
        show = self.ctx.catalog.miruro_show(anime_id)
        if show is None:                       # no AniList link: Miruro can't be asked
            return None
        return self.ctx.catalog.miruro.resolve(show, show_title=title, episode=episode, dub=dub, quality=quality).info

    def _on_hianime(self, anime_id: str, title: str, episode: str, dub: bool, quality: str) -> StreamInfo | None:
        episode_id = self.ctx.catalog.episode_id(anime_id, episode)
        if not episode_id or episode_id.startswith(MIRURO_EPISODE):     # not on hianime (found on Miruro)
            return None
        return self._in_app.resolve(episode_id, show_title=title, episode=episode, dub=dub, quality=quality).info

    def warm(self, anime_id: str, title: str, episode: str) -> None:
        """Find this episode's stream now, quietly, so a Play right after starts at once."""
        if self._in_app is None or not in_app_resolver_on():
            return
        dub = bool(show_pref(self.ctx, anime_id, "dub"))
        quality = str(show_pref(self.ctx, anime_id, "quality") or "best")
        key = self._key(anime_id, episode, dub, quality)
        if key in self._warming or len(self._warming) >= WARM_AT_ONCE or self.cached_link(*key):
            return
        if offline_stream(self.ctx, anime_id, episode) is not None:
            return
        self._warming.add(key)

        def done(found, key=key):
            self._warming.discard(key)
            self._links[key] = (time.monotonic(), found[0])

        self.ctx.runner.submit(self._find, anime_id, title, episode, dub, quality,
                               on_done=done, on_error=lambda _msg, key=key: self._warming.discard(key))

    def _locate(self, job: ResolveJob) -> None:
        if self._in_app is None or not in_app_resolver_on() or job.in_app_failed:
            self._locate_cli(job)
            return
        dub, quality = self._choice(job)
        cached = self.cached_link(job.anime_id, job.episode, dub, quality)
        if cached is not None:
            job.found_by = "ready (warmed)"
            QTimer.singleShot(0, lambda: job.cancelled or self._deliver(job, cached))
            return
        job.found_by = "inside AniGUI"
        job.on_status("Finding stream…")
        key = self._key(job.anime_id, job.episode, dub, quality)

        def done(found, j=job, key=key):
            info, source = found
            self._links[key] = (time.monotonic(), info)
            j.found_by = f"inside AniGUI ({source})"
            if not j.cancelled:
                self._deliver(j, info)

        self.ctx.runner.submit(self._find, job.anime_id, job.title, job.episode, dub, quality,
                               on_done=done, on_error=lambda msg, j=job, d=dub: self._in_app_failed(j, msg, d))

    def _in_app_failed(self, job: ResolveJob, message: str, dub: bool) -> None:
        if job.cancelled:
            return
        if dub and "dubbed" in message and not job.fell_back_to_sub:
            # Not every episode has a dub; play it subbed instead of failing.
            job.dub, job.fell_back_to_sub = False, True
            job.on_status("No dub for this episode, trying sub…")
            self._locate(job)
            return
        if anilist_id_of(job.anime_id) is not None or self.ctx.catalog.hianime.is_down():
            self._fail(job, message)                   # ani-cli only knows hianime: nothing to ask
            return
        print(f"resolver: finding it inside AniGUI failed ({message}); asking ani-cli", flush=True)
        job.in_app_failed, job.found_by = True, "ani-cli (fallback)"
        self._locate_cli(job)

    # -- ani-cli (2.x, and the fallback) --------------------------------------------------------

    def _locate_cli(self, job: ResolveJob) -> None:
        job.on_status("Finding stream…")
        self.ctx.runner.submit(
            self.ctx.catalog.play_request, job.anime_id, job.episode, title=job.title,
            dub=bool(show_pref(self.ctx, job.anime_id, "dub")) if job.dub is None else job.dub,
            quality=str(show_pref(self.ctx, job.anime_id, "quality") or "best"),
            on_done=lambda req, j=job: self._resolve(j, req),
            on_error=lambda msg, j=job: self._fail(j, msg),
        )

    def _resolve(self, job: ResolveJob, request) -> None:
        if job.cancelled:
            return
        job.on_status("Resolving stream…")
        job.request_id = self.ctx.bridge.resolve(request)
        self._jobs[job.request_id] = job

    def _on_resolved(self, request_id: str, info: StreamInfo) -> None:
        job = self._jobs.pop(request_id, None)
        if job is None or job.cancelled:
            return
        try:
            self.ctx.catalog.verify_stream(job.anime_id, info.title)
        except CatalogError:
            if not job.retried:  # search order shifted under us; look it up again once
                job.retried, job.request_id = True, None
                self._locate_cli(job)
                return
            self._fail(job, "ani-cli kept picking a different show. Try searching for it again.")
            return
        self._deliver(job, info)

    def _deliver(self, job: ResolveJob, info: StreamInfo) -> None:
        print(f"resolver: episode {job.episode} found {job.found_by} in {time.monotonic() - job.started_at:.2f} s",
              flush=True)
        # Subtitles are made for the Japanese audio: with a dub they're out of sync and worded
        # differently, so they're loaded but off unless Settings says otherwise.
        dub = (self.ctx.pref("dub", False) if job.dub is None else job.dub) and not job.fell_back_to_sub
        if dub and not self.ctx.pref("dub_subtitles"):
            info = replace(info, show_subtitles=False)
        job.on_ready(info)

    def _on_failed(self, request_id: str, message: str) -> None:
        job = self._jobs.pop(request_id, None)
        if job is None or job.cancelled:
            return
        if "no sources found for dub" in message.lower() and not job.fell_back_to_sub:
            # Not every episode has a dub; play it subbed instead of failing.
            job.dub, job.fell_back_to_sub, job.request_id = False, True, None
            job.on_status("No dub for this episode, trying sub…")
            self._locate_cli(job)
            return
        self._fail(job, message)

    @staticmethod
    def _fail(job: ResolveJob, message: str) -> None:
        if not job.cancelled:
            job.on_fail(message)


# -- A running player ---------------------------------------------------------------------

@dataclass
class _Now:
    anime_id: str
    title: str
    episode: str
    position: float | None = None
    duration: float | None = None
    last_save: float = 0.0
    pending_tracks: list[tuple[str, str, str]] = field(default_factory=list)   # (command, url, flag)
    watched: float = 0.0                          # seconds played since the last save (for stats)
    paused: bool = False
    skips: list[aniskip.Segment] | None = None   # None until looked up
    skipped: set[str] = field(default_factory=set)
    ended: bool = False                           # reached the end (auto-next started once)


@dataclass(frozen=True)
class _Target:
    anime_id: str
    title: str
    episode: str
    label: str          # "Episode 5", or "Season 3" when auto-play moves to the next season


class Session(QObject):
    """One player window, possibly playing several episodes in a row."""

    saved = Signal(str, str)            # anime_id, episode
    episodeChanged = Signal(str, str)   # auto-next moved on
    notice = Signal(str, bool)          # message, is_error
    ended = Signal()
    untracked = Signal()                # player never opened its control socket
    osd = Signal(str, int)              # built-in player: a short message for its own overlay
    countdown = Signal(str, int)        # built-in player: "Episode 6", seconds left (-1: none)

    def __init__(self, ctx: AppContext, resolver: StreamResolver, kind: str, ipc_path: str,
                 anime_id: str, title: str, episode: str, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.ctx, self.resolver, self.kind = ctx, resolver, kind
        self.now = _Now(anime_id, title, episode)
        self.episodes: list[str] | None = None
        self.filler_keys: set[str] = set()  # filler / recap episodes (number keys), for Skip fillers
        self.next_job: ResolveJob | None = None
        self.next_info: StreamInfo | None = None
        self.advance_when_ready = False
        self.loading = False
        self.closed = False
        self._target: _Target | None = None          # what auto-play will play next
        self.next_season = None                       # catalog.NextSeason after the last episode
        self._season_looked_up: str | None = None     # show whose next season was looked up
        self._waiting_for_season = False
        self._countdown_left = 0
        self._countdown = QTimer(self, interval=1000)
        self._countdown.timeout.connect(self._tick)

        self.ipc = MpvIpc(ipc_path, self)
        self.ipc.connected.connect(self._on_connected)
        self.ipc.gaveUp.connect(self._on_gave_up)
        self.ipc.disconnected.connect(self._on_closed)
        self.ipc.propertyChanged.connect(self._on_property)
        self.ipc.event.connect(self._on_event)
        self.ipc.start(IPC_TIMEOUT_MS)
        self._load_episode_list()
        ctx.events.changed.connect(self._pref_changed)

    @property
    def embedded(self) -> bool:
        return self.kind == "anigui"

    def _osd(self, text: str, ms: int) -> None:
        """mpv's on-screen text, or the built-in player's own message chip."""
        if self.embedded:
            self.osd.emit(text, int(ms))
        else:
            self.ipc.command("show-text", text, ms)

    # -- for the built-in player's controls ----------------------------------------------

    def segment_at(self, position: float | None):
        """The intro / ending / recap you're in (to offer Skip), if any."""
        n = self.now
        if position is None or not n.skips:
            return None
        return next((seg for seg in n.skips if seg.contains(position)), None)

    def skip(self, seg) -> None:
        n = self.now
        n.skipped.add(seg.kind)
        target = seg.end if not n.duration else min(seg.end, n.duration)
        self.ipc.command("seek", f"{target:.2f}", "absolute")

    def play_next_now(self) -> None:
        """Up next's Play now."""
        self._countdown.stop()
        self.countdown.emit("", -1)
        if self.next_info:
            self._play_next()
        elif self._target:
            self.advance_when_ready = True
            if not self.next_job:
                self._prefetch(self._target)

    def hold(self) -> None:
        """The built-in player went out of sight, paused: nothing moves on to the next episode
        until you're back (no Up next, no rolling into a next season found meanwhile)."""
        self.cancel_countdown()
        self._waiting_for_season = False

    def cancel_countdown(self) -> None:
        """Up next's Cancel: stay on this episode."""
        self._countdown.stop()
        self.countdown.emit("", -1)
        self.advance_when_ready = False

    def _pref_changed(self, key: str, value) -> None:
        if key == "skip_fillers" and value and not self.filler_keys:
            self._load_fillers()

    @property
    def alive(self) -> bool:
        return not self.closed and self.ipc.is_connected

    # -- control ------------------------------------------------------------------------

    def load(self, info: StreamInfo, anime_id: str, title: str, episode: str, start: float | None) -> None:
        """Play another episode in this same player window."""
        self.save()
        self._countdown.stop()
        self.countdown.emit("", -1)
        same_show = anime_id == self.now.anime_id
        self._cancel_next()
        self.now = _Now(anime_id, title, episode)
        if not same_show:
            self.episodes, self.filler_keys = None, set()
            self._load_episode_list()
        self.loading = True
        self.ipc.command("set_property", "options/referrer", info.referrer or "")
        self.ipc.command("set_property", "options/http-header-fields", origin_header(info) or "")
        self.ipc.command("set_property", "force-media-title", media_title(title, episode))
        self.ipc.command("set_property", "options/start", f"{start:.0f}" if start else "none")
        self.now.pending_tracks = [("audio-add", info.audio_url, "select")] if info.audio_url else []
        if info.subtitle_url:
            self.now.pending_tracks.append(("sub-add", info.subtitle_url,
                                            "select" if info.show_subtitles else "auto"))
        if not is_playable(info.url) or any(u and not is_playable(u) for u in (info.audio_url, info.subtitle_url)):
            self.notice.emit("The stream link didn't look right, so it wasn't opened.", True)
            return
        if self.embedded:
            self.ipc.command("set_property", "pause", False)    # you pressed Play (it may wait paused)
        self.ipc.command("loadfile", info.url, "replace")

    def save(self) -> None:
        n = self.now
        if n.position is None:
            return
        self.ctx.store.record_progress(n.anime_id, n.episode, n.position, n.duration)
        if n.watched:
            self.ctx.store.log_watch(n.anime_id, n.episode, n.watched)
            n.watched = 0.0
        n.last_save = time.monotonic()
        self.saved.emit(n.anime_id, n.episode)

    def close(self) -> None:
        self._on_closed()

    # -- IPC events ---------------------------------------------------------------------

    def _on_connected(self) -> None:
        # eof-reached: IINA keeps the window open at the end of a file (mpv's keep-open), and
        # then mpv reports the end through this property instead of an end-file event.
        # The 3.0 player asks for the position; today's is told of every change, as before
        new = self.embedded and bool(self.ctx.pref("new_player", False))
        (self.ipc.poll if new else self.ipc.observe)("time-pos")
        for name in ("duration", "pause", "eof-reached"):
            self.ipc.observe(name)

    def _on_gave_up(self) -> None:
        self.closed = True
        self.untracked.emit()

    def _on_closed(self) -> None:
        if self.closed:
            return
        self.save()
        self.closed = True
        self._countdown.stop()
        self._cancel_next()
        self.ipc.stop()
        self.ended.emit()

    def _on_property(self, name: str, value) -> None:
        n = self.now
        if name == "time-pos" and isinstance(value, (int, float)) and not self.loading:
            if n.position is not None and not n.paused and 0 < value - n.position <= MAX_TICK_S:
                n.watched += value - n.position   # normal playback; seeks and skips jump further
            n.position = float(value)
            if n.skips is None:
                self._lookup_skips()  # in case the duration arrived while the file was still loading
            if self._maybe_skip(n.position):
                return
            if time.monotonic() - n.last_save >= SAVE_EVERY_S:
                self.save()
            self._maybe_prefetch()
        elif name == "duration" and isinstance(value, (int, float)) and value > 0 and not self.loading:
            n.duration = float(value)
            self._lookup_skips()
        elif name == "pause":
            n.paused = value is True
            self.ipc.set_polling(not n.paused)
            if n.paused:
                self.save()
        elif name == "eof-reached" and value is True and not self.loading:
            self._on_eof()

    def _on_event(self, name: str, msg: dict) -> None:
        if name == "file-loaded":
            self.loading = False
            for cmd, url, flag in self.now.pending_tracks:
                self.ipc.command(cmd, url, flag)   # "auto": added, but not switched on
            self.now.pending_tracks = []
            for prop, value in sub_style(self.ctx, self.now.anime_id):   # your subtitle style (2.0)
                self.ipc.command("set_property", prop, value)
            if self.ctx.pref("sharper"):   # Sharper picture (2.0)
                self.ipc.command("set_property", "glsl-shaders", sharper.shaders_value(True))
        elif name == "end-file":
            reason = msg.get("reason")
            if reason == "eof":
                self._on_eof()
            elif reason == "error" and not self.loading:
                self.notice.emit("The player couldn't play this stream.", True)
            elif not self.loading:
                self.save()
        elif name == "playback-restart":
            self.ipc.ask()                   # a seek while paused still moves the bar
        elif name == "shutdown":
            self._on_closed()

    def _on_eof(self) -> None:
        """The episode played to the end (end-file, or eof-reached when the player keeps open)."""
        n = self.now
        if n.ended:
            return
        n.ended = True
        print(f"playback: episode {n.episode} finished; auto-play {'on' if self.ctx.pref('autoplay', True) else 'off'}, "
              f"next {self._next_number()}", flush=True)
        if n.duration:
            n.position = n.duration  # count the credits as watched
        self.save()
        self._advance()

    # -- skipping (AniSkip times, applied through the control socket) -------------------

    SKIP_PREFS = {"intro": "skip_intro", "ending": "skip_ending", "recap": "skip_recap"}
    SKIP_TEXT = {"intro": "Skipped intro", "ending": "Skipped ending", "recap": "Skipped recap"}

    def _skip_kinds(self) -> set[str]:
        return {kind for kind, key in self.SKIP_PREFS.items() if show_pref(self.ctx, self.now.anime_id, key)}

    def _lookup_skips(self) -> None:
        n = self.now
        if n.skips is not None or not (self._skip_kinds() or self.embedded):
            return
        n.skips = []  # looking it up

        def find(aid=n.anime_id, title=n.title, ep=n.episode, duration=n.duration):
            mal = self.ctx.catalog.mal_id(aid, title)
            return aniskip.skip_times(mal, ep, duration, cache=self.ctx.store) if mal else []

        def done(segments, aid=n.anime_id, ep=n.episode):
            if (self.now.anime_id, self.now.episode) == (aid, ep):
                self.now.skips = segments

        self.ctx.runner.submit(find, on_done=done)

    def _maybe_skip(self, position: float) -> bool:
        n = self.now
        if not n.skips:
            return False
        kinds = self._skip_kinds()
        for seg in n.skips:
            if seg.kind in kinds and seg.kind not in n.skipped and seg.contains(position):
                n.skipped.add(seg.kind)  # once per episode, so seeking back into it is allowed
                target = seg.end if not n.duration else min(seg.end, n.duration)
                self.ipc.command("seek", f"{target:.2f}", "absolute")
                self._osd(self.SKIP_TEXT[seg.kind], 2000)
                return True
        return False

    # -- auto-next ----------------------------------------------------------------------

    def _load_episode_list(self) -> None:
        self._load_fillers()
        anime_id = self.now.anime_id
        self.ctx.runner.submit(
            self.ctx.catalog.episodes, anime_id,
            on_done=lambda eps, aid=anime_id: aid == self.now.anime_id and setattr(self, "episodes", [e.number for e in eps]),
        )

    def _load_fillers(self) -> None:
        fillers = getattr(self.ctx, "fillers", None)
        if fillers is None or not self.ctx.pref("skip_fillers"):
            return
        aid, title = self.now.anime_id, self.now.title

        def find():
            try:
                media = self.ctx.catalog.enrich(aid, title)
            except Exception:  # noqa: BLE001 - AniList down: hianime's title still works
                media = None
            info = fillers.for_titles([*(media.all_titles if media else ()), title])
            return set(info.kinds)

        self.ctx.runner.submit(find, on_done=lambda keys: aid == self.now.anime_id and setattr(self, "filler_keys", keys))

    def _next_number(self) -> str | None:
        if not self.episodes or self.now.episode not in self.episodes:
            return None
        i = self.episodes.index(self.now.episode)
        rest = self.episodes[i + 1:]
        if self.ctx.pref("skip_fillers"):
            rest = [n for n in rest if number_key(n) not in self.filler_keys]
        return rest[0] if rest else None

    def _next_target(self) -> _Target | None:
        """What auto-play plays next: the next episode, or after the last episode of a
        finished season, the next season's first (once it's been looked up)."""
        n = self.now
        nxt = self._next_number()
        if nxt:
            return _Target(n.anime_id, n.title, nxt, f"Episode {nxt}")
        if self.episodes is not None and self.next_season is not None:
            s = self.next_season
            return _Target(s.anime_id, s.title, s.episode, s.label)
        if self.episodes is not None:                     # Your queue (2.0): the next show you lined up
            for show, episode in self.ctx.store.queue():
                if show.anime_id != n.anime_id:
                    return _Target(show.anime_id, show.title, episode, f"From your queue: {show.title}")
        return None

    def _look_up_next_season(self) -> None:
        """At the last episode: is there a next season to roll into? (Once per show.)"""
        n = self.now
        if self._season_looked_up == n.anime_id or self.episodes is None or self._next_number():
            return
        self._season_looked_up = n.anime_id
        find = getattr(self.ctx.catalog, "next_season", None)
        if find is None:
            return

        def done(found, aid=n.anime_id):
            if aid != self.now.anime_id or self.closed:
                return
            self.next_season = found
            if found is not None:
                print(f"playback: next season after this one: {found.label} ({found.anime_id})", flush=True)
            if self._waiting_for_season:
                self._waiting_for_season = False
                self._advance()
            else:
                self._maybe_prefetch()          # near the end already: get it ready now

        def failed(_msg, aid=n.anime_id):
            if aid == self.now.anime_id and self._waiting_for_season:
                self._waiting_for_season = False
                self._osd("That was the last episode", 4000)

        self.ctx.runner.submit(find, n.anime_id, n.title, on_done=done, on_error=failed)

    def _maybe_prefetch(self) -> None:
        n = self.now
        if (self.next_job or self.next_info or not n.duration or n.position is None
                or n.duration - n.position > PREFETCH_REMAINING_S or not self.ctx.pref("autoplay", True)):
            return
        target = self._next_target()
        if target:
            self._prefetch(target)
        else:
            self._look_up_next_season()

    def _prefetch(self, target: _Target) -> None:
        self._target = target
        self.next_job = self.resolver.prepare(
            target.anime_id, target.title, target.episode,
            on_ready=lambda info, t=target: self._next_ready(t, info),
            on_fail=lambda msg, t=target: self._next_failed(t, msg),
        )

    def _next_ready(self, target: _Target, info: StreamInfo) -> None:
        if target != self._target or self.closed:
            return
        self.next_job, self.next_info = None, info
        if self.advance_when_ready:
            self.advance_when_ready = False
            self._play_next()

    def _next_failed(self, target: _Target, message: str) -> None:
        print(f"playback: couldn't get {target.label.lower()} ready: {message}", flush=True)
        self.next_job = None
        if self.advance_when_ready:
            self.advance_when_ready = False
            self._osd(f"Couldn't load {target.label.lower()}", 4000)
            self.notice.emit(f"Couldn't auto-play {target.label.lower()}: {message}", True)

    def _cancel_next(self) -> None:
        self.resolver.cancel(self.next_job)
        self.next_job, self.next_info, self.advance_when_ready = None, None, False
        self._target = None

    def _advance(self) -> None:
        if not self.ctx.pref("autoplay", True):
            return
        target = self._next_target()
        if target is None:
            if self.episodes is not None and self._season_looked_up != self.now.anime_id:
                self._waiting_for_season = True      # look for a next season, then come back here
                self._look_up_next_season()
                return
            if self.episodes is not None:
                self._osd("That was the last episode", 4000)
            return
        if target != self._target:
            self._cancel_next()
        self._target = target
        self._countdown_left = COUNTDOWN_S
        self._tick()
        self._countdown.start()
        if not self.next_info and not self.next_job:
            self._prefetch(target)

    @property
    def _next_episode(self) -> str | None:
        return self._target.episode if self._target else None

    def _tick(self) -> None:
        label = self._target.label if self._target else "Next episode"
        self.countdown.emit(label, self._countdown_left)
        if self._countdown_left <= 0:
            self._countdown.stop()
            if self.next_info:
                self._play_next()
            else:
                self.advance_when_ready = True
                self._osd(f"Loading {label}…", 30_000)
            return
        if not self.embedded:                     # (the built-in player shows its Up next card)
            self._osd(f"{label} starts in {self._countdown_left}…", 1100)
        self._countdown_left -= 1

    def _play_next(self) -> None:
        info, t = self.next_info, self._target
        if info is None or t is None:
            return
        self.next_info = None
        if t.anime_id != self.now.anime_id:
            self.next_season = None
            self.ctx.store.dequeue(t.anime_id)            # (it was from your queue: it's on now)
        self.load(info, t.anime_id, t.title, t.episode, None)
        self.ctx.store.record_progress(t.anime_id, t.episode, 0.0)
        self.episodeChanged.emit(t.anime_id, t.episode)


# -- Front door used by the pages -----------------------------------------------------------

class PlaybackController(QObject):
    busy = Signal(str, str, str)       # anime_id, episode, status text
    started = Signal(str, str, str)    # anime_id, episode, player kind
    failed = Signal(str, str, str)     # anime_id, episode, message
    progressSaved = Signal(str, str)   # anime_id, episode
    episodeChanged = Signal(str, str)  # anime_id, episode (auto-next)
    sessionEnded = Signal()
    notice = Signal(str, bool)         # message, is_error

    def __init__(self, ctx: AppContext, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self.resolver = StreamResolver(ctx, self)
        self.session: Session | None = None
        self._job: ResolveJob | None = None

    @property
    def active(self) -> tuple[str, str] | None:
        return (self._job.anime_id, self._job.episode) if self._job else None

    def restyle(self) -> None:
        """Your subtitle style and Sharper picture, applied to the episode that's playing now."""
        s = self.session
        if not (s and s.alive and not s.loading):
            return
        for prop, value in sub_style(self.ctx, s.now.anime_id):
            s.ipc.command("set_property", prop, value)
        s.ipc.command("set_property", "glsl-shaders", sharper.shaders_value(bool(self.ctx.pref("sharper"))))

    @property
    def now_playing(self) -> tuple[str, str] | None:
        if self.session and self.session.alive:
            return self.session.now.anime_id, self.session.now.episode
        return None

    def play(self, anime_id: str, title: str, episode: str, player: str | None = None,
             start: float | None = None) -> None:
        """player: this time only, in this player ("iina", "mpv"), instead of the setting.
        start: from this second (a Moment), instead of where you left off."""
        self.cancel()
        self._start_at = start
        if player and self.session is not None and self.session.alive and self.session.kind != player:
            self.session.close()                 # e.g. the built-in player hands the episode to IINA
        self._player_once = player
        job = self.resolver.prepare(
            anime_id, title, episode,
            on_ready=lambda info: self._start(job, info),
            on_fail=lambda msg: self._fail(job, msg),
            on_status=lambda text: self.busy.emit(anime_id, episode, text),
        )
        self._job = job

    def cancel(self) -> None:
        if self._job:
            self.resolver.cancel(self._job)
        self._job = None

    def warm(self, anime_id: str, title: str, episode: str) -> None:
        """Find this episode's stream before Play is pressed (3.0): the show page's Resume
        episode, an episode under the cursor. Quiet; nothing happens if it fails."""
        if self._job is None:                 # (a Play is already being looked up: let it have the line)
            self.resolver.warm(anime_id, title, episode)

    def resume_position(self, anime_id: str, episode: str) -> float | None:
        return resume_point(self.ctx.store.get_progress(anime_id, episode))

    def _start(self, job: ResolveJob, info: StreamInfo) -> None:
        if job is not self._job:
            return
        self._job = None
        start = getattr(self, "_start_at", None)
        self._start_at = None
        if start is None:
            start = self.resume_position(job.anime_id, job.episode)
        if self.session and self.session.alive:
            self.session.load(info, job.anime_id, job.title, job.episode, start)
            kind = self.session.kind
        else:
            try:
                kind = self.ctx.player.launch(
                    info, media_title(job.title, job.episode), start=start,
                    preferred=getattr(self, "_player_once", None) or str(self.ctx.pref("player", "auto")),
                )
            except Exception as exc:  # noqa: BLE001
                self.failed.emit(job.anime_id, job.episode, str(exc))
                return
            self._new_session(kind, job)
        if not self.ctx.store.get_progress(job.anime_id, job.episode):
            self.ctx.store.record_progress(job.anime_id, job.episode, 0.0)
        self.started.emit(job.anime_id, job.episode, kind)
        wanted = getattr(self, "_player_once", None) or str(self.ctx.pref("player", "auto"))
        self._player_once = None
        if wanted == "anigui" and kind != wanted:
            self.notice.emit(f"The built-in player isn't available here, so this opened in {PLAYER_NAMES[kind]}.",
                             False)
        elif wanted in PLAYER_NAMES and kind != wanted:
            self.notice.emit(f"{PLAYER_NAMES[wanted]} isn't installed, so this opened in {PLAYER_NAMES[kind]}. "
                             f"Open Setup to install {PLAYER_NAMES[wanted]}." if wanted == "iina" else
                             f"{PLAYER_NAMES[wanted]} isn't installed, so this opened in {PLAYER_NAMES[kind]}.", False)
        elif job.fell_back_to_sub:
            self.notice.emit(f"Episode {job.episode} has no dub yet, so it's playing subbed.", False)
        elif start:
            mins, secs = divmod(int(start), 60)
            self.notice.emit(f"Resuming episode {job.episode} at {mins}:{secs:02d}", False)

    def _new_session(self, kind: str, job: ResolveJob) -> None:
        if self.session:
            self.session.close()
            self.session.deleteLater()
        s = Session(self.ctx, self.resolver, kind, self.ctx.player.ipc_path,
                    job.anime_id, job.title, job.episode, self)
        s.saved.connect(self.progressSaved)
        s.episodeChanged.connect(self.episodeChanged)
        s.notice.connect(self.notice)
        s.ended.connect(self.sessionEnded)
        s.untracked.connect(lambda k=kind: self._untracked(k))
        self.session = s

    def _untracked(self, kind: str) -> None:
        if kind == "iina":
            self.notice.emit("Playing without progress tracking: IINA didn't open mpv's control channel. "
                             "Quit IINA and try again, or choose mpv in Settings → Playback.", True)
        else:
            self.notice.emit("Playing without progress tracking: couldn't connect to the player.", True)

    def _fail(self, job: ResolveJob, message: str) -> None:
        if job is self._job:
            self._job = None
            self.failed.emit(job.anime_id, job.episode, message)

    def shutdown(self) -> None:
        self.cancel()
        if self.session:
            self.session.save()
