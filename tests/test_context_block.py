"""A document may open with a block the model reads and must not extract from.

Feature 13 carried the previous burst's tail into the next unit so "wie
besprochen" stays readable, and marked it - advisory only, because the
extraction prompt wrapped the whole document in the markers rule 1 restricts
extraction to. These tests are about the boundary being real now, and about the
two ways lifting it could go wrong: dropping the context, or promoting it.
"""

from __future__ import annotations

from email_to_disk.analysis.analyzers.structured import build_extraction_prompt, chunk_prompts
from email_to_disk.analysis.context_block import CONTEXT_BEGIN, CONTEXT_END, split_context


class Ctx:
    subject = "Chat"
    sent_at = "2018-11-21T16:17:00"
    date_str = ""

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
    context, body = split_context(document(["earlier line"], ["later line"]))

    assert context == "earlier line"
    assert body == "later line"


def test_a_document_with_no_block_is_untouched():
    text = "just a message\nand another line"

    assert split_context(text) == ("", text)


def test_an_unclosed_block_is_left_entirely_alone():
    text = f"{CONTEXT_BEGIN}\nearlier line\nno end marker here"

    # Treating everything after an unmatched marker as unextractable would
    # silently drop real records, which is worse than the duplicate it prevents.
    assert split_context(text) == ("", text)


def test_a_heading_above_the_block_survives():
    text = "# WhatsApp mit N\n" + document(["earlier"], ["later"])

    context, body = split_context(text)

    assert context == "earlier"
    assert body == "# WhatsApp mit N\nlater"


# ---------------------------------------------------------------------------
# In the prompt
# ---------------------------------------------------------------------------


def test_the_context_sits_outside_the_extraction_markers():
    prompt = build_extraction_prompt(
        Ctx(), "message_body.txt", document(["[16:14] R: Paket?"], ["[16:17] N: Ich auch nicht"])
    )

    extractable = prompt.split("--- BEGIN message_body.txt ---")[1]
    assert "Paket?" not in extractable
    assert "Ich auch nicht" in extractable
    # Given, not withheld: the reference it exists to resolve needs it.
    assert "Paket?" in prompt
    assert "Extract NOTHING from it" in prompt


def test_a_document_with_no_context_gets_no_section():
    prompt = build_extraction_prompt(Ctx(), "message_body.txt", "an ordinary mail body")

    assert "EARLIER CONTEXT" not in prompt
    assert "an ordinary mail body" in prompt


def test_every_chunk_of_a_long_document_carries_the_context(settings_for, tmp_path):
    """A chunk boundary must not promote unextractable text to extractable.

    Split after chunking, `split_text` would cut the block in two and a later
    chunk would arrive holding its tail with no marker on it.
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
    so the loss lands on the system prompt."""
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
