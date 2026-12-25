"""What an App may be given to open: one web address, or one file that exists.

It becomes part of the command that starts a program, so anything that could be taken for more
than that is refused. An address can have a sign-in code in it, so no message here repeats one.
"""

import ntpath
import os.path
import re
import string
import unicodedata
from typing import NamedTuple
from urllib.parse import quote

from ghostcrawler.action_error import ActionError

# A backslash is in none of the first parts, because a browser takes it for the end of the site
# and other programs do not.
_ADDRESS = re.compile(
    r"(?P<scheme>https?://)"
    r"(?P<user>[^\s/\\?#\"<>]*@)?"
    r"(?P<host>[\w.-]+|\[[0-9a-f:.]+\])(?P<port>:[0-9]*)?"
    r"(?P<rest>[/?#].*)?",
    re.IGNORECASE | re.DOTALL,
)
# The characters left out are in no file's name. A colon would be a hidden part of a file.
_FILE = re.compile(r'[a-z]:[\\/][^:*?"<>|]*[^:*?"<>|\\/]', re.IGNORECASE)
_AS_IT_IS = "".join(set(string.punctuation) - set('"<>\\`'))
"""What stays in an address. The others and spaces get a code, as a browser gives them one, so
that no program can take a part of the address for something else."""


_REST = r'[/?#](?:[^\n]*(?=")|[^\n]*)'
"""What follows a site in a message: all up to the last quotes in the line, because titles are shown
in quotes and can have some of their own."""


def checked(value: str) -> str:
    """The value itself. Raises ValueError unless it is a web address or the path of a file."""
    # Cc is control characters, and Cs is halves of a character.
    if any(unicodedata.category(character) in ("Cc", "Cs") for character in value):
        raise ValueError("has a line break or another character that cannot be used")
    if value != value.strip():
        raise ValueError("must not start or end with a space")
    if re.match("https?:", value, re.IGNORECASE):
        if not _ADDRESS.fullmatch(value):
            raise ValueError("is not a whole web address, such as https://example.com/page")
    elif value.startswith((r"\\", "//")):
        # Only looking whether it is there would sign in to that computer.
        raise ValueError("must be a file on a drive with a letter, not on another computer")
    elif not _FILE.fullmatch(value):
        raise ValueError(
            "must be a web address that starts with http:// or https://, "
            r"or the full path of a file, such as C:\Notes\list.txt"
        )
    return value


def is_address(value: str) -> bool:
    return _ADDRESS.fullmatch(value) is not None


def shown(value: str) -> str:
    """What may be shown of a value that was checked: an address's site, or a file's name."""
    if address := _ADDRESS.fullmatch(value):
        return f"{address['scheme']}{address['host']}{address['port'] or ''}"
    return ntpath.basename(ntpath.normpath(value))


def require_file(value: str) -> None:
    """Raise ActionError if the value is for a file and that is not there."""
    if not is_address(value) and not os.path.isfile(value):
        raise ActionError(f'There is no file called "{shown(value)}" in that folder')


def as_given(value: str) -> str:
    """A checked value in the form to give to a program. It means the same."""
    if address := _ADDRESS.fullmatch(value):
        rest = address["rest"] or ""
        return value.removesuffix(rest) + quote(rest, safe=_AS_IT_IS)
    return ntpath.normpath(value)


class Hidden(NamedTuple):
    """Takes what may not be shown out of a text, such as a window's title.

    A browser names a window after its address while the page is loading, and some programs name
    theirs after the path of a file.
    """

    pattern: re.Pattern[str]
    replacement: str | None
    """The site that was found if None."""

    @classmethod
    def in_value(cls, value: str) -> "Hidden":
        if address := _ADDRESS.fullmatch(value):
            host = address["host"]
            # A title need not have the user or the port, and can have spaces instead of codes.
            site = rf"{re.escape(host)}(?::[0-9]*)?"
            pattern = rf'(?:[^\s"/]*@{site}(?:{_REST})?|{site}{_REST})'
            return cls(re.compile(pattern, re.IGNORECASE), host)
        return cls(re.compile(re.escape(as_given(value)), re.IGNORECASE), shown(value))

    def out_of(self, text: str) -> str:
        return self.pattern.sub(lambda found: self.replacement or found["site"], text)


OTHER_ADDRESSES = Hidden(
    re.compile(rf"(?P<site>\b(?:[\w-]+\.)+[^\W\d_]{{2,}})\.?(?::[0-9]*)?{_REST}"), None
)
"""For any address in a title. A page can send the browser on to another one, or be open from
before. The site must end in letters, unlike the 3.5 in 3.5/10."""
