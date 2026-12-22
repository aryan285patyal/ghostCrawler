import pytest

from ghostcrawler.geometry import Monitor, Point, to_absolute


@pytest.mark.parametrize(
    "desktop",
    [
        Monitor(0, 0, 1920, 1080),
        Monitor(-1440, -500, 1920, 2060),
        Monitor(-2560, -1440, 3840, 2160),
        Monitor(0, 0, 1366, 768),
        Monitor(0, 0, 15360, 4320),
    ],
)
def test_every_pixel_survives_the_trip_through_absolute_coordinates(desktop: Monitor) -> None:
    # Windows' own rounding is not documented exactly, so the conversion has to
    # hold for both ways of reading "0 to 65535 across the desktop".
    width, height = desktop.right - desktop.left, desktop.bottom - desktop.top
    for offset in range(max(width, height)):
        point = Point(desktop.left + offset % width, desktop.top + offset % height)

        x, y = to_absolute(point, desktop)

        assert 0 <= x <= 65535 and 0 <= y <= 65535
        truncated = Point(desktop.left + x * width // 65536, desktop.top + y * height // 65536)
        rounded = Point(
            desktop.left + round(x * (width - 1) / 65535),
            desktop.top + round(y * (height - 1) / 65535),
        )
        assert truncated == rounded == point
