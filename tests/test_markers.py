"""The pixels used to fit and check a Calibration."""

import pytest
from PIL import ImageChops, Image

from ghostcrawler.geometry import Area
from ghostcrawler.markers import marker_layout, marker_image


@pytest.mark.parametrize("area", [Area(0, 0, 2560, 1600), Area(-1920, -300, 0, 780)])
def test_grid_and_check_markers_match_their_reported_physical_centres(area: Area) -> None:
    layout = marker_layout(area)
    picture = marker_image(layout)
    assert picture.size == (area.width, area.height)
    assert len(layout.grid) == 9 and len(layout.checks) == 4
    markers = layout.grid + layout.checks
    assert len({mark.colour for mark in markers}) == len({mark.label for mark in markers}) == 13
    xs = {mark.centre.x for mark in layout.grid}
    ys = {mark.centre.y for mark in layout.grid}
    assert len(xs) == len(ys) == 3
    assert {(m.centre.x, m.centre.y) for m in layout.grid} == {(x, y) for x in xs for y in ys}
    for mark in layout.checks:
        assert min(xs) < mark.centre.x < max(xs) and mark.centre.x not in xs
        assert min(ys) < mark.centre.y < max(ys) and mark.centre.y not in ys
    for mark in markers:
        assert mark.centre in area
        target = Image.new("RGB", picture.size, mark.colour)
        difference = ImageChops.difference(picture, target)
        red, green, blue = difference.split()
        maximum = ImageChops.lighter(ImageChops.lighter(red, green), blue)
        mask = maximum.point(lambda value: 255 if value == 0 else 0)
        bounds = mask.getbbox()
        assert bounds is not None
        left, top, right, bottom = bounds
        assert 0 < left < right < area.width and 0 < top < bottom < area.height
        assert abs(area.left + (left + right - 1) / 2 - mark.centre.x) <= 1
        assert abs(area.top + (top + bottom - 1) / 2 - mark.centre.y) <= 1
