"""PROTOTYPE, throw away: does a yes/no question about a close-up catch answers for things that are not there?

Run on Windows with Ollama running qwen3.5:9b:  uv run python tests/prototype_center_check.py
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

FIND = (
    "Output the center point of {d} as [x, y], with both numbers from 0 to 1000 "
    "across the image. If it is not in the image, reply only: not found"
)
CHECK = (
    "Is the thing at the very center of this image {d}? Look only at what is at the center. "
    "Reply with only yes or no."
)


def ask(image: Image.Image, text: str) -> str:
    png = io.BytesIO()
    image.save(png, "PNG")
    body = {
        "model": "qwen3.5:9b", "temperature": 0, "reasoning_effort": "none",
        "messages": [{"role": "user", "content": [
            {"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(png.getvalue()).decode()}},
            {"type": "text", "text": text},
        ]}],
    }
    request = urllib.request.Request("http://localhost:11434/v1/chat/completions", json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=300) as response:
        return (json.load(response)["choices"][0]["message"]["content"] or "").strip()


def close_up(image: Image.Image, area: Area, point: Point) -> Image.Image:
    """600 by 300 pixels of the full-size screenshot, centered on the point where possible."""
    width, height = 600, 300
    left = min(max(point.x - width // 2, area.left), area.right - width) - area.left
    top = min(max(point.y - height // 2, area.top), area.bottom - height) - area.top
    return image.crop((left, top, left + width, top + height))


def main() -> None:
    monitors = len(real_screen().monitors())
    tk = tkinter.Tk()
    tk.overrideredirect(True)
    tk.attributes("-topmost", True)
    tk.configure(background="#f3f3f3")
    tally = {"kept right": 0, "rejected right": 0, "kept wrongly": 0, "rejected wrongly": 0}
    try:
        for number in range(1, monitors + 1):
            area = capture(number).area
            places = _show_buttons(tk, area)
            image = capture(number).image
            half = image.resize((image.width // 2, image.height // 2), Image.Resampling.LANCZOS)
            print(f"\nMonitor {number}")
            # 1. Find each, then check the answer.
            for name in [*BUTTONS, MISSING]:
                said = ask(half, FIND.format(d=f"the {name} button"))
                found = positions_in(said)
                if len(found) != 1:
                    print(f"  find {name}: {said!r}, nothing to check")
                    continue
                x, y = found[0]
                point = Point(area.left + round(x / 1000 * area.width), area.top + round(y / 1000 * area.height))
                truly = name != MISSING and point in places[name]
                began = time.perf_counter()
                verdict = ask(close_up(image, area, point), CHECK.format(d=f"the {name} button"))
                took = time.perf_counter() - began
                says_yes = verdict.lower().startswith("yes")
                key = ("kept" if says_yes else "rejected") + (" right" if says_yes == truly else " wrongly")
                tally[key] += 1
                print(f"  find {name}: {point}, {'on it' if truly else 'NOT on it'}; check says {verdict!r} -> {key} ({took:.1f} s)")
            # 2. Check each real button under a wrong name: the right reply is no.
            for name, box in places.items():
                middle = Point((box.left + box.right) // 2, (box.top + box.bottom) // 2)
                for other in [MISSING, next(n for n in BUTTONS if n != name)]:
                    verdict = ask(close_up(image, area, middle), CHECK.format(d=f"the {other} button"))
                    says_yes = verdict.lower().startswith("yes")
                    key = "kept wrongly" if says_yes else "rejected right"
                    tally[key] += 1
                    print(f"  {name} asked as {other}: {verdict!r} -> {key}")
    finally:
        tk.destroy()
    print("\n", tally)


if __name__ == "__main__":
    main()
