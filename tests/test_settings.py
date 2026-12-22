import pytest
from pydantic import ValidationError

from ghostcrawler import MouseSettings, MoveAction


def test_defaults_match_the_design() -> None:
    settings = MouseSettings()

    assert settings.duration_s == 0.5
    assert settings.sample_rate_hz == 120
    assert settings.speed == "natural"
    assert settings.curve_std == 0.03
    assert settings.click_hold_s == 0.08
    assert settings.jitter_std_px == 2.0
    assert settings.jitter_spacing_px == 40


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("duration_s", -0.1, "greater than or equal to 0"),
        ("duration_s", float("inf"), "finite number"),
        ("sample_rate_hz", 0, "greater than 0"),
        ("sample_rate_hz", -5, "greater than 0"),
        ("sample_rate_hz", 1001, "less than or equal to 1000"),
        ("curve_std", -0.1, "greater than or equal to 0"),
        ("jitter_std_px", -1, "greater than or equal to 0"),
        ("jitter_std_px", float("nan"), "finite number"),
        ("jitter_spacing_px", 0, "greater than or equal to 1"),
    ],
)
def test_impossible_settings_are_rejected(field: str, value: float, message: str) -> None:
    with pytest.raises(ValidationError, match=f"(?s){field}.*{message}"):
        MouseSettings.model_validate({field: value})


def test_an_action_cannot_have_a_negative_duration() -> None:
    with pytest.raises(ValidationError, match="greater than or equal to 0"):
        MoveAction(x=1, y=1, duration_s=-1)


def test_an_action_cannot_have_a_negative_seed() -> None:
    # Python gives -1 and 1 the same random numbers, so they would not be different paths.
    with pytest.raises(ValidationError, match="(?s)seed.*greater than or equal to 0"):
        MoveAction(x=1, y=1, seed=-1)
