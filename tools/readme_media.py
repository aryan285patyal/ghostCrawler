"""Make the pictures in the README from GhostCrawler's own code. Windows only, for its fonts.

    uv run --extra gui python tools/readme_media.py            # all of them
    uv run --extra gui python tools/readme_media.py hero gui   # only some

Nothing here touches the real mouse, keyboard or screen. Paths come from `plan_path`, the window
is the real GUI with a fake mouse and keyboard, and the Bench is a replay of a recorded run.
"""

import json
import os
import sys
import tempfile
import time
from pathlib import Path

from PIL import Image, ImageColor, ImageDraw, ImageFont

from ghostcrawler import (
    Action,
    ClickAction,
    FakeKeyboardBackend,
    FakeMouseBackend,
    FakeScreen,
    MouseSettings,
    MoveAction,
    Point,
    TypeAction,
    perform_all,
)
from ghostcrawler.path import plan_path

ASSETS = Path(__file__).parent.parent / "docs" / "assets"
GROUND, PANEL, LINE = "#0f1524", "#182036", "#2a3553"
INK, SOFT, TRAIL, GREEN, RED = "#eef2ff", "#93a0c2", "#8ea8ff", "#5fd49a", "#ff7b86"
FRAME_MS = 40


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(f"C:/Windows/Fonts/{'segoeuib' if bold else 'segoeui'}.ttf", size)


def save_gif(name: str, frames: list[Image.Image], times_ms: list[int]) -> None:
    """All frames share one set of colours, so that nothing flickers."""
    some = [*frames[:: max(1, len(frames) // 6)], frames[-1]]
    width, height = frames[0].size
    sheet = Image.new("RGB", (width, height * len(some)))
    for number, each in enumerate(some):
        sheet.paste(each, (0, height * number))
    common = sheet.quantize(240, dither=Image.Dither.NONE)
    # Small spots of colour would otherwise be averaged away.
    colours = (common.getpalette() or [])[: 240 * 3]
    colours += [0] * (240 * 3 - len(colours))
    for colour in ("#c62828", "#18794e", "#1f5fd0", "#b9cbef", TRAIL, GREEN):
        colours += ImageColor.getrgb(colour)[:3]
    palette = Image.new("P", (1, 1))  # A new one: the other still matches its old colours.
    palette.putpalette(colours)
    flat = [each.quantize(palette=palette, dither=Image.Dither.NONE) for each in frames]
    flat[0].save(
        ASSETS / name, save_all=True, append_images=flat[1:], duration=times_ms, loop=0, optimize=True
    )


def pointer(draw: ImageDraw.ImageDraw, x: float, y: float, size: float) -> None:
    shape = [(0, 0), (0, 17), (4, 13.5), (6.7, 19.5), (9.4, 18.3), (6.8, 12.4), (12, 12)]
    points = [(x + a * size, y + b * size) for a, b in shape]
    draw.polygon(points, fill="white")
    draw.line([*points, points[0], points[1]], fill="#0b0f1a", width=round(1.4 * size), joint="curve")


def hero() -> None:
    """The banner: a ghost that follows a real planned Move, at its real speed."""
    start, target = Point(640, 296), Point(1172, 128)
    settings = MouseSettings(curve_std=0.12, jitter_std_px=3)
    path = plan_path(start, target, settings, seed=5)
    points = [path(step / 60) for step in range(61)]
    line = "M" + " L".join(f"{p.x} {p.y}" for p in points)
    moves = ";".join(f"{p.x} {p.y}" for p in points)
    # Arrives after 45% of the loop, then rests on the button.
    times = ";".join(f"{0.05 + 0.4 * step / 60:.4f}" for step in range(61))
    marks = "".join(f'<circle cx="{p.x}" cy="{p.y}" r="2.6"/>' for p in points[::3])
    loop = 'dur="5s" repeatCount="indefinite"'
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 400" role="img" aria-label="GhostCrawler">
<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop stop-color="#0d1220"/><stop offset="1" stop-color="#1c2647"/></linearGradient></defs>
<rect width="1280" height="400" rx="20" fill="url(#g)"/>
<g font-family="'Segoe UI',system-ui,-apple-system,Helvetica,Arial,sans-serif">
<text x="72" y="172" font-size="76" font-weight="700" fill="{INK}" letter-spacing="-1.5">GhostCrawler</text>
<text x="76" y="226" font-size="26" fill="{SOFT}">An AI that will use your Windows PC</text>
<text x="76" y="260" font-size="26" fill="{SOFT}">the way you do: by looking and clicking.</text>
<rect x="1040" y="88" width="156" height="62" rx="12" fill="{PANEL}" stroke="{TRAIL}" stroke-width="2">
<animate attributeName="fill" values="{PANEL};{PANEL};#4a66d8;{PANEL};{PANEL}" keyTimes="0;0.47;0.5;0.58;1" {loop}/></rect>
<text x="1118" y="127" font-size="22" font-weight="600" text-anchor="middle" fill="{INK}">Search</text>
</g>
<path d="{line}" fill="none" stroke="{TRAIL}" stroke-width="2.5" stroke-linejoin="round" opacity=".75"/>
<g fill="{TRAIL}">{marks}</g>
<circle cx="{target.x}" cy="{target.y}" r="0" fill="none" stroke="{INK}" stroke-width="2.5">
<animate attributeName="r" values="0;0;34;34" keyTimes="0;0.47;0.6;1" {loop}/>
<animate attributeName="opacity" values="1;1;0;0" keyTimes="0;0.47;0.6;1" {loop}/></circle>
<g transform="translate({target.x} {target.y})">
<animateTransform attributeName="transform" type="translate" values="{start.x} {start.y};{moves};{target.x} {target.y}" keyTimes="0;{times};1" {loop}/>
<path d="M14 58V34a24 24 0 0 1 48 0v24l-8-7-8 7-8-7-8 7-8-7z" fill="{INK}" opacity=".95"/>
<circle cx="30" cy="35" r="3.6" fill="#0d1220"/><circle cx="46" cy="35" r="3.6" fill="#0d1220"/>
<path d="M0 0v22l5.2-4.6 3.4 7.8 3.6-1.6-3.4-7.6h7z" fill="#fff" stroke="#0d1220" stroke-width="1.5"/>
</g>
</svg>
"""
    (ASSETS / "hero.svg").write_text(svg, encoding="utf-8", newline="\n")


def moves() -> None:
    """The same Move four ways, in real time."""
    ways = [
        ("Straight, constant speed", "--curve 0 --jitter 0 --speed constant",
         MouseSettings(curve_std=0, jitter_std_px=0, speed="constant")),
        ("Speeds up and slows down", "--curve 0 --jitter 0",
         MouseSettings(curve_std=0, jitter_std_px=0)),
        ("With Curve and Jitter", "--curve 0.06 --jitter 4", MouseSettings(curve_std=0.06, jitter_std_px=4)),
        ("Tracing a Figure", "--figure circle --figure-size 70",
         MouseSettings(figure="circle", figure_size_px=70)),
    ]  # fmt: skip
    scale, lane, seconds, steps = 2, 130, 2.0, 50
    width, height = 1000 * scale, lane * len(ways) * scale
    ground = Image.new("RGB", (width, height), GROUND)
    draw = ImageDraw.Draw(ground)
    paths = []
    for number, (name, options, settings) in enumerate(ways):
        top = number * lane * scale
        if number:
            draw.line([(0, top), (width, top)], fill=LINE, width=scale)
        draw.text((28 * scale, top + 38 * scale), name, INK, font(19 * scale, True))
        draw.text((28 * scale, top + 68 * scale), options, SOFT, font(14 * scale))
        # Planned at double size, so that whole pixels still look smooth once made smaller.
        big = settings.model_copy(
            update={
                "jitter_std_px": settings.jitter_std_px * scale,
                "jitter_spacing_px": settings.jitter_spacing_px * scale,
                "figure_size_px": settings.figure_size_px * scale,
            }
        )
        middle = top + (95 if settings.figure == "circle" else 65) * scale
        start, target = Point(370 * scale, middle), Point(940 * scale, middle)
        # The first seed whose path stays well inside its own part of the picture.
        for seed in range(1000):
            plan = plan_path(start, target, big, seed=seed, figure_at=0.5)
            ys = [plan(part / 200).y for part in range(201)]
            if min(ys) > top + 12 * scale and max(ys) < top + (lane - 12) * scale:
                break
        else:
            raise ValueError(f"No path fits: {name}")
        paths.append(lambda when, plan=plan: (plan(when).x, plan(when).y))
        for end, colour in ((start, SOFT), (target, GREEN)):
            draw.circle((end.x, end.y), 6 * scale, outline=colour, width=2 * scale)
    frames = []
    for step in range(steps + 1):
        frame = ground.copy()
        draw = ImageDraw.Draw(frame)
        for path in paths:
            fine = [path(part / (steps * 6)) for part in range(step * 6 + 1)]
            if step:
                draw.line(fine, fill=TRAIL, width=2 * scale, joint="curve")
            for mark in range(0, step + 1, 2):
                draw.circle(path(mark / steps), 2.6 * scale, fill=INK)
        for path in paths:
            pointer(draw, *path(step / steps), 1.15 * scale)
        frames.append(frame.resize((width // scale, height // scale), Image.Resampling.LANCZOS))
    save_gif("moves.gif", frames, [500, *[round(seconds * 1000 / steps)] * (steps - 1), 1800])


def bench() -> None:
    """A replay of what the Bench page really recorded, in real time but for the pauses."""
    run = json.loads((ASSETS / "bench-run.json").read_text())
    width, height, side = run["width"], run["height"], 340
    stage = width - side
    sections = [
        ("Move A", 7, 12, 20, 18), ("Move B", 70, 68, 22, 20), ("Left click", 62, 14, 30, 20),
        ("Right click", 36, 44, 26, 18), ("Long click", 9, 74, 26, 16), ("Edge", 0, 42, 9, 16),
    ]  # fmt: skip
    boxes = {
        name: (x * stage / 100, y * height / 100, (x + w) * stage / 100, (y + h) * height / 100)
        for name, x, y, w, h in sections
    }
    tiny = (0.8 * stage, 0.5 * height, 0.8 * stage + 10, 0.5 * height + 10)
    scale = 2

    def frame(done: int, now: list[list[object]], at: tuple[float, float], down: bool) -> Image.Image:
        image = Image.new("RGB", (width * scale, height * scale), "#eef1f5")
        draw = ImageDraw.Draw(image)
        for name, box in boxes.items():
            pressed = down and box[0] <= at[0] <= box[2] and box[1] <= at[1] <= box[3]
            draw.rounded_rectangle(
                [v * scale for v in box], 8 * scale, "#1b2330" if pressed else "white", "#cfd6df", scale
            )
            middle = ((box[0] + box[2]) / 2 * scale, (box[1] + box[3]) / 2 * scale)
            draw.text(middle, name, "white" if pressed else "#1b2330", font(15 * scale, True), "mm")
        draw.rectangle([v * scale for v in tiny], "#1b2330")
        draw.text(((tiny[2] + 10) * scale, (tiny[1] - 6) * scale), "Tiny", "#5d6878", font(14 * scale))
        for number in range(min(done + 1, len(run["checks"]))):
            whole = number < done
            trail = run["checks"][number]["trail"] if whole else now
            line = [(x * scale, y * scale) for kind, x, y, _ in trail if kind == "move"]
            if len(line) > 1:
                draw.line(line, "#b9cbef" if whole else "#1f5fd0", (1 if whole else 2) * scale, "curve")
            for kind, x, y, _ in trail:
                if kind == "down":
                    draw.circle((x * scale, y * scale), 10 * scale, None, "#c62828", 2 * scale)
        left = stage * scale
        draw.rectangle([left, 0, width * scale, height * scale], "white", "#cfd6df", scale)
        draw.text((left + 16 * scale, 16 * scale), "GhostCrawler Bench", "#1b2330", font(18 * scale, True))
        passed = f"{done} of {len(run['checks'])} checks passed"
        draw.text((left + 16 * scale, 46 * scale), passed, "#5d6878", font(15 * scale))
        for number, check in enumerate(run["checks"]):
            top = (88 + number * 58) * scale
            draw.line([(left + 16 * scale, top), ((width - 16) * scale, top)], "#cfd6df", scale)
            running = number == done
            if running:
                draw.rectangle([left + scale, top + scale, width * scale, top + 57 * scale], "#eef1f5")
            draw.text((left + 20 * scale, top + 8 * scale), check["name"], "#1b2330", font(15 * scale, True))
            draw.text((left + 20 * scale, top + 30 * scale), check["asks"], "#5d6878", font(13 * scale))
            if number < done:
                assert check["status"] == "pass"
                draw.text(((width - 20) * scale, top + 8 * scale), "Pass", "#18794e", font(15 * scale, True), "ra")
        pointer(draw, at[0] * scale, at[1] * scale, 1.2 * scale)
        return image.resize((1000, round(height * 1000 / width)), Image.Resampling.LANCZOS)

    frames, times = [], []
    at, down = (stage / 2, height / 2), False
    for number, check in enumerate(run["checks"]):
        trail = check["trail"]
        for step in range(trail[-1][3] // FRAME_MS + 2 if trail else 1):
            now = [event for event in trail if event[3] <= step * FRAME_MS]
            if now:
                at = (now[-1][1], now[-1][2])
                down = [k for k, *_ in now if k != "move"][-1:] == ["down"]
            frames.append(frame(number, now, at, down))
            times.append(FRAME_MS)
        times[-1] = 360
    frames.append(frame(len(run["checks"]), [], at, False))
    times.append(3000)
    save_gif("bench.gif", frames, times)


class SlowMouse(FakeMouseBackend):
    """Touches nothing, but takes as long as the real one, so that the times shown are true."""

    def wait(self, seconds: float, check) -> None:  # type: ignore[no-untyped-def]
        super().wait(seconds, check)
        time.sleep(max(seconds, 0))


def gui() -> None:
    """The real window, never shown on the screen: a list is built and run, then the Settings."""
    os.environ["APPDATA"] = tempfile.mkdtemp()  # The defaults, not what this user has saved.
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication, QLineEdit, QListWidget, QPlainTextEdit, QTreeWidget, QWidget

    from ghostcrawler.gui import window as window_module
    from ghostcrawler.gui.shared import FakeRunner, RunEnd

    app = QApplication([])
    app.styleHints().setColorScheme(Qt.ColorScheme.Light)
    runners: list[FakeRunner] = []

    def fake_runner(mouse, keyboard, guard, control):  # type: ignore[no-untyped-def]
        runners.append(FakeRunner(guard))
        return runners[0]

    window_module.ActionRunner = fake_runner  # type: ignore[assignment, misc]
    mouse, keyboard = SlowMouse(), FakeKeyboardBackend()
    screen = FakeScreen(Image.new("RGB", (1920, 1080), "#dfe5f2"))
    window = window_module.build_window(mouse, keyboard, screen)
    window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    window.resize(1000, 620)
    window.show()
    frames: list[Image.Image] = []
    times: list[int] = []

    def grab() -> Image.Image:
        for _ in range(30):
            app.processEvents()
        file = Path(tempfile.gettempdir()) / f"ghostcrawler-{os.getpid()}.png"
        window.grab().save(str(file))
        with Image.open(file) as picture:
            # The same size whatever the display scaling of this PC.
            size = (1500, round(1500 * picture.height / picture.width))
            picture = picture.convert("RGB").resize(size, Image.Resampling.LANCZOS)
        file.unlink()
        return _in_frame(picture)

    def shoot(wait_ms: int) -> None:
        frames.append(grab())
        times.append(wait_ms)

    def field(kind: type[QWidget], name: str) -> QWidget:
        [found] = [w for w in window.findChildren(kind) if w.isVisible() and w.accessibleName() == name]
        return found

    actions_view = window._views[0]
    shoot(900)
    actions_view._add("click")
    shoot(500)
    for name, value in (("X", "800"), ("Y", "400")):
        field(QLineEdit, name).setText(value)
        field(QLineEdit, name).textEdited.emit(value)
        shoot(400)
    actions_view._add("type")
    shoot(500)
    text = field(QPlainTextEdit, "Text")
    for length in (3, 6, 9, 12):
        text.setPlainText("Hello, world"[:length])
        shoot(180)
    actions_view._add("move")
    for name, value in (("X", "1200"), ("Y", "300")):
        field(QLineEdit, name).setText(value)
        field(QLineEdit, name).textEdited.emit(value)
        shoot(400)
    shoot(600)
    actions_view._run_all()
    [runner] = runners
    [(asked, _)] = runner.runs
    assert [type(each) for each in asked] == [ClickAction, TypeAction, MoveAction]
    shoot(500)
    given: list[Action] = asked
    for number, result in enumerate(perform_all(given, mouse=mouse, keyboard=keyboard), start=1):
        assert result.ok, result.error
        runner.result.emit(number, result)
        shoot(600)
    runner.end(RunEnd("finished"))
    field(QTreeWidget, "List of Actions").setFocus()
    shoot(2600)
    frames[-1].save(ASSETS / "gui-actions.png", optimize=True)
    small = (1000, round(1000 * frames[0].height / frames[0].width))
    save_gif("gui.gif", [each.resize(small, Image.Resampling.LANCZOS) for each in frames], times)

    sidebar = window.findChild(QListWidget, "sidebar")
    assert sidebar
    sidebar.setCurrentRow(1)
    grab().save(ASSETS / "gui-settings.png", optimize=True)


def vision() -> None:
    """What the local model really answered about gui-actions.png, asked once each.

    The answers belong to that exact picture. If the GUI changes, ask again with
    `ghostcrawler model ask` and correct vision-answers.json, misses included.
    """
    asked = json.loads((ASSETS / "vision-answers.json").read_text(encoding="utf-8"))
    with Image.open(ASSETS / "gui-actions.png") as picture:
        image = picture.convert("RGB")
    draw = ImageDraw.Draw(image)
    for answer in asked["answers"]:
        # The model answers on a scale of 0 to 1000 across the image.
        x, y = answer["x"] / 1000 * image.width, answer["y"] / 1000 * image.height
        colour = "#18794e" if answer["hit"] else "#c62828"
        words = f"{'Hit' if answer['hit'] else 'Miss'}: \u201c{answer['description']}\u201d"
        wide = draw.textlength(words, font(21, True)) + 28
        left = min(max(x - 30, 60), image.width - wide - 14)
        top = 290 if y < image.height / 2 else y - 118
        draw.line([(x, y + (15 if top > y else -15)), (x, top + 20)], colour, 4)
        draw.rounded_rectangle([left, top, left + wide, top + 42], 9, colour)
        draw.text((left + 14, top + 20), words, "white", font(21, True), "lm")
        draw.circle((x, y), 15, None, colour, 4)
        draw.circle((x, y), 3, colour)
    image.save(ASSETS / "vision.png", optimize=True)


def _in_frame(picture: Image.Image) -> Image.Image:
    """With a plain title bar, because Qt gives only what is inside the window."""
    bar = 48
    whole = Image.new("RGB", (picture.width + 2, picture.height + bar + 2), "#c3cad8")
    whole.paste("#e9edf6", (1, 1, picture.width + 1, bar + 1))
    whole.paste(picture, (1, bar + 1))
    draw = ImageDraw.Draw(whole)
    draw.text((20, bar / 2 + 1), "GhostCrawler", "#1b2330", font(19), "lm")
    x, y = whole.width - 34, bar // 2 + 1
    draw.line([(x - 7, y - 7), (x + 7, y + 7)], "#1b2330", 2)
    draw.line([(x - 7, y + 7), (x + 7, y - 7)], "#1b2330", 2)
    draw.rectangle([x - 75, y - 7, x - 61, y + 7], outline="#1b2330", width=2)
    draw.line([(x - 143, y), (x - 129, y)], "#1b2330", 2)
    return whole


if __name__ == "__main__":
    makers = {"hero": hero, "moves": moves, "bench": bench, "gui": gui, "vision": vision}
    for name in sys.argv[1:] or makers:
        makers[name]()
