"""Reads a list of Actions written as YAML or JSON."""

import json
from collections.abc import Hashable, Iterable
from typing import Annotated, Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from pydantic_core import ErrorDetails

from ghostcrawler.actions import Action


class ActionFileError(Exception):
    """The list has mistakes. The message has one line for each, shown to the user."""


class _ActionFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    actions: Annotated[list[Action], Field(min_length=1)]


def read_actions(text: str | bytes) -> list[Action]:
    """The Actions in a file's contents. Raises ActionFileError if there is any mistake."""
    contents = _parse(text)
    if not isinstance(contents, dict):
        raise ActionFileError("The file must have a list called actions")
    try:
        return _ActionFile.model_validate(contents).actions
    except ValidationError as invalid:
        raise ActionFileError("\n".join(map(_explain, invalid.errors()))) from invalid


def _parse(text: str | bytes) -> Any:
    try:
        # Nearly all JSON is YAML too, but YAML does not allow tabs.
        return json.loads(text, object_pairs_hook=_without_repeats)
    except ValueError:
        pass
    try:
        return yaml.load(text, _Loader)
    except yaml.MarkedYAMLError as failure:
        line = f"Line {failure.problem_mark.line + 1}: " if failure.problem_mark else ""
        raise ActionFileError(f"{line}{failure.problem or failure}") from failure
    except yaml.YAMLError as failure:
        raise ActionFileError(f"The file is not text: {failure}") from failure


def _without_repeats(pairs: Iterable[tuple[str, Any]]) -> dict[str, Any]:
    fields: dict[str, Any] = {}
    for name, value in pairs:
        if name in fields:
            raise ActionFileError(f"{name} is given twice in the same place")
        fields[name] = value
    return fields


class _Loader(yaml.SafeLoader):
    """YAML would quietly keep only the last of two fields with the same name."""

    def construct_mapping(self, node: yaml.MappingNode, deep: bool = False) -> dict[Hashable, Any]:
        seen = set()
        for name, _ in node.value:
            if not isinstance(name, yaml.ScalarNode):
                continue  # Not a name at all, which is reported later.
            if name.value in seen:
                raise yaml.MarkedYAMLError(
                    problem=f"{name.value} is given twice in the same place",
                    problem_mark=name.start_mark,
                )
            seen.add(name.value)
        return super().construct_mapping(node, deep)


def _explain(problem: ErrorDetails) -> str:
    """Say where a mistake is in the user's terms: the Action's number, then the field."""
    message = problem["msg"].removeprefix("Value error, ")
    place = [str(part) for part in problem["loc"]]
    match problem["loc"]:
        case ("actions", int(index), *rest):
            # What follows the number is the Action's type, which is not a field.
            place = [f"Action {index + 1}", *map(str, rest[1:])]
    if problem["type"] == "union_tag_not_found":
        place.append("type")
        message = "Field required"
    elif problem["type"] == "union_tag_invalid":
        place.append("type")
        *others, last = problem["ctx"]["expected_tags"].replace("'", "").split(", ")
        message = f"must be {', '.join(others)} or {last}, not {problem['ctx']['tag']}"
    return ": ".join([*place, message])
