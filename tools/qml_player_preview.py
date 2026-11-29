"""The 3.0 player beside its design: renders ui/qml/Player.qml at 1280×800 in the design's
sample state (no video) and writes, next to design/3.0/screens/Player.png:

    out/player.png              our player (2x, like the design's PNG)
    out/player-vs-design.png    ours | design, side by side
    out/player-diff.png         where they differ (black = the same)
    out/states.png              the states the design doesn't draw: paused, Up next, a message,
                                the mini-player and the floating window

    out/player-video.png        the same with a video file playing under it (--clip), beside the
                                design in player-video-vs-design.png

    .venv/bin/python tools/qml_player_preview.py [out folder, default ./qml-preview] [--clip video.mp4]

Run it on a Mac with a Retina screen (the window shows for a moment). It prints how many
pixels differ by more than a little, the number to bring down while matching the design.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QTimer, Qt  # noqa: E402
from PySide6.QtGui import QColor, QImage, QPainter  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

DESIGN = ROOT / "design" / "3.0" / "screens" / "Player.png"
SAMPLE = {"title": "Show title · Episode 6", "position": 748.0, "duration": 1440.0, "buffered": 1036.8,
          "skip_label": "intro"}


def render(out: Path, clip: Path | None = None, name: str = "player.png") -> QImage:
    from ui import quick_player
    quick_player.use_opengl()
    if clip is None:
        view = quick_player.QuickPlayer(None, "", [])
    else:                                    # muted, from a minute in; the controls keep the sample state
        view = quick_player.QuickPlayer({"vo": "libmpv", "hwdec": "auto-safe", "mute": "yes", "start": "60",
                                         "osd-level": "0", "input-default-bindings": "no"}, str(clip), [])
    view.resize(1280, 800)
    view.title = SAMPLE["title"]
    view.position, view.duration = SAMPLE["position"], SAMPLE["duration"]
    view.set_buffered(SAMPLE["buffered"])
    view.skip_label = SAMPLE["skip_label"]
    view.show()
    shot: list[QImage] = []

    def grab():
        shot.append(view.grabFramebuffer())
        QApplication.instance().quit()
    QTimer.singleShot(800 if clip is None else 2500, grab)
    QApplication.instance().exec()
    img = shot[0]
    img.save(str(out / name))
    view.close_engine()
    view.close()
    return img


STATES = [
    ("paused", (1280, 800), {"mode": "theater", "paused": True}),
    ("up next", (1280, 800), {"mode": "theater", "countdown": ("Episode 7", 8), "next_title": "Episode 7 · A new journey"}),
    ("message", (1280, 800), {"mode": "theater", "message": "That's the last episode"}),
    ("mini-player", (336, 189), {"mode": "mini"}),
    ("floating window", (480, 270), {"mode": "pop"}),
]


def render_states(out: Path) -> None:
    from ui import quick_player
    shots = []
    for name, (w, h), state in STATES:
        view = quick_player.QuickPlayer(None, "", [])
        view.resize(w, h)
        view.title = SAMPLE["title"]
        view.position, view.duration = SAMPLE["position"], SAMPLE["duration"]
        view.set_buffered(SAMPLE["buffered"])
        view.mode = state["mode"]
        view.set_paused(state.get("paused", False))
        if "countdown" in state:
            view.next_title = state["next_title"]
            view.set_countdown(*state["countdown"])
        if "message" in state:
            view.show_message(state["message"], 60_000)
        view.show()
        got: list[QImage] = []

        def grab(v=view):
            got.append(v.grabFramebuffer())
            QApplication.instance().quit()
        QTimer.singleShot(600, grab)
        QApplication.instance().exec()
        shots.append((name, got[0]))
        view.close()
    gap, label_h = 40, 60
    width = max(img.width() for _n, img in shots[:3]) * 3 + gap * 2
    row2 = sum(img.width() for _n, img in shots[3:]) + gap
    height = shots[0][1].height() + label_h * 2 + max(img.height() for _n, img in shots[3:]) + gap
    sheet = QImage(max(width, row2), height, QImage.Format.Format_RGB32)
    sheet.fill(QColor("#FFFFFF"))
    p = QPainter(sheet)
    font = p.font()
    font.setPixelSize(32)
    p.setFont(font)
    x, y = 0, 0
    for i, (name, img) in enumerate(shots):
        if i == 3:
            x, y = 0, shots[0][1].height() + label_h + gap
        p.setPen(QColor("#333333"))
        p.drawText(x, y + 40, name)
        p.drawImage(x, y + label_h, img)
        x += img.width() + gap
    p.end()
    sheet.save(str(out / "states.png"))


def compare(ours: QImage, out: Path, side_name: str = "player-vs-design.png") -> int:
    design = QImage(str(DESIGN)).convertToFormat(QImage.Format.Format_RGB32)
    ours = ours.convertToFormat(QImage.Format.Format_RGB32).scaled(
        design.size(), Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
    side = QImage(design.width() * 2 + 40, design.height(), QImage.Format.Format_RGB32)
    side.fill(QColor("#FFFFFF"))
    p = QPainter(side)
    p.drawImage(0, 0, ours)
    p.drawImage(design.width() + 40, 0, design)
    p.end()
    side.save(str(out / side_name))
    diff = QImage(design)
    p = QPainter(diff)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Difference)
    p.drawImage(0, 0, ours)
    p.end()
    diff.save(str(out / side_name.replace("vs-design", "diff")))
    differ = 0
    for y in range(0, diff.height(), 2):
        for x in range(0, diff.width(), 2):
            c = diff.pixelColor(x, y)
            if c.red() + c.green() + c.blue() > 60:
                differ += 1
    return differ * 4


def main() -> int:
    args = sys.argv[1:]
    clip = None
    if "--clip" in args:
        i = args.index("--clip")
        clip = Path(args[i + 1]).resolve()
        del args[i:i + 2]
    out = Path(args[0]) if args else Path("qml-preview")
    out.mkdir(parents=True, exist_ok=True)
    QApplication(sys.argv)
    ours = render(out)
    differ = compare(ours, out)
    total = ours.width() * ours.height()
    print(f"ours {ours.width()}×{ours.height()} (dpr {ours.devicePixelRatio()}); "
          f"pixels that differ: {differ} of {total} ({100 * differ / total:.2f} %)")
    render_states(out)
    print(f"wrote {out}/player.png, player-vs-design.png, player-diff.png, states.png")
    if clip is not None:
        compare(render(out, clip, "player-video.png"), out, "player-video-vs-design.png")
        print(f"wrote {out}/player-video.png, player-video-vs-design.png")
    return 0


if __name__ == "__main__":
    sys.exit(main())
