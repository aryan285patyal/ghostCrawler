"""PROTOTYPE, throw away: does zooming in, or asking in the model's own format, find buttons better?

Run on Windows, with Ollama running qwen3.5:9b:  uv run python tests/prototype_zoom.py

It shows the three test buttons from test_real_model.py on each monitor, then asks in three ways:
  full  the whole screenshot, the image before the question, answer as [x, y] from 0 to 1000
  half  the same at half the size
  zoom  the half answer, then a full-size close-up around it, a third of the monitor wide
"""

import base64
import io
import json
import time
import tkinter
import urllib.request

from PIL import Image

from ghostcrawler import Area, Point, capture
from ghostcrawler.reply import positions_in
from ghostcrawler.screen import real_screen
from test_real_model import BUTTONS, MISSING, _show_buttons

MODEL = "qwen3.5:9b"
PROMPT = (
    "Output the center point of {description} as [x, y], with both numbers from 0 to 1000 "
    "across the image. If it is not in the image, reply only: not found"
)


def ask(image: Image.Image, description: str) -> tuple[tuple[float, float] | None, str, float]:
    """The model's position in 0 to 1000, what it said, and the seconds it took."""
    png = io.BytesIO()
    image.save(png, "PNG")
    picture = "data:image/png;base64," + base64.b64encode(png.getvalue()).decode()
    body = {
        "model": MODEL,
        "temperature": 0,
        "reasoning_effort": "none",
        "messages": [
            {
                "role": "user",
                # The image first, so that later questions about it start the same way.
                "content": [
                    {"type": "image_url", "image_url": {"url": picture}},
                    {"type": "text", "text": PROMPT.format(description=description)},
                ],
            }
        ],
    }
    request = urllib.request.Request(
        "http://localhost:11434/v1/chat/completions",
        json.dumps(body).encode(),
        {"Content-Type": "application/json"},
    )
    began = time.perf_counter()
    with urllib.request.urlopen(request, timeout=300) as response:
        reply = json.load(response)["choices"][0]["message"]["content"] or ""
    took = time.perf_counter() - began
    found = positions_in(reply)
    return (found[0] if len(found) == 1 else None), reply.strip(), took


def on_desktop(answer: tuple[float, float], covers: Area) -> Point:
    return Point(
        covers.left + round(answer[0] / 1000 * covers.width),
        covers.top + round(answer[1] / 1000 * covers.height),
    )


def verdict(name: str, point: Point | None, places: dict[str, Area]) -> str:
    if name == MISSING:
        return "right, not there" if point is None else "WRONG, it is not there"
    if point is None:
        return "MISSED, said nothing usable"
    if point in places[name]:
        return "on the button"
    box = places[name]
    dx = point.x - min(max(point.x, box.left), box.right - 1)
    dy = point.y - min(max(point.y, box.top), box.bottom - 1)
    return f"MISSED by ({dx:+}, {dy:+}) px"


def main() -> None:
    monitors = len(real_screen().monitors())  # First, so that this process uses physical pixels.
    tk = tkinter.Tk()
    tk.overrideredirect(True)
    tk.attributes("-topmost", True)
    tk.configure(background="#f3f3f3")
    totals: dict[str, list[float]] = {"full": [], "half": [], "zoom": []}
    hits: dict[str, int] = {"full": 0, "half": 0, "zoom": 0}
    try:
        for number in range(1, monitors + 1):
            area = capture(number).area
            places = _show_buttons(tk, area)
            image = capture(number).image
            half = image.resize((image.width // 2, image.height // 2), Image.Resampling.LANCZOS)
            print(f"\nMonitor {number}, {area}")
            for name in [*BUTTONS, MISSING]:
                description = f"the {name} button"
                full_answer, full_said, full_s = ask(image, description)
                full_point = full_answer and on_desktop(full_answer, area)
                half_answer, half_said, half_s = ask(half, description)
                half_point = half_answer and on_desktop(half_answer, area)
                zoom_point, zoom_said, zoom_s = None, "(no first answer)", 0.0
                if half_point:
                    # A third of the monitor across and down, around the first answer.
                    width, height = area.width // 3, area.height // 3
                    left = min(max(half_point.x - width // 2, area.left), area.right - width)
                    top = min(max(half_point.y - height // 2, area.top), area.bottom - height)
                    close_up = Area(left, top, left + width, top + height)
                    crop = image.crop(
                        (left - area.left, top - area.top, close_up.right - area.left,
                         close_up.bottom - area.top)
                    )
                    zoom_answer, zoom_said, zoom_s = ask(crop, description)
                    zoom_point = zoom_answer and on_desktop(zoom_answer, close_up)
                    zoom_s += half_s
                for way, point, said, took in [
                    ("full", full_point, full_said, full_s),
                    ("half", half_point, half_said, half_s),
                    ("zoom", zoom_point, zoom_said, zoom_s),
                ]:
                    result = verdict(name, point or None, places)
                    hits[way] += result.startswith(("on the", "right"))
                    totals[way].append(took)
                    print(f"  {name:13} {way}: {said[:40]!r:44} -> {point}, {result} ({took:.1f} s)")
    finally:
        tk.destroy()
    asked = len(totals["full"])
    print(f"\nRight answers out of {asked}, and time per question:")
    for way, times in totals.items():
        print(
            f"  {way}: {hits[way]} right, first on each monitor {times[0]:.1f} s, "
            f"the rest {sum(times[1:]) / (len(times) - 1):.1f} s on average"
        )


if __name__ == "__main__":
    main()
