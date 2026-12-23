"""Puts Pydantic's complaints into words for the user."""

from pydantic import ValidationError


def explain(invalid: ValidationError, prefix: str = "") -> str:
    """Every mistake, as "field: what is wrong with it". The prefix goes before each field."""
    return "; ".join(
        prefix
        + ": ".join(
            [
                *filter(None, [".".join(map(str, problem["loc"]))]),
                problem["msg"].removeprefix("Value error, "),
            ]
        )
        for problem in invalid.errors()
    )
