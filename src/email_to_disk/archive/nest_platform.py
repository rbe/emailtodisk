"""``corpus nest --platform "NAME=whatsapp"``: the operator settles one conversation.

For a conversation no evidence settles, the owner may know which messenger it
was. The statement applies to the unsettled conversations - at the archive
root or under ``chat/`` - whose ``conversation`` is NAME, and to nothing else.

A name is not an identity: two conversations can share one, and the owner used
both messengers. So when NAME matches more than one conversation (different
fingerprints), nothing moves; each is listed with a short id, the first
characters of its fingerprint, and ``NAME#<id>=telegram`` picks one. A NAME
that matches nothing unsettled is refused as well, with the reason. So is a
NAME whose one match is units with no fingerprint that claim one segment
twice: they may be two conversations, which no single platform fits, and with
no fingerprint neither has an id to pick. Every refusal comes before anything
moves, a dry run's included.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Callable, Iterable
import unicodedata

from email_to_disk.archive.layout import CHAT_PLATFORMS

#: Characters of a fingerprint shown as a conversation's id.
SHORT_ID = 8
#: The fewest characters of an id ``NAME#<id>`` may give.
_MIN_ID = 4
_NAME_AND_ID = re.compile(rf"^(?P<name>.+)#(?P<id>[0-9A-Fa-f]{{{_MIN_ID},64}})$")


class PlatformRefused(SystemExit):
    """A ``--platform`` value nest will not act on. Exits 1; nothing has moved."""

    def __init__(self, message: str) -> None:
        super().__init__(1)
        self.message = message


@dataclass(frozen=True)
class PlatformChoice:
    #: As typed, for the lines that name it.
    given: str
    name: str
    platform: str


@dataclass(frozen=True)
class Candidate:
    """One unsettled conversation, as a ``--platform`` refusal lists it."""

    key: tuple[str, str]
    conversation: str
    #: Stored, or computed from the bodies; "" when neither exists.
    fingerprint: str
    first_day: str
    last_day: str
    units: int
    #: ``the archive root``, ``chat/Anna``, or both.
    where: str
    #: What the evidence says without the operator.
    evidence: str
    #: Why no ``--platform`` may settle it as one conversation, or "".
    held: str = ""

    @property
    def short_id(self) -> str:
        return self.fingerprint[:SHORT_ID]


def parse_choices(values: Iterable[str]) -> list[PlatformChoice]:
    """``NAME=whatsapp`` / ``NAME=telegram``, split at the last ``=``."""
    choices: list[PlatformChoice] = []
    problems: list[str] = []
    for value in values:
        name, separator, platform = str(value).rpartition("=")
        platform = platform.strip().casefold()
        if not separator or not name.strip():
            problems.append(
                f'  --platform "{value}": write it "NAME=whatsapp" or "NAME=telegram".'
            )
        elif platform not in CHAT_PLATFORMS:
            problems.append(
                f'  --platform "{value}": {platform!r} is neither whatsapp nor telegram.'
            )
        else:
            choices.append(
                PlatformChoice(given=str(value), name=name.strip(), platform=platform)
            )
    if problems:
        _refuse(problems)
    return choices


def resolve_choices(
    choices: list[PlatformChoice],
    candidates: list[Candidate],
    filed_under: Callable[[str], list[str]],
) -> dict[tuple[str, str], PlatformChoice]:
    """Which conversation each choice settles, keyed as the plan groups them.

    ``filed_under(name)`` lists the platform trees a conversation of that name
    already has, for the reason a NAME matching nothing unsettled gives.
    Conversations of one name whose fingerprints agree are one conversation
    (some of its units were stamped, some not), and one choice settles them
    all. Raises ``PlatformRefused`` naming every problem at once.
    """
    picked: dict[tuple[str, str], PlatformChoice] = {}
    problems: list[str] = []
    for choice in choices:
        chosen, problem = _pick(choice, candidates, filed_under)
        if problem:
            problems.extend(problem)
            continue
        for candidate in chosen:
            earlier = picked.get(candidate.key)
            if earlier is not None and earlier.platform != choice.platform:
                problems.append(
                    f'  --platform "{earlier.given}" and "{choice.given}" name one '
                    f"conversation, {candidate.conversation!r}, as two platforms."
                )
                continue
            picked[candidate.key] = choice
    if problems:
        _refuse(problems)
    return picked


def _pick(
    choice: PlatformChoice,
    candidates: list[Candidate],
    filed_under: Callable[[str], list[str]],
) -> tuple[list[Candidate], list[str]]:
    named = _named(choice.name, candidates)
    wanted_id = ""
    if not named:
        split = _NAME_AND_ID.fullmatch(choice.name)
        if split is not None:
            named = _named(split.group("name"), candidates)
            wanted_id = split.group("id").casefold()
    if not named:
        name = _NAME_AND_ID.fullmatch(choice.name)
        bare = name.group("name") if name else choice.name
        trees = filed_under(bare)
        if trees:
            return [], [
                f'  --platform "{choice.given}": {bare!r} is settled already '
                f"({', '.join(tree + '/' for tree in trees)}); nothing unsettled has that name."
            ]
        return [], [
            f'  --platform "{choice.given}": no chat at the archive root or under chat/ '
            f"records conversation {bare!r}."
        ]
    if wanted_id:
        chosen = [
            candidate
            for candidate in named
            if candidate.fingerprint.startswith(wanted_id)
        ]
        if not chosen:
            return [], [
                f'  --platform "{choice.given}": no conversation called '
                f"{named[0].conversation!r} has an id starting {wanted_id}. Its ids:",
                *_listing(named),
            ]
        if len({candidate.fingerprint for candidate in chosen}) > 1:
            return [], [
                f'  --platform "{choice.given}": the id {wanted_id} starts more than one '
                "fingerprint; give more of it:",
                *_listing(chosen),
            ]
        return chosen, []
    if len({candidate.fingerprint for candidate in named}) > 1:
        conversation = named[0].conversation
        return [], [
            f'  --platform "{choice.given}" names {len(named)} conversations called '
            f"{conversation!r}; they share a name, not a chat:",
            *_listing(named),
            f'    Pick one: --platform "{conversation}#<id>={choice.platform}".',
        ]
    held = [candidate for candidate in named if candidate.held]
    if held:
        return [], [f'  --platform "{choice.given}": {held[0].held}', *_listing(held)]
    return named, []


def _named(name: str, candidates: list[Candidate]) -> list[Candidate]:
    wanted = _same(name)
    return [
        candidate for candidate in candidates if _same(candidate.conversation) == wanted
    ]


def _same(name: str) -> str:
    """NFC, so a name typed on macOS and one read from an export compare equal."""
    return unicodedata.normalize("NFC", name.strip())


def _listing(candidates: list[Candidate]) -> list[str]:
    lines = []
    for candidate in sorted(
        candidates, key=lambda item: (item.first_day, item.fingerprint)
    ):
        ident = (
            f"#{candidate.short_id}" if candidate.fingerprint else "(no fingerprint)"
        )
        span = f"{candidate.first_day or '?'} to {candidate.last_day or '?'}"
        lines.append(
            f"    {candidate.conversation}{ident}  {span}  {candidate.units} unit(s)  "
            f"{candidate.where}; {candidate.evidence}"
        )
        if candidate.held:
            lines.append(
                "      No --platform can pick it: it has no fingerprint, so no id."
            )
    return lines


def _refuse(problems: list[str]) -> None:
    message = "\n".join(
        [
            "ERROR: nest will not act on --platform as given.",
            *problems,
            "  Nothing was moved.",
        ]
    )
    print(message)
    raise PlatformRefused(message)
