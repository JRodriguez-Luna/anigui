"""The 3.0 player beside its design: renders ui/qml/Player.qml at 1280×800 in the design's
sample state (no video) and writes, next to design/3.0/screens/Player.png:

    out/player.png              our player (2x, like the design's PNG)
    out/player-vs-design.png    ours | design, side by side
    out/player-diff.png         where they differ (black = the same)

    .venv/bin/python tools/qml_player_preview.py [out folder, default ./qml-preview]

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


def render(out: Path) -> QImage:
    from ui import quick_player
    quick_player.use_opengl()
    view = quick_player.QuickPlayer(None, "", [])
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
    QTimer.singleShot(800, grab)
    QApplication.instance().exec()
    img = shot[0]
    img.save(str(out / "player.png"))
    view.close()
    return img


def compare(ours: QImage, out: Path) -> int:
    design = QImage(str(DESIGN)).convertToFormat(QImage.Format.Format_RGB32)
    ours = ours.convertToFormat(QImage.Format.Format_RGB32).scaled(
        design.size(), Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
    side = QImage(design.width() * 2 + 40, design.height(), QImage.Format.Format_RGB32)
    side.fill(QColor("#FFFFFF"))
    p = QPainter(side)
    p.drawImage(0, 0, ours)
    p.drawImage(design.width() + 40, 0, design)
    p.end()
    side.save(str(out / "player-vs-design.png"))
    diff = QImage(design)
    p = QPainter(diff)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Difference)
    p.drawImage(0, 0, ours)
    p.end()
    diff.save(str(out / "player-diff.png"))
    differ = 0
    for y in range(0, diff.height(), 2):
        for x in range(0, diff.width(), 2):
            c = diff.pixelColor(x, y)
            if c.red() + c.green() + c.blue() > 60:
                differ += 1
    return differ * 4


def main() -> int:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("qml-preview")
    out.mkdir(parents=True, exist_ok=True)
    QApplication(sys.argv)
    ours = render(out)
    differ = compare(ours, out)
    total = ours.width() * ours.height()
    print(f"ours {ours.width()}×{ours.height()} (dpr {ours.devicePixelRatio()}); "
          f"pixels that differ: {differ} of {total} ({100 * differ / total:.2f} %)")
    print(f"wrote {out}/player.png, player-vs-design.png, player-diff.png")
    return 0


if __name__ == "__main__":
    sys.exit(main())
