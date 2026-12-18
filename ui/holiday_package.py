"""Holiday packages (3.0): a holiday's look is a folder of pictures and a manifest, not drawing code.

    ui/qml/AniGUI/holidays/<name>/manifest.json, its pictures, and a NOTE about where they're from

core.holiday.RULES says when each one is on. This module reads a folder's manifest once and checks
it at the boundary (only known colour tokens, pictures that exist inside the folder, effects with
the numbers they need), so the rest of the app trusts a HolidayPackage. The colour tokens are the
3.0 source of the accent: Home, the top bar and the show page all take theirs from the package
that's on. No Qt here.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import Mapping

from core import holiday

FOLDER = Path(__file__).resolve().parent / "qml" / "AniGUI" / "holidays"

# Theme.qml's tokens a package may swap, with their values when none is on. The accent itself
# is your accent (Make it yours) when no package is on, so it isn't fixed here.
TOKENS = MappingProxyType({
    "textOnAccent": "#1A0E07",
    "holidayChipFill": "#243FA66B",      # the countdown button (Main-Christmas.html), #AARRGGBB
    "holidayChipLine": "#663FA66B",
    "holidayChipText": "#BFE6CF",
})
ACCENT = "accent"
_COLOR = re.compile(r"#(?:[0-9A-Fa-f]{6}|[0-9A-Fa-f]{8})")


class PackageError(ValueError):
    """A manifest that can't be used (the message says what's wrong)."""


@dataclass(frozen=True)
class Twinkle:
    """An opacity fade on a picture over the lights: from `low` to `high` and back, `ms` each way."""
    picture: Path
    low: float
    high: float
    ms: int


@dataclass(frozen=True)
class Lights:
    """A picture along the top of the page, repeated across its width."""
    picture: Path
    height: int
    twinkle: Twinkle | None


@dataclass(frozen=True)
class Snow:
    """Snow over Home's hero, made with Qt Quick Particles; `still` is the picture shown instead
    with Reduce motion on."""
    flake: Path
    still: Path
    per_second: int
    life_ms: int
    size_min: int
    size_max: int


@dataclass(frozen=True)
class HolidayPackage:
    name: str                       # its folder
    label: str                      # "Christmas"
    kicker: str                     # over Home's hero while it's on ("Holiday pick")
    shelf: str                      # the row of its shows on Home ("Christmas anime ❄")
    tokens: Mapping[str, str] = field(default_factory=dict)    # only keys from TOKENS, plus ACCENT
    lights: Lights | None = None
    snow: Snow | None = None


def parse(folder: Path) -> HolidayPackage:
    """The package in `folder`, checked. Raises PackageError."""
    try:
        data = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise PackageError(f"{folder.name}: no readable manifest.json ({exc})") from exc
    if not isinstance(data, dict):
        raise PackageError(f"{folder.name}: manifest.json isn't an object")
    root = folder.resolve()

    def text(obj: dict, key: str) -> str:
        value = obj.get(key)
        if not isinstance(value, str) or not value.strip():
            raise PackageError(f"{folder.name}: {key} must be some text")
        return value

    def number(obj: dict, key: str, low: float, high: float, kind=int):
        value = obj.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high \
                or (kind is int and value != int(value)):
            raise PackageError(f"{folder.name}: {key} must be a number from {low} to {high}")
        return kind(value)

    def picture(obj: dict, key: str) -> Path:
        path = (root / text(obj, key)).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            raise PackageError(f"{folder.name}: {key} must be a picture in the package's folder")
        return path

    def section(key: str) -> dict | None:
        value = data.get(key)
        if value is not None and not isinstance(value, dict):
            raise PackageError(f"{folder.name}: {key} must be an object")
        return value

    tokens = data.get("tokens", {})
    if not isinstance(tokens, dict):
        raise PackageError(f"{folder.name}: tokens must be an object")
    for key, value in tokens.items():
        if key != ACCENT and key not in TOKENS:
            raise PackageError(f"{folder.name}: {key} isn't a token a holiday can change")
        if not isinstance(value, str) or not _COLOR.fullmatch(value):
            raise PackageError(f"{folder.name}: {key} must be a colour like #CC343C")

    lights = snow = None
    if (top := section("lights")) is not None:
        glow = top.get("twinkle")
        if glow is not None and not isinstance(glow, dict):
            raise PackageError(f"{folder.name}: twinkle must be an object")
        lights = Lights(picture(top, "picture"), number(top, "height", 1, 200),
                        Twinkle(picture(glow, "picture"), number(glow, "low", 0, 1, float),
                                number(glow, "high", 0, 1, float), number(glow, "ms", 100, 20_000))
                        if glow is not None else None)
    if (fall := section("snow")) is not None:
        snow = Snow(picture(fall, "flake"), picture(fall, "still"), number(fall, "per_second", 1, 200),
                    number(fall, "life_ms", 500, 60_000), number(fall, "size_min", 1, 64),
                    number(fall, "size_max", 1, 64))
        if snow.size_min > snow.size_max:
            raise PackageError(f"{folder.name}: size_min is bigger than size_max")
    return HolidayPackage(folder.name, text(data, "label"), text(data, "kicker"), text(data, "shelf"),
                          MappingProxyType(dict(tokens)), lights, snow)


_loaded: dict[str, HolidayPackage | None] = {}


def package(name: str) -> HolidayPackage | None:
    """The package in FOLDER/<name> (read once), or None when it's missing or broken."""
    if name not in _loaded:
        try:
            _loaded[name] = parse(FOLDER / name)
        except PackageError as exc:
            print(f"holiday package: {exc}", flush=True)
            _loaded[name] = None
    return _loaded[name]


def active(mode: str, today=None) -> HolidayPackage | None:
    """The package that's on for this holiday_theme setting and day, or None (nothing loads)."""
    rule = holiday.active_rule(mode, today)
    return package(rule.name) if rule is not None else None


def theme_tokens(pkg: HolidayPackage | None, accent: str) -> dict[str, str]:
    """Every token Theme.qml takes from Python: the package's where it has one, else the usual
    (`accent`: yours)."""
    return {ACCENT: accent, **TOKENS, **(pkg.tokens if pkg is not None else {})}


def for_qml(pkg: HolidayPackage | None) -> dict:
    """What the decorations in QML read: file URLs and numbers; {} when no package is on."""
    if pkg is None:
        return {}
    out: dict = {"name": pkg.name}
    if pkg.lights is not None:
        out["lights"] = {"picture": pkg.lights.picture.as_uri(), "height": pkg.lights.height}
        if (t := pkg.lights.twinkle) is not None:
            out["lights"]["twinkle"] = {"picture": t.picture.as_uri(), "low": t.low, "high": t.high, "ms": t.ms}
    if (s := pkg.snow) is not None:
        out["snow"] = {"flake": s.flake.as_uri(), "still": s.still.as_uri(), "perSecond": s.per_second,
                       "lifeMs": s.life_ms, "sizeMin": s.size_min, "sizeMax": s.size_max}
    return out
