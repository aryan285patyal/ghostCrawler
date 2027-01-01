"""A read-only CDP connection to one page in GhostCrawler's Chrome."""

import json
from importlib import import_module
from typing import Any

from ghostcrawler.browser_finder import BrowserPage, BrowserTarget, CoveredByWindow, Viewport
from ghostcrawler.find import FindError
from ghostcrawler.geometry import Point
from ghostcrawler.screen import real_screen


def read_page(url: str, pid: int) -> BrowserPage:
    try:
        websocket = import_module("websocket")
    except ImportError as failure:
        raise FindError("Install the browser extra with uv sync --extra browser") from failure
    from ghostcrawler.windows_at_point import at_point
    from ghostcrawler.windows_of_apps import chrome_content, front_window

    real_screen()  # Set per-monitor DPI awareness before reading any native window bounds.
    area = chrome_content(pid)
    try:
        socket = websocket.create_connection(url, timeout=8, suppress_origin=True)
        try:
            page = _Page(socket)
            frame = page.call("Page.getFrameTree")["frameTree"]["frame"]["id"]
            context = page.world(frame)
            size = page.evaluate(
                "({width: innerWidth, height: innerHeight, ratio: devicePixelRatio, "
                "title: document.title, address: location.protocol + '//' + location.host + location.pathname})"
            )
            width, height, ratio = size["width"], size["height"], size["ratio"]
            if abs(width * ratio - area.width) > 2 or height * ratio > area.height + 2:
                raise FindError("The Chrome page size does not match its window")
            viewport = Viewport(
                Point(area.left, area.bottom - round(height * ratio)), width, height, ratio
            )
            root = page.call("DOM.getDocument", depth=0)["root"]["nodeId"]
            targets = page.controls(root, context)
            for hidden in page.evaluate(_HIDDEN):
                targets.append(BrowserTarget(hidden["role"], hidden["name"], (0, 0), "hidden"))
        finally:
            socket.close()
    except (websocket.WebSocketException, OSError, ValueError, TypeError, KeyError) as failure:
        raise FindError("Could not read the page in GhostCrawler's Chrome") from failure

    def check_window(point: Point) -> None:
        if chrome_content(pid) != area:
            raise FindError("Chrome moved while reading the page. Try again")
        hit = at_point(point)
        if not hit or not hit.window or hit.window.id != front_window():
            raise CoveredByWindow("The Chrome control is covered by another window")

    return BrowserPage(viewport, tuple(targets), check_window, size["title"], size["address"])


class _Page:
    def __init__(self, socket: Any) -> None:
        self.socket = socket
        self.number = 0

    def call(self, method: str, **params: Any) -> dict[str, Any]:
        self.number += 1
        self.socket.send(json.dumps({"id": self.number, "method": method, "params": params}))
        while True:
            reply = json.loads(self.socket.recv())
            if reply.get("id") == self.number:
                if "error" in reply:
                    raise FindError(f"Chrome could not read the page ({method})")
                result: dict[str, Any] = reply["result"]
                return result

    def world(self, frame: str) -> int:
        # Use native DOM methods, even if the page has replaced them in its own world.
        result = self.call("Page.createIsolatedWorld", frameId=frame, worldName="GhostCrawler")
        context: int = result["executionContextId"]
        self.context = context
        return context

    def evaluate(self, expression: str) -> Any:
        result = self.call(
            "Runtime.evaluate", expression=expression, contextId=self.context, returnByValue=True
        )
        if "exceptionDetails" in result:
            raise FindError("Chrome could not read the visible page")
        return result["result"]["value"]

    def controls(self, root: int, context: int) -> list[BrowserTarget]:
        targets: list[BrowserTarget] = []
        # Ask Chrome for the accessible name of each control in isolation. This avoids
        # a whole-tree query and never requests the accessibility data of text inputs.
        selector = (
            "button, a[href], area[href], input[type=button], input[type=submit], "
            "input[type=reset], input[type=image], "
            ":is([role~=button],[role~=link]):not(input,textarea,[contenteditable])"
        )
        controls = self.call("DOM.querySelectorAll", nodeId=root, selector=selector)["nodeIds"]
        for control in controls:
            nodes = self.call(
                "Accessibility.getPartialAXTree", nodeId=control, fetchRelatives=False
            )["nodes"]
            if not nodes or nodes[0].get("ignored"):
                continue
            node = nodes[0]
            role = node.get("role", {}).get("value")
            name = node.get("name", {}).get("value", "")
            if role not in ("button", "link"):
                continue
            obj = self.call("DOM.resolveNode", nodeId=control, executionContextId=context)
            result = self.call(
                "Runtime.callFunctionOn", objectId=obj["object"]["objectId"],
                functionDeclaration=_POSITION, returnByValue=True,
            )
            if "exceptionDetails" in result:
                raise FindError("The page changed while reading a control")
            location = result["result"]["value"]
            targets.append(BrowserTarget(
                role, name, (location["x"], location["y"]), location["obstruction"],
                tuple(location["bounds"]), location["disabled"], location["context"],
            ))
        frames = self.call("DOM.querySelectorAll", nodeId=root, selector="iframe,frame")["nodeIds"]
        for frame in frames:
            details = self.call("DOM.describeNode", nodeId=frame, depth=0)["node"]
            if "contentDocument" not in details:
                raise FindError("Cannot inspect a separate Chrome frame safely")
            child_context = self.world(details["frameId"])
            document = self.call(
                "DOM.resolveNode", backendNodeId=details["contentDocument"]["backendNodeId"],
                executionContextId=child_context,
            )
            child = self.call("DOM.requestNode", objectId=document["object"]["objectId"])
            targets.extend(self.controls(child["nodeId"], child_context))
        self.context = context
        return targets


_HIDDEN = r"""(() => {
    const hidden = [];
    function inspect(doc) {
        const selector = 'button, a[href], input[type=button], input[type=submit], [role=button], [role=link]';
        for (const node of doc.querySelectorAll(selector)) {
            const inputButton = node.matches('input[type=button], input[type=submit]');
            if ((!inputButton && node.matches('input, textarea, [contenteditable]')) ||
                node.checkVisibility({visibilityProperty:true})) continue;
            const labels = (node.getAttribute('aria-labelledby') || '').split(/\s+/)
                .map(id => doc.getElementById(id))
                .filter(label => label && !label.matches('input, textarea, [contenteditable]'))
                .map(label => label.textContent.trim()).join(' ');
            const name = labels || node.getAttribute('aria-label') ||
                (inputButton ? node.value : node.textContent.trim());
            const role = node.getAttribute('role') || (node.matches('a') ? 'link' : 'button');
            if (name && ['link','button'].includes(role)) hidden.push({name,role});
        }
        for (const frame of doc.querySelectorAll('iframe,frame'))
            if (frame.contentDocument) inspect(frame.contentDocument);
    }
    inspect(document);
    return hidden;
})()"""


_POSITION = """function () {
    const rect = this.getBoundingClientRect();
    let x = rect.left + rect.width / 2, y = rect.top + rect.height / 2;
    let {left, top, right, bottom} = rect;
    const row = this.closest('tr, [role=row]');
    const context = row ? 'row ' + (row.getAttribute('aria-rowindex') ||
        (Array.from(row.parentElement.children).indexOf(row) + 1)) : '';
    const disabled = this.matches(':disabled') || this.getAttribute('aria-disabled') === 'true';
    let obstruction = null, node = this, view = this.ownerDocument.defaultView;
    if (!rect.width || !rect.height || !this.checkVisibility({visibilityProperty:true, opacityProperty:true}))
        obstruction = 'hidden';
    while (view) {
        left = Math.max(0, left); top = Math.max(0, top);
        right = Math.min(view.innerWidth, right); bottom = Math.min(view.innerHeight, bottom);
        if (left >= right || top >= bottom)
            return {x:-1,y:-1,obstruction,disabled,context,bounds:[0,0,0,0]};
        if (x < 0 || y < 0 || x >= view.innerWidth || y >= view.innerHeight) {
            x = y = -1;
        } else if (!obstruction && !node.contains(view.document.elementFromPoint(x, y))) {
            obstruction = 'covered';
        }
        if (view === view.top) break;
        node = view.frameElement;
        if (!node) throw Error('Frame cannot be placed');
        const frame = node.getBoundingClientRect();
        const style = node.ownerDocument.defaultView.getComputedStyle(node);
        if (style.transform !== 'none' || style.padding !== '0px' ||
            Math.abs(frame.width - node.offsetWidth) > 1 ||
            Math.abs(frame.height - node.offsetHeight) > 1)
            throw Error('Frame has a non-standard transform');
        const dx = frame.left + node.clientLeft, dy = frame.top + node.clientTop;
        if (x >= 0 && y >= 0) { x += dx; y += dy; }
        left += dx; right += dx; top += dy; bottom += dy;
        view = node.ownerDocument.defaultView;
    }
    return {x,y,obstruction,disabled,context,bounds:[left,top,right,bottom]};
}"""
