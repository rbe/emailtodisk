"""A document may open with a block the model reads and must not extract from.

Feature 13 carried the previous burst's tail into the next unit so "wie
besprochen" stays readable, and marked it - advisory only, because the
extraction prompt wrapped the whole document in the markers rule 1 restricts
extraction to. These tests are about the boundary being real now, and about the
two ways lifting it could go wrong: dropping the context, or promoting it.
"""

from __future__ import annotations

from email_to_disk.analysis.analyzers.structured import (
    build_extraction_prompt,
    chunk_prompts,
)
from email_to_disk.analysis.context_block import (
    CONTEXT_BEGIN,
    CONTEXT_END,
    split_context,
)


class Ctx:
    subject = "Chat"
    sent_at = "2018-11-21T16:17:00"
    date_str = ""
    sender = ""
    recipients = ()

    def __init__(self, documents=None):
        self._documents = documents or {}

    def source_documents(self):
        return self._documents


def document(context_lines: list[str], body_lines: list[str]) -> str:
    return "\n".join([CONTEXT_BEGIN, *context_lines, CONTEXT_END, *body_lines])


# ---------------------------------------------------------------------------
# Splitting
# ---------------------------------------------------------------------------


def test_a_marked_block_is_lifted_and_the_body_is_left_whole():
    """id: ADR-0007"""
    context, body = split_context(document(["earlier line"], ["later line"]))

    assert context == "earlier line"
    assert body == "later line"


def test_a_document_with_no_block_is_untouched():
    """id: ADR-0007"""
    text = "just a message\nand another line"

    assert split_context(text) == ("", text)


def test_an_unclosed_block_is_left_entirely_alone():
    """id: ADR-0007"""
    text = f"{CONTEXT_BEGIN}\nearlier line\nno end marker here"

    # Treating everything after an unmatched marker as unextractable would
    # silently drop real records, which is worse than the duplicate it prevents.
    assert split_context(text) == ("", text)


def test_a_heading_above_the_block_survives():
    """id: ADR-0007"""
    text = "# WhatsApp mit N\n" + document(["earlier"], ["later"])

    context, body = split_context(text)

    assert context == "earlier"
    assert body == "# WhatsApp mit N\nlater"


# ---------------------------------------------------------------------------
# In the prompt
# ---------------------------------------------------------------------------


def test_the_context_sits_outside_the_extraction_markers():
    """id: ADR-0007"""
    prompt = build_extraction_prompt(
        Ctx(),
        "message_body.txt",
        document(["[16:14] R: Paket?"], ["[16:17] N: Ich auch nicht"]),
    )

    extractable = prompt.split("--- BEGIN message_body.txt ---")[1]
    assert "Paket?" not in extractable
    assert "Ich auch nicht" in extractable
    # Given, not withheld: the reference it exists to resolve needs it.
    assert "Paket?" in prompt
    assert "Extract NOTHING from it" in prompt


def test_a_document_with_no_context_gets_no_section():
    """id: ADR-0007"""
    prompt = build_extraction_prompt(Ctx(), "message_body.txt", "an ordinary mail body")

    assert "EARLIER CONTEXT" not in prompt
    assert "an ordinary mail body" in prompt


def test_every_chunk_of_a_long_document_carries_the_context(settings_for, tmp_path):
    """A chunk boundary must not promote unextractable text to extractable.

    Split after chunking, `split_text` would cut the block in two and a later
    chunk would arrive holding its tail with no marker on it.

    id: ADR-0007
    """
    body = "\n".join(
        f"[2018-11-21 16:{i:02d}] N: eine Zeile mit etwas Text und noch mehr Text {i}"
        for i in range(4000)
    )
    text = document(["[2018-11-21 15:00] R: die fruehere Nachricht"], [body])
    settings = settings_for(
        tmp_path,
        **{
            "llm.num_ctx": 8192,
            "analysis.response_reserve_tokens": 1024,
            "analysis.prompt_overhead_tokens": 200,
        },
    )

    built = chunk_prompts(Ctx({"message_body.txt": text}), settings)

    prompts = built[0][1]
    assert len(prompts) > 1, "this test needs a document that actually chunks"
    for prompt in prompts:
        assert "die fruehere Nachricht" in prompt
        extractable = prompt.split("--- BEGIN message_body.txt ---")[1]
        assert "die fruehere Nachricht" not in extractable


def test_a_chunk_plus_its_context_fits_the_window(settings_for, tmp_path):
    """The body used to fill the whole budget; the context was then attached
    on top. Ollama does not refuse an over-long prompt — it shifts the window,
    so the loss lands on the system prompt.

    id: ADR-0007
    """
    from email_to_disk.analysis.analyzers.structured import (
        context_overhead_tokens,
        system_prompt_for,
    )
    from email_to_disk.llm.chunking import estimate_tokens

    body = "\n".join(
        f"[2018-11-21 16:{i:02d}] N: eine Zeile mit etwas Text und noch mehr Text {i}"
        for i in range(4000)
    )
    context = "x" * 1100
    text = document([context], [body])
    settings = settings_for(
        tmp_path,
        **{
            "llm.num_ctx": 8192,
            "llm.num_predict": 1024,
            "analysis.response_reserve_tokens": 1024,
            "analysis.prompt_overhead_tokens": 200,
        },
    )

    built = chunk_prompts(Ctx({"message_body.txt": text}), settings)
    prompts = built[0][1]
    assert prompts
    system = system_prompt_for(settings)
    reserve = settings.analysis.response_reserve_tokens
    for prompt in prompts:
        used = estimate_tokens(system) + estimate_tokens(prompt) + reserve
        assert used <= settings.llm.num_ctx, (
            f"prompt plus reserve is {used} tokens against num_ctx {settings.llm.num_ctx}"
        )
    assert context_overhead_tokens(context) > 0


# ---------------------------------------------------------------------------
# A marker is a line of its own, never words inside a message
# ---------------------------------------------------------------------------

from datetime import datetime, timedelta  # noqa: E402

import pytest  # noqa: E402

from email_to_disk.acquire.chat.importer import render_segment  # noqa: E402
from email_to_disk.acquire.chat.messages import ChatMessage  # noqa: E402
from email_to_disk.acquire.chat.segmentation import Segment  # noqa: E402
from email_to_disk.analysis.context_block import context_bounds  # noqa: E402
from email_to_disk.archive.chat_spans import chat_spans  # noqa: E402


def split_context_before_lines(text: str) -> tuple[str, str]:
    """``split_context`` as it was before it read markers by line: a frozen copy."""
    if not text.startswith(CONTEXT_BEGIN) and CONTEXT_BEGIN not in text[:2000]:
        return "", text
    begin = text.find(CONTEXT_BEGIN)
    if begin == -1:
        return "", text
    end = text.find(CONTEXT_END, begin)
    if end == -1:
        return "", text
    context = text[begin + len(CONTEXT_BEGIN) : end].strip("\n")
    before = text[:begin].rstrip("\n")
    after = text[end + len(CONTEXT_END) :].lstrip("\n")
    body = f"{before}\n{after}" if before else after
    return context, body


START = datetime(2024, 3, 12, 9, 0)


def message(minute: int, sender: str, text: str) -> ChatMessage:
    return ChatMessage(
        sent_at=START + timedelta(minutes=minute), sender=sender, text=text
    )


def body(messages, context=(), conversation="Anna", index=2) -> str:
    return render_segment(
        conversation, Segment(messages=tuple(messages), context=tuple(context)), index
    )


ORDINARY = [
    body([message(60, "Bob", "Ist raus")], [message(0, "Anna", "Rechnung?")]),
    body(
        [
            message(60, "Bob", "eins\nzwei"),
            message(61, "", "Anna joined"),
            message(62, "Anna", ""),
        ],
        [message(0, "Anna", "a\n# b"), message(1, "Ralf", "c")],
        conversation="Gruppe mit Hinweis",
    ),
    body([message(60, "Bob", "kein Kontext")], index=1),
    body([message(60, "Bob", "x")], [message(0, "Anna", "y")], conversation="x" * 1980),
    body([message(60, "Bob", "x")], [message(0, "Anna", "y")], conversation="x" * 2100),
]


@pytest.mark.parametrize("text", ORDINARY, ids=range(len(ORDINARY)))
def test_a_body_render_segment_writes_splits_exactly_as_before(text):
    """id: ADR-0007"""
    assert split_context(text) == split_context_before_lines(text)


def test_the_pinned_body_lifts_its_context_and_nothing_else():
    """id: ADR-0007"""
    context, rest = split_context(ORDINARY[0])

    assert context == "[2024-03-12 09:00] Anna: Rechnung?"
    assert (
        rest
        == "# Anna\n# Segment 2: 2024-03-12 10:00 to 2024-03-12 10:00\n[2024-03-12 10:00] Bob: Ist raus\n"
    )


MID_LINE = f"siehe {CONTEXT_BEGIN} und dann {CONTEXT_END} fertig"
OWN_LINES = f"Kopiert:\n{CONTEXT_BEGIN}\nalter Text\n{CONTEXT_END}\nEnde"


@pytest.mark.parametrize("words", [MID_LINE, OWN_LINES], ids=["mid-line", "own-lines"])
def test_markers_in_a_message_of_a_burst_without_context_lift_nothing(words):
    """id: ADR-0007"""
    text = body([message(60, "Anna", words), message(61, "Bob", "ok")], index=1)

    assert split_context_before_lines(text) != ("", text), "the defect this pins"
    assert split_context(text) == ("", text)
    assert context_bounds(text) is None
    assert not any(span.reference_only for span in chat_spans(text))


@pytest.mark.parametrize(
    "words",
    [f"siehe {CONTEXT_END} und", f"Kopiert:\n{CONTEXT_END}\nnoch"],
    ids=["mid-line", "own-line"],
)
def test_an_end_marker_in_a_context_message_does_not_end_the_context(words):
    """id: ADR-0007"""
    earlier = [message(0, "Anna", words), message(1, "Ralf", "danach")]
    text = body([message(60, "Bob", "jetzt")], earlier)

    context, rest = split_context(text)

    assert split_context_before_lines(text)[0] != context, "the defect this pins"
    assert "danach" in context and "danach" not in rest
    assert "jetzt" in rest and "jetzt" not in context
    lifted = "".join(span.text for span in chat_spans(text) if span.reference_only)
    assert lifted.strip("\n") == context


def test_the_model_is_not_told_it_may_extract_the_rest_of_the_context():
    """id: ADR-0007"""
    earlier = [
        message(0, "Anna", f"siehe {CONTEXT_END} und"),
        message(1, "Ralf", "Paket bezahlt"),
    ]
    text = body([message(60, "Bob", "Ich auch nicht")], earlier)

    prompt = build_extraction_prompt(Ctx(), "message_body.txt", text)

    extractable = prompt.split("--- BEGIN message_body.txt ---")[1]
    assert "Paket bezahlt" in prompt
    assert "Paket bezahlt" not in extractable
    assert "Ich auch nicht" in extractable


@pytest.mark.parametrize(
    "line, counts",
    [
        (CONTEXT_END, True),
        (f"{CONTEXT_END}  ", True),
        (f"{CONTEXT_END}\r", True),
        (f"\\{CONTEXT_END}", False),
        (f" {CONTEXT_END}", False),
        (f"{CONTEXT_END} x", False),
    ],
)
def test_what_counts_as_a_marker_line(line, counts):
    """id: ADR-0007"""
    text = f"# Anna\n\n{CONTEXT_BEGIN}\nfrüher\n{line}\njetzt\n"

    assert (context_bounds(text) is not None) is counts
