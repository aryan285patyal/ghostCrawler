"""PROTOTYPE, throw away: does a dot drawn at the answer let a yes/no question catch near misses?

Run on Windows with Ollama running qwen3.5:9b:  uv run python tests/prototype_dot_check.py
"""

import base64
import io
import json
import time
import tkinter
import urllib.request

from PIL import Image, ImageDraw

from ghostcrawler import Area, Point, capture
from ghostcrawler.reply import positions_in
from ghostcrawler.screen import real_screen
from test_real_model import BUTTONS, MISSING, _show_buttons

FIND = (
    "Output the center point of {d} as [x, y], with both numbers from 0 to 1000 "
    "across the image. If it is not in the image, reply only: not found"
)
CENTER = (
    "Is the thing at the very center of this image {d}? Look only at what is at the center. "
    "Reply with only yes or no."
)
DOT = (
    "Is the yellow dot with a black outline inside {d}? Answer yes only if the dot is on the "
    "button itself, not beside it. Reply with only yes or no."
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


def close_up(image: Image.Image, area: Area, point: Point, dot: bool) -> Image.Image:
    """600 by 300 pixels of the full-size screenshot around the point, with a dot on it if asked."""
    width, height = 600, 300
    left = min(max(point.x - width // 2, area.left), area.right - width) - area.left
    top = min(max(point.y - height // 2, area.top), area.bottom - height) - area.top
    crop = image.crop((left, top, left + width, top + height)).convert("RGB")
    if dot:
        x, y = point.x - area.left - left, point.y - area.top - top
        ImageDraw.Draw(crop).ellipse((x - 8, y - 8, x + 8, y + 8), fill="#ffeb00", outline="black", width=3)
    return crop


def main() -> None:
    monitors = len(real_screen().monitors())
    tk = tkinter.Tk()
    tk.overrideredirect(True)
    tk.attributes("-topmost", True)
    tk.configure(background="#f3f3f3")
    right = {"center": 0, "dot": 0}
    asked = 0
    wrong: dict[str, list[str]] = {"center": [], "dot": []}
    try:
        for number in range(1, monitors + 1):
            area = capture(number).area
            places = _show_buttons(tk, area)
            image = capture(number).image
            half = image.resize((image.width // 2, image.height // 2), Image.Resampling.LANCZOS)
            print(f"\nMonitor {number}")
            cases: list[tuple[str, str, Point, bool]] = []  # what, asked as, point, truly on it
            for name, box in places.items():
                middle = Point((box.left + box.right) // 2, (box.top + box.bottom) // 2)
                cases += [
                    (f"{name} middle", name, middle, True),
                    (f"{name} inside, near the corner", name, Point(box.left + 12, box.bottom - 12), True),
                    (f"{name} 20 px below", name, Point(middle.x, box.bottom + 19), False),
                    (f"{name} 20 px above", name, Point(middle.x, box.top - 21), False),
                    (f"{name} 30 px right", name, Point(box.right + 29, middle.y), False),
                    (f"{name} middle, asked as {MISSING}", MISSING, middle, False),
                ]
            said = ask(half, FIND.format(d=f"the {MISSING} button"))
            found = positions_in(said)
            if len(found) == 1:
                x, y = found[0]
                point = Point(area.left + round(x / 1000 * area.width), area.top + round(y / 1000 * area.height))
                cases.append((f"the model's made-up {MISSING} at {point}", MISSING, point, False))
            else:
                print(f"  find {MISSING}: {said!r}, nothing to check")
            for what, name, point, truly in cases:
                replies = []
                for way in ("center", "dot"):
                    began = time.perf_counter()
                    reply = ask(close_up(image, area, point, dot=way == "dot"), (CENTER if way == "center" else DOT).format(d=f"the {name} button"))
                    took = time.perf_counter() - began
                    good = reply.lower().startswith("yes") == truly
                    right[way] += good
                    if not good:
                        wrong[way].append(f"monitor {number}: {what}")
                    replies.append(f"{way} {reply!r} {'ok' if good else 'WRONG'} ({took:.1f} s)")
                asked += 1
                print(f"  {what:45} should be {'yes' if truly else 'no '}: " + ", ".join(replies))
    finally:
        tk.destroy()
    for way in ("center", "dot"):
        print(f"\n{way}: {right[way]} right of {asked}; wrong: {wrong[way]}")


if __name__ == "__main__":
    main()
