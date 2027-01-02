"""Exercise the dedicated Chrome on local fixtures only. Run with -m real_apps."""

import ctypes
import subprocess
import sys
import threading
import time
from ctypes import wintypes
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from functools import partial
from pathlib import Path

import pytest

from ghostcrawler import ClickAction, FakeMouseBackend, FindError, PressAction, TypeAction, list_elements, perform
from ghostcrawler.browser_listing import ElementListing
from ghostcrawler.chrome import _endpoint, _json, chrome_finder, profile
from ghostcrawler.cli import main
from ghostcrawler.screen import area_of, real_screen

pytestmark = [
    pytest.mark.real_apps,
    pytest.mark.skipif(sys.platform != "win32", reason="needs Chrome on Windows"),
]


def test_chrome_finds_controls_in_a_real_window(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str], caplog: pytest.LogCaptureFixture,
) -> None:
    pytest.importorskip("websocket")
    from test_real_gui import OwnMouse

    from ghostcrawler.chrome_page import read_page
    from ghostcrawler.windows_closing import ask_to_close
    from ghostcrawler.windows_list import ordinary_windows
    from ghostcrawler.windows_of_apps import front_window, put_in_front, user32

    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    handler = partial(SimpleHTTPRequestHandler, directory=str(Path(__file__).parent / "browser"))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}/controls.html"
    hwnd = None
    try:
        screen = real_screen()
        assert main(["browser", "open", url]) == 0
        pid = int((profile() / "ghostcrawler.pid").read_text())
        time.sleep(1)
        for window in ordinary_windows():
            owner = wintypes.DWORD()
            user32.GetWindowThreadProcessId(window, ctypes.byref(owner))
            if owner.value == pid:
                hwnd = window
                break
        assert hwnd
        put_in_front(hwnd)
        time.sleep(0.8)
        assert front_window() == hwnd
        finder = chrome_finder()
        listing = list_elements()
        assert listing.title == "GhostCrawler local controls" and listing.address == url
        names = [element.name for element in listing.elements]
        assert names.count("Duplicate") == 2
        assert not set(names) & {"Hidden", "Hidden name", "Hidden input", "Transparent"}
        assert set(names) == {
            "Search", "Read more", "Duplicate", "Covered", "Below", "In frame",
            "Account", "Passphrase", "Remember", "Region", "Notes", "Unavailable",
            "Shadow action", "Shadow field", "Frame field",
            "Waiting", "Accept", "Editor", "Safe fallback", "Nested action",
            "First name", "Icon label", "Custom search", "", "List", "Visible action",
            "Clipped", "Partial action",
        }
        assert len(names) == 29 and not listing.omitted
        by_name = {element.name: element for element in listing.elements}
        assert by_name[""].role == "textbox"
        assert by_name["List"].role == "listbox"
        assert by_name["Clipped"].state == "out of sight" and not by_name["Clipped"].area
        partial_action = by_name["Partial action"]
        assert partial_action.area and listing.position(partial_action.id) in partial_action.area
        assert by_name["Remember"].checked is True
        assert by_name["Accept"].checked is True
        assert by_name["Safe fallback"].role == "textbox"
        assert by_name["Shadow action"].context == "row 1"
        assert by_name["Region"].selected is True
        assert by_name["Unavailable"].state == "disabled"
        assert by_name["Covered"].state == "covered"
        assert by_name["Below"].state == "out of sight"
        for name in ("Shadow action", "Frame field", "Nested action"):
            item = by_name[name]
            assert item.area and listing.position(item.id) in item.area
        assert main(["browser", "list", "--json"]) == 0
        initial = capsys.readouterr().out
        assert len(ElementListing.model_validate_json(initial).elements) == 29
        assert "Private custom content" not in initial
        typing_mouse = OwnMouse([pid])
        password = "PrivateTest-741!"
        # A fresh Chrome window can consume its first click while taking focus.
        # Retry only this local text field, using the live ID checks on both attempts.
        for _ in range(2):
            click = perform(ClickAction(find=by_name["Passphrase"].id, duration_s=0.2),
                            typing_mouse, finder=listing.finder())
            assert click.ok, click.error
            assert front_window() == hwnd
            if any(item.name == "Focused" for item in list_elements().elements):
                break
        else:
            pytest.fail("The password field did not receive focus")
        assert perform(TypeAction(text=password, typos=0, words_per_minute=500), typing_mouse).ok
        assert main(["browser", "list", "--json"]) == 0
        output = capsys.readouterr()
        assert "Input received" in output.out
        assert "Private editor content" not in output.out + output.err + caplog.text
        assert password not in output.out + output.err + caplog.text
        updated = list_elements()
        assert password not in repr(updated)
        assert next(item for item in updated.elements if item.name == "Accept").area == by_name["Accept"].area
        stale_mouse = FakeMouseBackend()
        for name in ("Accept", "Read more"):
            stale = perform(ClickAction(find=by_name[name].id), stale_mouse, finder=listing.finder())
            assert not stale.ok and "changed" in (stale.error or "")
            assert password not in (stale.error or "") and not stale_mouse.calls
        assert front_window() == hwnd
        assert perform(PressAction(keys="ctrl+r"), typing_mouse).ok
        time.sleep(0.8)
        stale = perform(ClickAction(find=by_name["Search"].id), stale_mouse, finder=listing.finder())
        assert not stale.ok and "changed" in (stale.error or "")
        assert password not in (stale.error or "") and not stale_mouse.calls
        for description in ("the Search button", "the Read more link", "the In frame button"):
            point = finder(description, None)
            print(description, point)
        for name, reason in [
            ("Unknown", "No match"), ("Duplicate", "Several matches"),
            ("Hidden", "hidden"), ("Covered", "covered"), ("Below", "outside the visible"),
            ("Hidden name", "hidden"), ("Hidden input", "hidden"), ("Transparent", "hidden"),
        ]:
            mouse = FakeMouseBackend()
            result = perform(ClickAction(find=f"the {name} button"), mouse, finder=finder)
            assert not result.ok and reason in (result.error or ""), (name, result)
            assert not mouse.calls
        assert main(["browser", "find", "the Search button"]) == 0
        fresh = subprocess.run(
            [sys.executable, "-m", "ghostcrawler", "browser", "find", "the Search button"],
            capture_output=True, text=True, creationflags=subprocess.CREATE_NO_WINDOW, timeout=15,
        )
        assert fresh.returncode == 0, fresh.stderr
        assert fresh.stdout.strip() == str(finder("the Search button", None))
        if len(screen.monitors()) > 1:
            from ghostcrawler.windows_of_apps import restore
            from ghostcrawler.windows_sizing import place

            second = area_of(2, screen)
            restore(hwnd)
            time.sleep(0.3)
            place(hwnd, second)
            time.sleep(0.8)
            assert finder("the Search button", 2) in second
            assert finder("the In frame button", 2) in second
            result = perform(
                ClickAction(find="the Search button", monitor=2, duration_s=0.2),
                OwnMouse([pid]), finder=finder,
            )
            assert result.ok, result.error
            assert finder("the Confirmed button", 2) == result.end
            assert front_window() == hwnd
            assert perform(PressAction(keys="ctrl+r"), OwnMouse([pid])).ok
            time.sleep(0.8)
            print("Second monitor placement passed")
            place(hwnd, area_of(1, screen))
            time.sleep(0.8)
        port = _endpoint()
        [tab] = [tab for tab in _json(port, "/json/list") if tab["type"] == "page"]
        url = tab["webSocketDebuggerUrl"]
        user32.GetDpiForWindow.argtypes = [wintypes.HWND]
        scale = user32.GetDpiForWindow(hwnd) / 96
        real = OwnMouse([pid])
        for zoom, target, confirmed in [
            (1, "Search", "Confirmed"), (1.25, "In frame", "Clicked"),
        ]:
            if zoom != 1:
                for _ in range(2):
                    assert front_window() == hwnd
                    assert perform(PressAction(keys="ctrl+plus"), real).ok
                    time.sleep(0.3)
            page = read_page(url, pid)
            print(f"Windows scale {scale:.0%}, zoom {zoom:.0%}, ratio {page.viewport.device_pixel_ratio}")
            assert page.viewport.device_pixel_ratio == pytest.approx(scale * zoom)
            action = ClickAction(find=f"the {target} button", duration_s=0.2)
            result = perform(action, real, finder=finder)
            assert result.ok, result.error
            time.sleep(0.2)
            assert finder(f"the {confirmed} button", None) == result.end
            print(f"Clicked {target} at {result.end}")
    finally:
        server.shutdown()
        server.server_close()
        if hwnd:
            ask_to_close(hwnd)
    with pytest.raises(FindError, match="browser open"):
        deadline = time.monotonic() + 5
        while True:
            try:
                finder("the Search button", None)
            except FindError as failure:
                if "browser open" in str(failure) or time.monotonic() >= deadline:
                    raise
            time.sleep(0.1)
