"""Puts Pydantic's complaints into words for the user."""

from pydantic import ValidationError
from pydantic_core import ErrorDetails


def plain_message(problem: ErrorDetails) -> str:
    """What is wrong, without saying where."""
    return problem["msg"].removeprefix("Value error, ")


def explain(invalid: ValidationError, prefix: str = "") -> str:
    """Every mistake, as "field: what is wrong with it". The prefix goes before each field."""
    return "; ".join(
        prefix
        + ": ".join(
            [
                *filter(None, [".".join(map(str, problem["loc"]))]),
                plain_message(problem),
            ]
        )
        for problem in invalid.errors()
    )
