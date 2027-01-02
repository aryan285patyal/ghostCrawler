"""A read-only CDP connection to one page in GhostCrawler's Chrome."""

import json
from importlib import import_module
from typing import Any

from ghostcrawler.browser_finder import BrowserPage, BrowserTarget, CoveredByWindow, Viewport
from ghostcrawler.find import FindError
from ghostcrawler.geometry import Point
from ghostcrawler.screen import real_screen


def read_page(url: str, pid: int, *, listing: bool = False) -> BrowserPage:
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
            page = _Page(socket, listing)
            frame = page.call("Page.getFrameTree")["frameTree"]["frame"]
            context = page.world(frame["id"])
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
            if not listing:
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

    return BrowserPage(
        viewport, tuple(targets), check_window, size["title"], size["address"],
        f"{url}:{frame['loaderId']}",
    )


class _Page:
    def __init__(self, socket: Any, listing: bool) -> None:
        self.socket = socket
        self.listing = listing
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
        if self.listing:
            return self.listed_controls(context)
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
            targets.append(_target(role, name, location, node.get("backendDOMNodeId")))
        frames = self.call("DOM.querySelectorAll", nodeId=root, selector="iframe,frame")["nodeIds"]
        for frame in frames:
            targets.extend(self.frame_controls(frame))
        self.context = context
        return targets

    def frame_controls(self, frame: int) -> list[BrowserTarget]:
        details = self.call("DOM.describeNode", nodeId=frame, depth=0)["node"]
        if "contentDocument" not in details:
            raise FindError("Cannot inspect a separate Chrome frame safely")
        child_context = self.world(details["frameId"])
        document = self.call(
            "DOM.resolveNode", backendNodeId=details["contentDocument"]["backendNodeId"],
            executionContextId=child_context,
        )
        child = self.call("DOM.requestNode", objectId=document["object"]["objectId"])
        return self.controls(child["nodeId"], child_context)

    def listed_controls(self, context: int) -> list[BrowserTarget]:
        """Read form metadata without asking Chrome for any editable value."""
        targets = []
        result = self.call("Runtime.evaluate", expression=_EXTRA, contextId=context)
        array = result["result"]["objectId"]
        entries = self.call("Runtime.getProperties", objectId=array, ownProperties=True)["result"]
        for entry in entries:
            if not entry["name"].isdigit():
                continue
            remote = entry["value"]
            obj = remote["objectId"]
            if remote["className"] in ("HTMLIFrameElement", "HTMLFrameElement"):
                frame = self.call("DOM.requestNode", objectId=obj)["nodeId"]
                targets.extend(self.frame_controls(frame))
                continue
            result = self.call(
                "Runtime.callFunctionOn", objectId=obj,
                functionDeclaration=_FIELD, returnByValue=True,
            )
            if "exceptionDetails" in result:
                raise FindError("The page changed while reading a form control")
            field = result["result"]["value"]
            if field["obstruction"] == "hidden":
                continue
            role, name = field["role"], field["name"]
            if field["useAX"]:
                control = self.call("DOM.requestNode", objectId=obj)["nodeId"]
                nodes = self.call(
                    "Accessibility.getPartialAXTree", nodeId=control, fetchRelatives=False
                )["nodes"]
                if nodes and not nodes[0].get("ignored"):
                    node = nodes[0]
                    role = node.get("role", {}).get("value", role)
                    name = node.get("name", {}).get("value", "")
                    targets.append(_target(role, name, field, node.get("backendDOMNodeId")))
                    continue
            # A hit test may land on a child reused by a replacement control.
            node = self.call("DOM.describeNode", objectId=obj, depth=0)["node"]
            targets.append(_target(role, name, field, node["backendNodeId"]))
        return targets


def _target(role: str, name: str, data: dict[str, Any], backend_id: int | None) -> BrowserTarget:
    return BrowserTarget(
        role, name, (data["x"], data["y"]), data["obstruction"],
        tuple(data["bounds"]), data["disabled"], data["context"], backend_id,
        data.get("checked"), data.get("selected"), data.get("destination", ""),
    )


_BUTTONS = (
    "button,a[href],area[href],input[type=button],input[type=submit],"
    "input[type=reset],input[type=image],[role~=button],[role~=link]"
)
_EDITABLE = "input,textarea,select,[contenteditable],[role~=textbox],[role~=searchbox],[role~=spinbutton]"


_EXTRA = """(() => {
    const controls = [];
    const fields = 'input:not([type=hidden],[type=button],[type=submit],[type=reset],[type=image]),' +
        'textarea,select,[contenteditable=true],[contenteditable=""],[contenteditable=plaintext-only],' +
        '[role~=textbox],[role~=searchbox],[role~=spinbutton],[role~=checkbox],' +
        '[role~=radio],[role~=combobox],[role~=switch],' +
        '[role~=option],[role~=tab],[role~=menuitem],[role~=slider],' +
        '[role~=menuitemcheckbox],[role~=menuitemradio],summary,[onclick]';
    const buttons = '""" + _BUTTONS + """';
    function scan(root) {
        for (const el of root.querySelectorAll('*')) {
            if (!el.matches('input[type=hidden]') &&
                (el.matches('iframe,frame') || el.matches(fields) || el.matches(buttons)))
                controls.push(el);
            if (el.shadowRoot) scan(el.shadowRoot);
        }
    }
    scan(document);
    return controls;
})()"""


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


_POSITION = """function (clip = false) {
    const rect = this.getBoundingClientRect();
    let x = rect.left + rect.width / 2, y = rect.top + rect.height / 2;
    let {left, top, right, bottom} = rect;
    const row = this.closest('tr, [role=row]');
    const context = row ? 'row ' + (row.getAttribute('aria-rowindex') ||
        (Array.from(row.parentNode.children).indexOf(row) + 1)) : '';
    const disabled = this.matches(':disabled') || this.getAttribute('aria-disabled') === 'true';
    let obstruction = null, node = this, view = this.ownerDocument.defaultView;
    if (!rect.width || !rect.height || !this.checkVisibility({visibilityProperty:true, opacityProperty:true}))
        obstruction = 'hidden';
    while (view) {
        left = Math.max(0, left); top = Math.max(0, top);
        right = Math.min(view.innerWidth, right); bottom = Math.min(view.innerHeight, bottom);
        if (clip) {
            for (let parent = node.parentElement; parent; parent = parent.parentElement) {
                const style = view.getComputedStyle(parent);
                if (style.overflowX === 'visible' && style.overflowY === 'visible') continue;
                const box = parent.getBoundingClientRect();
                if (style.overflowX !== 'visible') {
                    const edge = box.left + parent.clientLeft;
                    left = Math.max(left, edge); right = Math.min(right, edge + parent.clientWidth);
                }
                if (style.overflowY !== 'visible') {
                    const edge = box.top + parent.clientTop;
                    top = Math.max(top, edge); bottom = Math.min(bottom, edge + parent.clientHeight);
                }
            }
            // A point already checked in a child frame must keep that exact offset.
            if (node === this) {
                x = (left + right) / 2; y = (top + bottom) / 2;
            } else if (x < left || x >= right || y < top || y >= bottom) {
                x = y = -1;
            }
        }
        if (left >= right || top >= bottom)
            return {x:-1,y:-1,obstruction,disabled,context,bounds:[0,0,0,0]};
        if (x < 0 || y < 0 || x >= view.innerWidth || y >= view.innerHeight) {
            x = y = -1;
        } else if (!obstruction) {
            let hit = view.document.elementFromPoint(x, y);
            while (hit && hit.shadowRoot && !node.contains(hit)) {
                const inner = hit.shadowRoot.elementFromPoint(x, y);
                if (!inner || inner === hit) break;
                hit = inner;
            }
            if (!node.contains(hit)) obstruction = 'covered';
        }
        if (view === view.top) break;
        node = view.frameElement;
        if (!node) throw Error('Frame cannot be placed');
        if (!node.checkVisibility({visibilityProperty:true, opacityProperty:true}))
            obstruction = 'hidden';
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


_FIELD = """function () {
    const result = (""" + _POSITION + """).call(this, true);
    const input = this.matches('input');
    const type = input ? this.type : '';
    const native = {checkbox:'checkbox', radio:'radio', range:'slider', number:'spinbutton',
                    search:'searchbox', color:'color', file:'file', date:'date', time:'time'};
    const editable = '""" + _EDITABLE + """';
    const references = (this.getAttribute('aria-labelledby') || '').split(/\\s+/)
        .map(id => this.getRootNode().getElementById(id)).filter(Boolean);
    const hasEditable = el => el.isContentEditable || el.closest(editable) || el.querySelector(editable);
    const button = this.matches('""" + _BUTTONS + """') &&
        (!this.matches('input,textarea,select') || ['button','submit','reset','image'].includes(type));
    const useAX = button && !this.isContentEditable && !this.querySelector(editable) &&
        !references.some(hasEditable);
    const role = (this.getAttribute('role') || '').trim().split(/\\s+/)[0] || (button ?
        (this.matches('a,area') ? 'link' : 'button') : this.matches('select') ?
        (this.multiple || this.size > 1 ? 'listbox' : 'combobox') : native[type] ||
        (input || this.isContentEditable || this.matches('textarea') ? 'textbox' : 'button'));
    function labelText(el) {
        if (el.isContentEditable || el.closest(editable))
            return '';
        if (el.matches('img')) return el.alt;
        return Array.from(el.childNodes, child => child.nodeType === 3 ? child.textContent :
            child.nodeType === 1 ? labelText(child) : '').join('');
    }
    const labels = references.map(labelText).join(' ').trim();
    const name = labels || this.getAttribute('aria-label') ||
        Array.from(this.labels || [], labelText).join(' ').trim() ||
        labelText(this).trim() || this.getAttribute('title') ||
        this.getAttribute('placeholder') || '';
    const checked = this.getAttribute('aria-checked');
    const selected = this.getAttribute('aria-selected');
    const destination = this.matches('a[href],area[href]') ? this.href : '';
    return {...result, role, name, useAX, destination,
        checked: checked === 'mixed' || this.indeterminate ? 'mixed' :
            checked != null ? checked === 'true' : ['checkbox','radio'].includes(type) ? this.checked : null,
        selected: selected != null ? selected === 'true' :
            this.matches('select') ? this.selectedIndex >= 0 : null};
}"""
