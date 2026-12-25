"""Reads a list of Actions written as YAML or JSON, and writes one as YAML."""

import json
import re
import sys
import textwrap
from collections.abc import Hashable, Iterable, Sequence
from typing import Annotated, Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from pydantic_core import ErrorDetails

from ghostcrawler.actions import Action, point_in_window, to_find
from ghostcrawler.validation import plain_message


class ActionFileError(Exception):
    """The list has mistakes. The message has one line for each, shown to the user."""


class _ActionFile(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    actions: Annotated[list[Action], Field(min_length=1)]


def read_actions(text: str | bytes) -> list[Action]:
    """The Actions in a file's contents. Raises ActionFileError if there is any mistake."""
    contents = _parse(text)
    if not isinstance(contents, dict):
        raise ActionFileError("The file must have a list called actions")
    try:
        # Not by the names that Python uses, such as from_.
        actions = _ActionFile.model_validate(contents, by_alias=True, by_name=False).actions
    except ValidationError as invalid:
        problems = invalid.errors()
        # The cause has the names of the fields in it.
        cause = None if any(map(_may_be_rest_of_text, problems)) else invalid
        raise ActionFileError("\n".join(map(_explain, problems))) from cause
    # Left blank, a Click would be wherever the pointer is, which is not what was meant.
    blank = [
        f"Action {number}: find: say what to find"
        for number, action in enumerate(actions, start=1)
        if "find" in action.model_fields_set
        and not (action.target or to_find(action) or point_in_window(action))
    ]
    if blank:
        raise ActionFileError("\n".join(blank))
    return actions


def write_actions(actions: Sequence[Action], comments: Sequence[str | None] | None = None) -> str:
    """The contents of an Action file, which must be saved as UTF-8.

    Fields that were not set are left out, so that they go on following the settings. Comments
    has one for each Action, or None for an Action without one, and goes above it. Text to type
    is written as it is, even if it is a password. Raises ActionFileError if there are no Actions.
    """
    if not actions:
        raise ActionFileError("An Action file must have at least one Action")
    if comments is None:
        comments = [None] * len(actions)
    if len(comments) != len(actions):
        raise ValueError("There must be one comment, or None, for each Action")
    return "actions:\n" + "".join(
        _write_comment(comment or "") + _write_action(action)
        for action, comment in zip(actions, comments)
    )


def _write_comment(comment: str) -> str:
    # splitlines knows every line break that YAML does.
    lines = [yaml.reader.Reader.NON_PRINTABLE.sub(" ", line) for line in comment.splitlines()]
    return "".join(f"  # {line}".rstrip() + "\n" for line in lines)


def _write_action(action: Action) -> str:
    model = type(action)
    own = {model.model_fields[name].alias or name for name in model.__annotations__}
    fields = action.model_dump(mode="json", exclude_unset=True)
    # The type may not have been set, and says the most. Inherited fields go last.
    ordered = {"type": action.type} | dict(sorted(fields.items(), key=lambda f: f[0] not in own))
    text = yaml.dump(
        [ordered], Dumper=_Dumper, sort_keys=False, allow_unicode=True, width=sys.maxsize
    )
    return textwrap.indent(text, "  ")


def _parse(text: str | bytes) -> Any:
    try:
        return _load(text)
    except yaml.MarkedYAMLError as failure:
        line = f"Line {failure.problem_mark.line + 1}: " if failure.problem_mark else ""
        problem = failure.problem or failure
        if isinstance(failure, (yaml.composer.ComposerError, yaml.constructor.ConstructorError)):
            # The problem would repeat the text, which may be a password.
            problem = "text that starts with *, ! or & must be in quotes"
        raise ActionFileError(f"{line}{problem}") from None
    except yaml.reader.ReaderError as failure:
        raise ActionFileError(f"The file is not text: {failure}") from failure
    except RecursionError as failure:
        raise ActionFileError("The file has too many lists inside each other") from failure
    except (yaml.YAMLError, ValueError, LookupError, TypeError, AttributeError) as failure:
        # PyYAML does not turn every bad value into an error of its own.
        raise ActionFileError(f"The file has a value that cannot be read: {failure}") from failure


def _load(text: str | bytes) -> Any:
    try:
        # Nearly all JSON is YAML too, but YAML does not allow tabs.
        return json.loads(text, object_pairs_hook=_without_repeats)
    except ValueError:
        return yaml.load(text, _Loader)


def _without_repeats(pairs: Iterable[tuple[str, Any]]) -> dict[str, Any]:
    fields: dict[str, Any] = {}
    for name, value in pairs:
        if name in fields:
            raise ActionFileError(_twice(name))
        fields[name] = value
    return fields


class _Loader(yaml.SafeLoader):
    """Stricter than plain YAML, which would quietly do something other than what was meant.

    It keeps only the last of two fields with the same name, and reads yes as true, 0100 as 64
    and 1:30 as 90. Here only what JSON would call a number, true, false or null is one.
    """

    yaml_implicit_resolvers: dict[str, Any] = {}

    def construct_mapping(self, node: yaml.MappingNode, deep: bool = False) -> dict[Hashable, Any]:
        seen = set()
        for name, _ in node.value:
            if not isinstance(name, yaml.ScalarNode):
                continue  # Not a name at all, which is reported later.
            if name.value in seen:
                raise yaml.MarkedYAMLError(
                    problem=_twice(name.value),
                    problem_mark=name.start_mark,
                )
            seen.add(name.value)
        return super().construct_mapping(node, deep)


_Loader.add_implicit_resolver("tag:yaml.org,2002:null", re.compile(r"~|null|$"), None)
_Loader.add_implicit_resolver("tag:yaml.org,2002:bool", re.compile(r"true$|false$"), None)
_Loader.add_implicit_resolver("tag:yaml.org,2002:merge", re.compile(r"<<$"), None)
_Loader.add_implicit_resolver("number", re.compile(r"[-+]?[0-9]+$"), None)
_Loader.add_constructor("number", lambda loader, node: int(node.value))
_Loader.add_implicit_resolver(
    "tag:yaml.org,2002:float",
    re.compile(r"[-+]?([0-9]+\.?[0-9]*|\.[0-9]+)([eE][-+]?[0-9]+)?$|[-+]?\.inf$|\.nan$"),
    None,
)


class _Dumper(yaml.SafeDumper):
    """Quotes all text but plain words, because _Loader takes 09 and 1e5 for numbers."""


def _represent_text(dumper: _Dumper, text: str) -> yaml.ScalarNode:
    # Words such as yes and null are quoted by PyYAML itself.
    style = None if text.isascii() and text.isidentifier() else '"'
    return dumper.represent_scalar("tag:yaml.org,2002:str", text, style)


_Dumper.add_representer(str, _represent_text)


def _may_be_rest_of_text(problem: ErrorDetails) -> bool:
    """Whether a field is most likely the end of a text with a comma in it, which may be secret."""
    if problem["type"] != "extra_forbidden":
        return False
    return problem["input"] is None or not _is_like_a_field(problem["loc"][-1])


def _is_like_a_field(name: object) -> bool:
    return re.fullmatch("[a-z_]+", str(name)) is not None


def _twice(name: str) -> str:
    # Otherwise it is most likely the end of a text with a comma, as above.
    shown = name if _is_like_a_field(name) else "Something that should be in quotes"
    return f"{shown} is given twice in the same place"


def _explain(problem: ErrorDetails) -> str:
    """Say where a mistake is in the user's terms: the Action's number, then the field."""
    message = plain_message(problem)
    place = [str(part) for part in problem["loc"]]
    match problem["loc"]:
        case ("actions", int(index), *rest):
            # What follows the number is the Action's type, which is not a field.
            place = [f"Action {index + 1}", *map(str, rest[1:])]
    if _may_be_rest_of_text(problem):
        place.pop()
        message = "has a field that does not exist. Put text with a comma in quotes"
    elif problem["type"] == "union_tag_not_found":
        place.append("type")
        message = "Field required"
    elif problem["type"] == "union_tag_invalid":
        place.append("type")
        *others, last = problem["ctx"]["expected_tags"].replace("'", "").split(", ")
        message = f"must be {', '.join(others)} or {last}, not {problem['ctx']['tag']}"
    return ": ".join([*place, message])
