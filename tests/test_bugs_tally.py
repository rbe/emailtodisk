"""L14: the bug tracker's tally matches the area files.

The README has claimed 38, 39 and 46 against a table that showed something
else. Recount from the ``**Severity:**`` / ``**Status:**`` lines and compare
to both tables, so a third wrong number cannot sit above the command that
refutes it.
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path
import re

BUGS = Path(__file__).resolve().parent.parent / "docs" / "bugs"
AREA_FILES = (
    "export.md",
    "extraction.md",
    "analysis.md",
    "llm.md",
    "config-cli.md",
    "translator.md",
    "index-and-chat.md",
)

HEADING = re.compile(r"^####\s+\d+\.\s+", re.MULTILINE)
SEVERITY = re.compile(
    r"^\*\*Severity:\*\*\s*(Critical|High|Medium|Low)", re.MULTILINE
)
# Status often shares the Severity line: ``**Severity:** High · **Status:** Fixed``.
STATUS = re.compile(r"\*\*Status:\*\*\s*(.+)$", re.MULTILINE)

AREA_ROW = re.compile(
    r"^\| [^|]+ \| \[`[^`]+`\]\((?P<file>[^)]+)\) \| "
    r"(?P<open>\d+) \| (?P<partial>\d+) \| (?P<fixed>\d+) \| "
    r"(?P<closed>\d+) \| \*\*(?P<total>\d+)\*\* \|",
    re.MULTILINE,
)
SUMMARY_ROW = re.compile(
    r"^\| \*\*(?P<label>[^*]+)\*\* \| "
    r"(?P<critical>\d+) \| (?P<high>\d+) \| (?P<medium>\d+) \| "
    r"(?P<low>\d+) \| \*\*(?P<total>\d+)\*\* \|",
    re.MULTILINE,
)


def _status_bucket(raw: str) -> str:
    text = raw.strip()
    if text.startswith("Partially fixed"):
        return "Partially fixed"
    if text.startswith("Open"):
        return "Open"
    if "Closed by decision" in text:
        return "Closed by decision"
    if text.startswith("Closed"):
        return "Closed, not observed"
    if text.startswith("Fixed"):
        return "Fixed"
    raise AssertionError(f"unrecognised status {raw!r}")


def parse_area(path: Path) -> list[tuple[str, str]]:
    """``(severity, status-bucket)`` for every numbered entry in one file."""
    text = path.read_text(encoding="utf-8")
    headings = list(HEADING.finditer(text))
    rows: list[tuple[str, str]] = []
    for index, heading in enumerate(headings):
        end = headings[index + 1].start() if index + 1 < len(headings) else len(text)
        block = text[heading.start() : end]
        severity_match = SEVERITY.search(block)
        status_match = STATUS.search(block)
        assert severity_match, f"{path.name}: entry has no Severity line:\n{block[:200]}"
        assert status_match, f"{path.name}: entry has no Status line:\n{block[:200]}"
        rows.append((severity_match.group(1), _status_bucket(status_match.group(1))))
    return rows


def recount() -> dict[str, list[tuple[str, str]]]:
    return {name: parse_area(BUGS / name) for name in AREA_FILES}


def test_every_area_file_is_in_the_index():
    readme = (BUGS / "README.md").read_text(encoding="utf-8")
    listed = {match.group("file") for match in AREA_ROW.finditer(readme)}
    assert listed == set(AREA_FILES)


def test_area_table_matches_the_files():
    readme = (BUGS / "README.md").read_text(encoding="utf-8")
    by_file = recount()
    for match in AREA_ROW.finditer(readme):
        rows = by_file[match.group("file")]
        statuses = Counter(status for _, status in rows)
        closed = statuses["Closed by decision"] + statuses["Closed, not observed"]
        assert int(match.group("open")) == statuses["Open"], match.group("file")
        assert int(match.group("partial")) == statuses["Partially fixed"], match.group("file")
        assert int(match.group("fixed")) == statuses["Fixed"], match.group("file")
        assert int(match.group("closed")) == closed, match.group("file")
        assert int(match.group("total")) == len(rows), match.group("file")


def test_summary_table_matches_the_files():
    readme = (BUGS / "README.md").read_text(encoding="utf-8")
    all_rows = [row for rows in recount().values() for row in rows]
    # status -> severity -> count
    matrix: dict[str, Counter] = {}
    for severity, status in all_rows:
        matrix.setdefault(status, Counter())[severity] += 1
    matrix["Total"] = Counter(severity for severity, _ in all_rows)

    expected_labels = (
        "Open",
        "Partially fixed",
        "Fixed",
        "Closed, not observed",
        "Closed by decision",
        "Total",
    )
    table: dict[str, re.Match[str]] = {}
    for match in SUMMARY_ROW.finditer(readme):
        label = match.group("label")
        assert label not in table, f"Summary row {label!r} appears twice"
        table[label] = match
    missing = [label for label in expected_labels if label not in table]
    assert not missing, f"Summary table has no row for {missing}"

    # Every expected row is checked, including one whose status has no entries
    # (the recount is then all zeros, not "skip the row").
    for label in expected_labels:
        match = table[label]
        counts = matrix.get(label, Counter())
        cells = (
            ("Critical", "critical", counts["Critical"]),
            ("High", "high", counts["High"]),
            ("Medium", "medium", counts["Medium"]),
            ("Low", "low", counts["Low"]),
            ("total", "total", sum(counts.values())),
        )
        for column, group, expected in cells:
            shown = int(match.group(group))
            assert shown == expected, (
                f"Summary row {label!r}, column {column}: "
                f"table says {shown}, the area files count {expected}"
            )


def test_the_prose_tally_matches_the_files():
    """The sentence above the grep command is the one that has been wrong."""
    readme = (BUGS / "README.md").read_text(encoding="utf-8")
    rows = [row for entries in recount().values() for row in entries]
    statuses = Counter(status for _, status in rows)
    severities = Counter(severity for severity, _ in rows)
    closed = statuses["Closed by decision"] + statuses["Closed, not observed"]
    assert f"**{len(rows)}** entries" in readme
    assert f"**{statuses['Open']}** Open" in readme
    assert f"**{statuses['Partially fixed']}** Partially fixed" in readme
    assert f"**{statuses['Fixed']}** Fixed" in readme
    assert f"**{closed}** Closed" in readme
    assert f"{severities['Critical']} Critical" in readme
    assert f"{severities['High']} High" in readme
    assert f"{severities['Medium']} Medium" in readme
    assert f"{severities['Low']} Low" in readme
