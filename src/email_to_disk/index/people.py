"""Resolving the strings that name someone into people - and refusing to guess.

Feature 17 calls this the
hard part, and it is: three of the owner's four example queries are
person-centric, and a person query that returns 6 of 11 documents *without
saying so* is worse than no person query, because it will be believed. So this
module is built around what it will not do.

**Two unrelated sources of person-like strings, and only one is an anchor.**
Participants come from headers — mail From:/To:, and a chat export's speaker
list, which is the same class of fact — which the pipeline treats as ground
truth and never asks the model for; an address is the same mailbox every time
it appears. `Event.actors` is model-authored free text except on a verified
chat quote, where the speaker is read off the rendered `[time] Name: text`
line.

**The rules, and they are deliberately shallow:**

1. An address is a person. Addresses are compared casefolded and nothing else -
   no plus-address stripping, no provider-specific dot folding, because those
   are true of some hosts and false of others.
2. A name seen in the same header as an address becomes an alias of that
   address's person, with `evidence = headers`.
3. Any other string resolves only by **exact** normalised match against a known
   alias, and only when that match is **unique**. A name that names two people
   is recorded as `ambiguous` and left unresolved.
4. **In a chat, a display name is an anchor within its conversation.** Not a
   fuzzy match and not an exception to rule 3: an export states who spoke, the
   same way a header does, and inside one conversation "Nancy" names one person
   for the same reason `a.mueller@example.test` does. Across conversations it
   names nothing - which is exactly why the scope is the conversation and not
   the export root. Measured before it was built: 2,074 of 2,157 chat
   participants in the owner's archive carry **no address at all**, so rule 1
   reaches none of them, and one of the two exports holds 220 distinct display
   names.
5. Nothing else. "Mueller" is not matched to "A. Mueller", initials are not
   expanded, honorifics are not stripped. Every one of those is a guess that
   would be right most of the time, and this project's recurring failure is
   exactly the thing that is right most of the time and silent when it is not.
6. A human can override all of it - see `people.json` below - because automatic
   resolution will not close the last gap and the user is the one who knows
   that two names are the same person. That includes saying two chat identities
   in different conversations are one human, which nothing here will conclude
   on its own. It also includes a demoted display name: listing it in
   ``people.json`` admits it as an alias of that person and takes it out of
   ``shared_names``. Header copies of the same string on other identities stay
   unwritten, so the override does not re-ambiguate the name.

What is left over is not swept anywhere: an unresolved mention is a row with a
NULL `person_id` and a reason, so "how much of this corpus can a person query
not reach" is a query rather than a guess.

**One rule, read back from the tables.** Rules 1-6 decide the people, aliases
and shared names `resolve_people` writes; which person one string names is
then decided by `PersonResolver`, built from those tables and nothing else.
Mentions are resolved by it, and so is who said each record, to whom and about
whom (feature 40,
`resolve_record_roles`) - in their own table, never as mentions, so the mention
counts `index` and `query` print keep their meaning.
"""

from __future__ import annotations

import json
import re
import sqlite3
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

#: User-authored, and the one thing in the index that is *not* derived: a
#: rebuild must read it back rather than regenerate it. Plain JSON at the
#: archive root, so it is editable by hand and diffable; `.json` is already a
#: suffix the extraction stage refuses to treat as an attachment.
MANUAL_PEOPLE_FILENAME = "people.json"

#: The key of a person row that holds the id of the linked person of OrgMe
#: (ADR-2027-01-01-uph). The index does not read it.
LINK_KEY = "orgme_person"

_WHITESPACE = re.compile(r"\s+")


def normalise(value: str) -> str:
    """The join key: casefolded, whitespace collapsed, trimmed. Nothing more."""
    return _WHITESPACE.sub(" ", (value or "").strip()).casefold()


def is_address(value: str) -> bool:
    return "@" in value


@dataclass(frozen=True)
class ManualPerson:
    """One hand-written identity: a display name and the strings that mean it."""

    name: str
    aliases: tuple[str, ...]


#: A display name answering to this many distinct people is not a personal
#: name. Measured rather than guessed: on the owner's archive one string is the
#: display name on **26** different addresses, another on 19, another on 14 -
#: firm names, role mailboxes and department labels that headers carry in the
#: same field a person's name goes in. Below the threshold a name is genuinely
#: ambiguous and a human could settle it in `people.json`; at or above it the
#: string names an organisation or a role, unless ``people.json`` overrides.
#:
#: It is a threshold, so it is declared here and its effect is reported by
#: `index` - how many strings crossed it - rather than being silently applied.
SHARED_NAME_THRESHOLD = 5

#: The second signal, and the cheaper one to trust: a name shared by three or
#: more addresses that all sit on **one domain** is an organisation almost by
#: construction. Two people called Anna use two providers; a firm's name appears
#: on every mailbox at the firm.
SHARED_NAME_DOMAIN_THRESHOLD = 3


@dataclass
class PeopleStats:
    people: int = 0
    aliases: int = 0
    mentions: int = 0
    resolved: int = 0
    ambiguous: int = 0
    unresolved: int = 0
    shared: int = 0
    shared_names: int = 0
    manual: int = 0
    #: Unique corpus-wide keys ``people.json`` added, and unique keys it cost.
    #: Counts, never the strings: ``index`` does not print a name or address.
    manual_unique_gained: int = 0
    manual_unique_lost: int = 0
    demotions_overridden: int = 0


@dataclass
class RecordRoleStats:
    """What `resolve_record_roles` found, in the four outcomes mentions are counted in."""

    rows: int = 0
    resolved: int = 0
    ambiguous: int = 0
    shared: int = 0
    unresolved: int = 0


@dataclass(frozen=True)
class Resolution:
    """Whom a string names, and how that was decided: a `mentions.resolution` value.

    ``address``, ``conversation``, ``name`` or ``manual`` with a person, or
    ``shared``, ``ambiguous`` or ``unknown`` without one - a visible state with
    its reason, never a miss.
    """

    person_id: int | None
    resolution: str


class PersonResolver:
    """The one rule that turns a string naming someone into a person, or says why not.

    Built from the tables `resolve_people` wrote (`from_index`) rather than
    from its working state, so the build and any reader after it apply the
    same rule to the same data, and a mention and a record's speaker cannot
    resolve "Anna" two ways.
    """

    def __init__(
        self,
        *,
        owners: dict[str, int],
        scoped: dict[tuple[str, str], int],
        shared: set[str],
        ambiguous: set[str],
        manual: set[tuple[int, str]],
    ) -> None:
        #: Corpus-wide alias -> the one person it names.
        self.owners = owners
        #: (conversation, display name) -> that conversation's speaker.
        self.scoped = scoped
        self.shared = shared
        #: Strings more than one person answers to, display names included.
        self.ambiguous = ambiguous
        #: (person, alias) pairs ``people.json`` wrote.
        self.manual = manual

    @classmethod
    def from_index(cls, conn: sqlite3.Connection) -> PersonResolver:
        """The rule as of the people, aliases and shared names in ``conn``."""
        claimed: dict[str, set[int]] = {}
        corpus_wide: dict[str, set[int]] = {}
        manual: set[tuple[int, str]] = set()
        for key, person_id, evidence in conn.execute(
            "SELECT normalised, person_id, evidence FROM aliases"
        ):
            claimed.setdefault(key, set()).add(person_id)
            # A display name is written so it is visible, but it resolves
            # inside its conversation and nowhere else - `scoped` below.
            if evidence != "conversation":
                corpus_wide.setdefault(key, set()).add(person_id)
            if evidence == "manual":
                manual.add((person_id, key))
        # Only a string that names exactly one person is usable as a key. One
        # that names two is not a weaker signal, it is a different finding -
        # see the `ambiguous` resolution.
        owners = {
            key: next(iter(ids)) for key, ids in corpus_wide.items() if len(ids) == 1
        }
        ambiguous = {key for key, ids in claimed.items() if len(ids) > 1}
        # Read off the person, not its alias rows: a display name that is also
        # a demoted header name has no alias row, and still names its speaker
        # inside its own conversation. A scoped identity is one name in one
        # conversation, so its display name is that name.
        scoped = {
            (normalise(conversation), normalise(display_name)): person_id
            for person_id, conversation, display_name in conn.execute(
                "SELECT id, conversation, display_name FROM people WHERE conversation <> ''"
            )
        }
        return cls(
            owners=owners,
            scoped=scoped,
            shared=shared_name_keys(conn),
            ambiguous=ambiguous,
            manual=manual,
        )

    def resolve(
        self, value: str, *, address: str = "", conversation: str = ""
    ) -> Resolution:
        """Whom ``value`` names. ``address`` is tried first; ``conversation`` scopes a display name."""
        key = normalise(value)
        address_key = normalise(address)
        in_conversation = self.scoped.get((normalise(conversation), key))

        if address_key and address_key in self.owners:
            return Resolution(self.owners[address_key], "address")
        if not key:
            return Resolution(None, "unknown")
        if in_conversation is not None:
            # An export states who spoke, the same way a header does. Inside one
            # conversation the display name names one person; across
            # conversations it names nothing, which is why the scope is checked
            # before the corpus-wide map and never instead of an address.
            return Resolution(in_conversation, "conversation")
        if key in self.owners:
            person_id = self.owners[key]
            return Resolution(
                person_id, "manual" if (person_id, key) in self.manual else "name"
            )
        if key in self.shared:
            # Not ambiguous between people - not a personal name at all.
            return Resolution(None, "shared")
        if key in self.ambiguous:
            return Resolution(None, "ambiguous")
        return Resolution(None, "unknown")


def read_manual_people(archive_root: Path) -> list[ManualPerson]:
    """Read ``people.json``, or return nothing when it says nothing usable.

    Unreadable, not JSON, or not the expected shape all return empty rather than
    failing the build: the index is still worth having without the merges, and a
    broken merge file is a thing to fix, not a reason to have no index. An entry
    that is not a mapping is dropped individually - the same rule the sidecar
    manifest uses, for the same reason.
    """
    path = Path(archive_root) / MANUAL_PEOPLE_FILENAME
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        print(f"⚠️  Ignoring {MANUAL_PEOPLE_FILENAME}: {e}")
        return []
    entries = data.get("people") if isinstance(data, dict) else None
    if not isinstance(entries, list):
        print(f"⚠️  Ignoring {MANUAL_PEOPLE_FILENAME}: no 'people' list in it.")
        return []

    people: list[ManualPerson] = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        aliases = entry.get("aliases")
        aliases = (
            [str(a) for a in aliases if str(a).strip()]
            if isinstance(aliases, list)
            else []
        )
        name = str(entry.get("name") or "").strip()
        if not name and not aliases:
            continue
        people.append(ManualPerson(name=name, aliases=tuple(aliases)))
    return people


class _Groups:
    """Union-find over the nodes an identity can be built from.

    A node is a normalised address, or ``manual:<n>`` for a hand-written entry
    that names nobody with an address. Union-find rather than a dict of merges
    because a manual entry can join two identities that were already separate,
    and a second entry can join the result to a third.
    """

    def __init__(self) -> None:
        self._parent: dict[str, str] = {}

    def add(self, node: str) -> None:
        self._parent.setdefault(node, node)

    def find(self, node: str) -> str:
        self.add(node)
        root = node
        while self._parent[root] != root:
            root = self._parent[root]
        while self._parent[node] != root:
            self._parent[node], node = root, self._parent[node]
        return root

    def union(self, a: str, b: str) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            # Smallest wins, so a group's root - and therefore the key derived
            # from it - does not depend on the order rows came out of SQLite.
            low, high = sorted((ra, rb))
            self._parent[high] = low

    def members(self) -> dict[str, list[str]]:
        grouped: dict[str, list[str]] = {}
        for node in self._parent:
            grouped.setdefault(self.find(node), []).append(node)
        return {root: sorted(nodes) for root, nodes in grouped.items()}


@dataclass
class _Identity:
    """One group of nodes on its way to becoming a `people` row."""

    addresses: list[str] = field(default_factory=list)
    header_names: Counter = field(default_factory=Counter)
    manual_names: list[str] = field(default_factory=list)
    manual_aliases: list[str] = field(default_factory=list)
    #: Set when this identity is a chat display name rather than an address.
    conversation: str = ""
    display: str = ""

    @property
    def is_manual(self) -> bool:
        return bool(self.manual_names or self.manual_aliases)

    @property
    def is_scoped(self) -> bool:
        return bool(self.conversation)


def _build_identities(
    participants: list[sqlite3.Row], manual: list[ManualPerson]
) -> dict[str, _Identity]:
    """Group every address into identities, applying the hand-written merges."""
    groups = _Groups()
    names_for_address: dict[str, Counter] = {}

    for row in participants:
        address = normalise(row["address"])
        if not address:
            continue
        groups.add(address)
        name = (row["name"] or "").strip()
        if name:
            names_for_address.setdefault(address, Counter())[name] += 1

    manual_by_node: dict[str, list[ManualPerson]] = {}
    for position, person in enumerate(manual):
        addresses = [normalise(a) for a in person.aliases if is_address(a)]
        # An entry naming no address still deserves an identity: it is how a
        # user says "these two free-text actor strings are one person".
        anchor = addresses[0] if addresses else f"manual:{position}"
        groups.add(anchor)
        for address in addresses[1:]:
            groups.union(anchor, address)
        manual_by_node.setdefault(anchor, []).append(person)

    identities: dict[str, _Identity] = {}
    # A chat participant with no address gets an identity scoped to its
    # conversation. Keyed on the conversation because the export root is not one:
    # a single export can hold hundreds of separate conversations, and scoping to
    # it would merge everyone in the file into one namespace.
    for row in participants:
        if row["source_kind"] != "chat" or normalise(row["address"]):
            continue
        name = (row["name"] or "").strip()
        conversation = (row["conversation"] or "").strip()
        if not name or not conversation:
            continue
        key = f"chat:{normalise(conversation)}|{normalise(name)}"
        identity = identities.setdefault(
            key, _Identity(conversation=conversation, display=name)
        )
        identity.header_names[name] += 1

    for root, nodes in groups.members().items():
        identity = _Identity()
        for node in nodes:
            if node.startswith("manual:"):
                continue
            identity.addresses.append(node)
            identity.header_names.update(names_for_address.get(node, Counter()))
        for node in nodes:
            for person in manual_by_node.get(node, []):
                if person.name:
                    identity.manual_names.append(person.name)
                identity.manual_aliases.extend(
                    a for a in person.aliases if not is_address(a)
                )
        identities[root] = identity
    return identities


def _display_name(identity: _Identity) -> str:
    """The manual name if a human wrote one, else the commonest header spelling.

    Ties broken alphabetically rather than by insertion order, so two rebuilds
    of the same archive produce the same name.
    """
    if identity.manual_names:
        return identity.manual_names[0]
    if identity.header_names:
        best = max(identity.header_names.values())
        return sorted(n for n, c in identity.header_names.items() if c == best)[0]
    return identity.addresses[0] if identity.addresses else ""


def _domain(address: str) -> str:
    _, _, domain = address.partition("@")
    return domain


def _demoted(
    candidates: list[tuple[int, str, str, str, str]], addresses: dict[int, list[str]]
) -> dict[str, tuple[str, int, str]]:
    """Which name strings are not personal names, and the evidence for each.

    Returns ``normalised -> (as written, owner count, shared domain or "")``.
    Addresses are never demoted: an address is the anchor, and one that appeared
    under two identities would be a merge bug rather than a shared label.

    The domain rule counts **addresses**, not identities: three mailboxes at one
    firm are the signal, and a ``people.json`` row with no address must not
    push a name over the line. Address-less identities are ignored for both
    thresholds.

    Either rule needs the name to be shared: a string only one identity
    answers to is that identity's name, however many mailboxes ``people.json``
    merged into it (RQ11, bug 131). Three addresses on one domain under one
    person are that person's mailboxes, not three people at a firm.
    """
    owners: dict[str, set[int]] = {}
    written_as: dict[str, str] = {}
    for person_id, value, key, kind, evidence in candidates:
        if kind != "name":
            continue
        if not addresses.get(person_id):
            continue
        owners.setdefault(key, set()).add(person_id)
        written_as.setdefault(key, value)

    demoted: dict[str, tuple[str, int, str]] = {}
    for key, people in owners.items():
        if len(people) < 2:
            continue
        addrs = {a for pid in people for a in addresses.get(pid, [])}
        if len(addrs) < SHARED_NAME_DOMAIN_THRESHOLD:
            continue
        domains = {_domain(a) for a in addrs}
        domains.discard("")
        one_domain = domains.pop() if len(domains) == 1 else ""
        if len(people) >= SHARED_NAME_THRESHOLD or one_domain:
            demoted[key] = (
                written_as[key],
                len(addrs) if one_domain else len(people),
                one_domain,
            )
    return demoted


def _corpus_unique_keys(identities: dict[str, _Identity]) -> set[str]:
    """Corpus-wide keys that uniquely resolve, after demotion and override.

    Identity roots are numbered in sorted order so two calls on equivalent
    identity sets agree. Scoped display names stay out of the map, matching
    ``_insert_people``. Used to diff ``people.json`` against the unedited
    corpus without writing a second index.
    """
    candidates: list[tuple[int, str, str, str, str]] = []
    addresses: dict[int, list[str]] = {}
    scopes: dict[int, str] = {}
    for person_id, root in enumerate(sorted(identities), start=1):
        identity = identities[root]
        addresses[person_id] = list(identity.addresses)
        scopes[person_id] = identity.conversation
        candidates.extend(_candidate_rows(identity, person_id))
    demoted = _demoted([c for c in candidates if not scopes.get(c[0])], addresses)
    owners: dict[str, set[int]] = {}
    for person_id, _value, key, kind, evidence in candidates:
        if scopes.get(person_id) and kind == "name":
            continue
        if kind == "name" and key in demoted and evidence != "manual":
            continue
        owners.setdefault(key, set()).add(person_id)
    return {key for key, pids in owners.items() if len(pids) == 1}


def _insert_people(
    conn: sqlite3.Connection, identities: dict[str, _Identity], stats: PeopleStats
) -> None:
    """Write people, aliases and shared names.

    People and their addresses are written first, because whether a *name* is
    admitted as an alias depends on how many people end up answering to it -
    which is a property of the whole corpus, not of the identity being written.
    Which person a string names is read back from these rows
    (`PersonResolver.from_index`), not returned from here.
    """
    candidates: list[tuple[int, str, str, str, str]] = []
    addresses: dict[int, list[str]] = {}
    scopes: dict[int, str] = {}

    for root in sorted(identities):
        identity = identities[root]
        origin = (
            "manual"
            if identity.is_manual
            else ("conversation" if identity.is_scoped else "headers")
        )
        cursor = conn.execute(
            """
            INSERT INTO people (key, display_name, address, origin, conversation)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                root,
                _display_name(identity),
                identity.addresses[0] if identity.addresses else "",
                origin,
                identity.conversation,
            ),
        )
        person_id = int(cursor.lastrowid)
        stats.people += 1
        if identity.is_manual:
            stats.manual += 1
        addresses[person_id] = list(identity.addresses)
        scopes[person_id] = identity.conversation
        candidates.extend(_candidate_rows(identity, person_id))

    # Only corpus-wide names can be shared between people: a scoped one names
    # exactly one person inside its conversation by construction.
    demoted = _demoted([c for c in candidates if not scopes.get(c[0])], addresses)
    overridden = {
        key
        for _pid, _value, key, kind, evidence in candidates
        if kind == "name" and evidence == "manual" and key in demoted
    }
    for key, (value, count, domain) in sorted(demoted.items()):
        if key in overridden:
            continue
        conn.execute(
            "INSERT INTO shared_names (normalised, value, owners, domain) VALUES (?, ?, ?, ?)",
            (key, value, count, domain),
        )
    stats.shared_names = len(demoted) - len(overridden)
    stats.demotions_overridden = len(overridden)

    for person_id, value, key, kind, evidence in candidates:
        # A demoted name is not written as an alias, unless people.json named
        # it: that is the override. Header copies on other identities stay
        # unwritten so the override does not re-ambiguate the string.
        if kind == "name" and key in demoted and evidence != "manual":
            continue
        if scopes.get(person_id) and kind == "name":
            # Written so it is visible, but kept out of the corpus-wide map: a
            # display name resolves inside its conversation and nowhere else.
            conn.execute(
                """
                INSERT INTO aliases (person_id, value, normalised, kind, evidence)
                VALUES (?, ?, ?, ?, ?)
                """,
                (person_id, value, key, kind, "conversation"),
            )
            stats.aliases += 1
            continue
        conn.execute(
            """
            INSERT INTO aliases (person_id, value, normalised, kind, evidence)
            VALUES (?, ?, ?, ?, ?)
            """,
            (person_id, value, key, kind, evidence),
        )
        stats.aliases += 1


def _alias_rows(identity: _Identity):
    for address in identity.addresses:
        yield address, "address", "manual" if identity.is_manual else "headers"
    for name in identity.header_names:
        yield name, "name", "headers"
    for name in identity.manual_names:
        yield name, "name", "manual"
    for alias in identity.manual_aliases:
        yield alias, "name", "manual"


def _candidate_rows(
    identity: _Identity, person_id: int
) -> list[tuple[int, str, str, str, str]]:
    """One row per (normalised, kind), preferring people.json evidence.

    A header already carries the same display name the human is trying to
    override. Recording the header first and skipping the duplicate would
    drop the override.
    """
    best: dict[tuple[str, str], tuple[str, str]] = {}
    for value, kind, evidence in _alias_rows(identity):
        key = normalise(value)
        if not key:
            continue
        prev = best.get((key, kind))
        if prev is None or (evidence == "manual" and prev[1] != "manual"):
            best[(key, kind)] = (value, evidence)
    return [
        (person_id, value, key, kind, evidence)
        for (key, kind), (value, evidence) in best.items()
    ]


def _record_mention(
    conn: sqlite3.Connection,
    stats: PeopleStats,
    resolver: PersonResolver,
    *,
    unit_id: int,
    event_id: int | None,
    participant_id: int | None,
    value: str,
    origin: str,
    conversation: str = "",
    address: str = "",
) -> None:
    found = resolver.resolve(value, address=address, conversation=conversation)
    conn.execute(
        """
        INSERT INTO mentions (
            unit_id, event_id, participant_id, value, normalised, origin, person_id, resolution
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            unit_id,
            event_id,
            participant_id,
            value,
            normalise(value),
            origin,
            found.person_id,
            found.resolution,
        ),
    )
    stats.mentions += 1
    _count(stats, found)


def _count(stats: PeopleStats | RecordRoleStats, found: Resolution) -> None:
    if found.person_id is not None:
        stats.resolved += 1
    elif found.resolution == "ambiguous":
        stats.ambiguous += 1
    elif found.resolution == "shared":
        stats.shared += 1
    else:
        stats.unresolved += 1


def resolve_people(conn: sqlite3.Connection, manual: list[ManualPerson]) -> PeopleStats:
    """Build the person model from rows already in the index.

    Runs after the unit walk rather than during it, and reads back out of SQLite
    rather than out of Python state: identity is a property of the *whole*
    corpus - an address seen in the last message names the same person as one
    seen in the first - so it cannot be decided one unit at a time. Read in
    unit order, so a unit rewritten in place (`refresh`) is read where a full
    build reads it.
    """
    conn.row_factory = sqlite3.Row
    stats = PeopleStats()

    participants = conn.execute(
        """
        SELECT p.id AS id, p.unit_id AS unit_id, p.name AS name, p.address AS address,
               u.source_kind AS source_kind, u.conversation AS conversation
        FROM participants p JOIN units u ON u.id = p.unit_id
        ORDER BY p.unit_id, p.id
        """
    ).fetchall()
    identities = _build_identities(participants, manual)
    if manual:
        before = _corpus_unique_keys(_build_identities(participants, []))
        after = _corpus_unique_keys(identities)
        stats.manual_unique_gained = len(after - before)
        stats.manual_unique_lost = len(before - after)
    _insert_people(conn, identities, stats)
    resolver = PersonResolver.from_index(conn)

    for row in participants:
        _record_mention(
            conn,
            stats,
            resolver,
            unit_id=row["unit_id"],
            event_id=None,
            participant_id=row["id"],
            value=row["name"] or row["address"],
            origin="participant",
            conversation=row["conversation"] or "",
            address=row["address"],
        )

    actors = conn.execute(
        """
        SELECT a.actor AS actor, a.event_id AS event_id, e.unit_id AS unit_id,
               u.conversation AS conversation
        FROM event_actors a
        JOIN events e ON e.id = a.event_id
        JOIN units u ON u.id = e.unit_id
        ORDER BY e.unit_id, a.rowid
        """
    ).fetchall()
    for row in actors:
        _record_mention(
            conn,
            stats,
            resolver,
            unit_id=row["unit_id"],
            event_id=row["event_id"],
            participant_id=None,
            value=row["actor"],
            origin="actor",
            conversation=row["conversation"] or "",
            address=row["actor"] if is_address(row["actor"]) else "",
        )

    return stats


#: The tables of parties `resolve_record_roles` resolves: a record's and a passage's.
ROLE_TABLES = ("record_roles", "passage_roles")


def resolve_record_roles(
    conn: sqlite3.Connection,
    resolver: PersonResolver | None = None,
    *,
    table: str = "record_roles",
) -> RecordRoleStats:
    """Resolve every row of a role table by the rule mentions are resolved by.

    Runs after `resolve_people`, whose tables the rule is read from. Fills
    ``normalised`` with the string the rule keyed on - the name, else the
    address, as for a participant - and ``person_id`` and ``resolution``. A
    row's conversation is its unit's, so a chat speaker resolves inside the
    conversation that stated them, exactly as their display name does as a
    mention. Nothing is written to ``mentions``. ``table`` is ``record_roles``
    or ``passage_roles`` (feature 42): both resolve by this one rule, so a
    passage and a record name the same person alike.
    """
    if table not in ROLE_TABLES:
        raise ValueError(f"not a role table: {table!r}")
    resolver = resolver or PersonResolver.from_index(conn)
    stats = RecordRoleStats()
    rows = conn.execute(
        f"""
        SELECT r.id, r.value, r.name, r.address, u.conversation
        FROM {table} r LEFT JOIN units u ON u.id = r.unit_id
        """
    ).fetchall()
    updates: list[tuple[str, int | None, str, int]] = []
    for row_id, value, name, address, conversation in rows:
        stated = name or address or value or ""
        found = resolver.resolve(
            stated, address=address or "", conversation=conversation or ""
        )
        updates.append((normalise(stated), found.person_id, found.resolution, row_id))
        stats.rows += 1
        _count(stats, found)
    conn.executemany(
        f"UPDATE {table} SET normalised = ?, person_id = ?, resolution = ? WHERE id = ?",
        updates,
    )
    return stats


def alias_entries(conn: sqlite3.Connection) -> list[tuple[str, int, str, str, bool]]:
    """Every alias as ``(value, person id, kind, conversation, from people.json)``.

    The shape `analysis.attribution.AliasMatcher` is built from, read the way
    `PersonResolver.from_index` reads it, so the matcher never finds a person
    the resolver would not: corpus-wide aliases from their rows, and each
    conversation's display name off its person, because one that is also a
    demoted header name has no alias row and still names its speaker there.
    """
    corpus_wide = conn.execute(
        """
        SELECT a.value, a.person_id, a.kind, a.evidence = 'manual'
        FROM aliases a JOIN people p ON p.id = a.person_id
        WHERE p.conversation = ''
        ORDER BY a.id
        """
    ).fetchall()
    scoped = conn.execute(
        "SELECT display_name, id, conversation FROM people WHERE conversation <> '' ORDER BY id"
    ).fetchall()
    return [
        *(
            (value, person_id, kind, "", bool(manual))
            for value, person_id, kind, manual in corpus_wide
        ),
        *(
            (name, person_id, "name", conversation, False)
            for name, person_id, conversation in scoped
        ),
    ]


def shared_name_keys(conn: sqlite3.Connection) -> set[str]:
    """The normalised strings ``shared_names`` lists: names that name no one person."""
    return {key for (key,) in conn.execute("SELECT normalised FROM shared_names")}
