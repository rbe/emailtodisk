import pytest

from email_to_disk.llm import chunking as chunking_mod
from email_to_disk.llm.chunking import (
    compute_chunk_budget,
    estimate_tokens,
    map_reduce,
    reduce_all,
    split_text,
)


class TestEstimateTokens:
    def test_empty_text_is_zero_tokens(self):
        """id: ADR-0011"""
        assert estimate_tokens("") == 0

    def test_uses_default_four_chars_per_token(self):
        """id: ADR-0011"""
        assert estimate_tokens("a" * 40) == 10

    def test_rounds_up_so_short_text_never_costs_zero(self):
        """id: ADR-0011"""
        assert estimate_tokens("a") == 1

    def test_custom_chars_per_token_is_respected(self):
        """id: ADR-0011"""
        assert estimate_tokens("a" * 30, chars_per_token=3.0) == 10


class TestComputeChunkBudget:
    def test_budget_subtracts_overhead_and_reserve(self):
        """id: ADR-0011"""
        budget = compute_chunk_budget(
            num_ctx=8192,
            system_prompt="",
            prompt_overhead_tokens=200,
            response_reserve_tokens=1024,
        )
        assert budget == 8192 - 200 - 1024

    def test_system_prompt_length_reduces_budget(self):
        """id: ADR-0011"""
        no_sys = compute_chunk_budget(num_ctx=8192, system_prompt="")
        with_sys = compute_chunk_budget(num_ctx=8192, system_prompt="x" * 400)
        assert with_sys < no_sys

    def test_extra_input_tokens_reduce_the_budget(self):
        """A carried-context block is attached after the body is split. If it
        is not subtracted, the first kilobyte of context is free and the rest
        overflows the window.

        id: ADR-0011
        """
        bare = compute_chunk_budget(num_ctx=8192, system_prompt="")
        with_ctx = compute_chunk_budget(
            num_ctx=8192, system_prompt="", extra_input_tokens=300
        )
        assert with_ctx == bare - 300

    def test_too_small_num_ctx_raises(self):
        """id: ADR-0011"""
        with pytest.raises(ValueError):
            compute_chunk_budget(
                num_ctx=100, prompt_overhead_tokens=200, response_reserve_tokens=1024
            )


class TestSplitText:
    def test_empty_text_returns_no_chunks(self):
        """id: ADR-0011"""
        assert split_text("", budget_tokens=100) == []
        assert split_text("   \n  ", budget_tokens=100) == []

    def test_text_under_budget_is_a_single_chunk(self):
        """id: ADR-0011"""
        text = "Short paragraph that easily fits."
        assert split_text(text, budget_tokens=1000) == [text]

    def test_splits_on_paragraph_boundaries_not_mid_word(self):
        """id: ADR-0011"""
        paragraphs = [f"Paragraph {i} " + ("word " * 20) for i in range(10)]
        text = "\n\n".join(paragraphs)
        # budget_tokens * 4 chars/token as the char budget; pick something smaller than the whole text
        # but bigger than a single paragraph so we get multiple, cleanly-bounded chunks.
        para_chars = len(paragraphs[0])
        budget_tokens = int((para_chars * 2.5) / 4)

        chunks = split_text(text, budget_tokens=budget_tokens)

        assert len(chunks) > 1
        stripped_paragraphs = [p.strip() for p in paragraphs]
        for chunk in chunks:
            assert (
                len(chunk) <= budget_tokens * 4 + 1
            )  # small slack for join separators
            # No chunk should start or end mid-word (paragraphs are whole "Paragraph N ...word" units).
            # Outer whitespace of a chunk (and hence its last paragraph) is trimmed by split_text,
            # so compare on stripped text.
            for para in chunk.split("\n\n"):
                assert para.strip() in stripped_paragraphs

    def test_reassembling_chunks_without_overlap_preserves_all_paragraphs(self):
        """id: ADR-0011"""
        paragraphs = [f"Para{i}: " + ("lorem ipsum " * 15) for i in range(8)]
        text = "\n\n".join(paragraphs)
        budget_tokens = int((len(paragraphs[0]) * 2) / 4)

        chunks = split_text(text, budget_tokens=budget_tokens, overlap_tokens=0)

        recovered = []
        for chunk in chunks:
            recovered.extend(chunk.split("\n\n"))
        # Outer whitespace of each chunk (and hence its last paragraph) is trimmed by
        # split_text, so compare on stripped text rather than exact original spacing.
        assert [r.strip() for r in recovered] == [p.strip() for p in paragraphs]

    def test_overlap_repeats_tail_of_previous_chunk_at_next_start(self):
        """id: ADR-0011"""
        paragraphs = [
            f"Paragraph number {i} with some extra padding text here."
            for i in range(12)
        ]
        text = "\n\n".join(paragraphs)
        budget_tokens = int((len(paragraphs[0]) * 3) / 4)
        overlap_tokens = int(len(paragraphs[0]) / 4)

        chunks = split_text(
            text, budget_tokens=budget_tokens, overlap_tokens=overlap_tokens
        )

        assert len(chunks) > 1
        for prev_chunk, next_chunk in zip(chunks, chunks[1:]):
            tail = prev_chunk[-overlap_tokens * 4 :]
            # The next chunk should start with some meaningful suffix of the previous chunk's tail
            # (snapped to a clean word boundary), not be totally disjoint from it.
            assert (
                next_chunk[: len(tail)] in tail
                or tail.endswith(next_chunk[: len(tail)])
                or (next_chunk.split(" ")[0] in tail)
            )

    def test_keeps_a_fenced_code_block_whole_when_it_fits(self):
        """id: ADR-0011"""
        code_block = (
            "```python\n" + "\n".join(f"line_{i} = {i}" for i in range(40)) + "\n```"
        )
        text = (
            "Intro paragraph.\n\n"
            + code_block
            + "\n\nOutro paragraph with more words here."
        )

        # Budget comfortably larger than the block: atomicity costs nothing here.
        chunks = split_text(text, budget_tokens=len(code_block))

        fence_chunks = [c for c in chunks if "```" in c]
        assert len(fence_chunks) == 1
        assert fence_chunks[0].count("```") == 2
        assert code_block in fence_chunks[0]

    def test_keeps_a_markdown_table_whole_when_it_fits(self):
        """id: ADR-0011"""
        header = "| Col A | Col B |"
        sep = "|---|---|"
        rows = [f"| value {i} | other {i} |" for i in range(20)]
        table = "\n".join([header, sep, *rows])
        text = "Some intro text.\n\n" + table + "\n\nSome outro text."

        chunks = split_text(text, budget_tokens=len(table))

        table_chunks = [c for c in chunks if header in c]
        assert len(table_chunks) == 1
        for row in rows:
            assert row in table_chunks[0]

    def test_an_oversized_fence_or_table_is_split_rather_than_blowing_the_budget(self):
        """Atomicity is a preference; staying inside the context window is not.

        These two cases used to be exempted from splitting entirely, so a code
        fence or a line-item table larger than the budget was handed to the
        model whole - several times its context window, which the runtime
        truncates in silence.

        id: ADR-0011
        """
        code_block = (
            "```python\n" + "\n".join(f"line_{i} = {i}" for i in range(40)) + "\n```"
        )
        table = "\n".join(
            [
                "| Col A | Col B |",
                "|---|---|",
                *[f"| value {i} | other {i} |" for i in range(20)],
            ]
        )

        for atomic in (code_block, table):
            budget_tokens = 30  # ~120 chars, far smaller than either block
            chunks = split_text(f"Intro.\n\n{atomic}\n\nOutro.", budget_tokens)

            assert len(chunks) > 1
            for chunk in chunks:
                assert len(chunk) <= budget_tokens * 4

    def test_oversized_single_paragraph_falls_back_to_sentence_split(self):
        """id: ADR-0011"""
        sentences = [
            f"This is sentence number {i} in a very long paragraph." for i in range(30)
        ]
        text = " ".join(sentences)

        chunks = split_text(text, budget_tokens=40)

        assert len(chunks) > 1
        for chunk in chunks:
            # Each chunk boundary should land on a sentence end, not mid-sentence.
            assert chunk.strip().endswith(".") or chunk == chunks[-1]

    def test_hard_wrap_last_resort_for_unsplittable_text(self):
        """id: ADR-0011"""
        text = "x" * 1000  # one giant token-less blob: no paragraphs, no sentences
        chunks = split_text(text, budget_tokens=10)  # 40 chars budget

        assert len(chunks) > 1
        assert "".join(chunks) == text
        for chunk in chunks[:-1]:
            assert len(chunk) == 40


class TestBudgetPostCondition:
    """Every chunk is within budget, for every input. No exceptions.

    Tested as a property over generated documents rather than as a list of the
    shapes that once broke it, because the failure is silent: an over-budget
    prompt is truncated by the runtime, not rejected, so the document's tail
    contributes nothing while the summary still looks complete. A test that
    pinned only the known-bad shapes would let the next one through.
    """

    # Building blocks chosen to include everything that once bypassed splitting.
    PIECES = [
        "Ein ganz gewoehnlicher Absatz mit mehreren Saetzen. " * 12,
        "```",  # a stray, never-closed fence
        "~~~",
        "```python\n"
        + "\n".join(f"line_{i} = {i} " + "y" * 60 for i in range(40))
        + "\n```",
        "\n".join(
            "| " + " | ".join("c" * 30 for _ in range(6)) + " |" for _ in range(60)
        ),
        "z" * 6000,  # one enormous unbreakable "word"
        "no sentence punctuation at all just words " * 40,
    ]

    @pytest.mark.parametrize("budget_tokens", [8, 16, 50, 200, 1000])
    @pytest.mark.parametrize("overlap_tokens", [0, 8, 64])
    def test_no_chunk_ever_exceeds_the_budget(self, budget_tokens, overlap_tokens):
        """id: ADR-0011"""
        budget_chars = budget_tokens * 4
        # Every rotation, so each block shape is exercised first, last and in
        # the middle - a stray fence's damage depends on what follows it.
        for start in range(len(self.PIECES)):
            rotated = self.PIECES[start:] + self.PIECES[:start]
            text = "\n\n".join(rotated)

            for chunk in split_text(text, budget_tokens, overlap_tokens=overlap_tokens):
                assert len(chunk) <= budget_chars

    def test_a_stray_fence_cannot_swallow_the_rest_of_the_document(self):
        """The whole tail must still reach the model, in budget-sized pieces.

        id: ADR-0011
        """
        body = "\n\n".join(
            f"MARKER-{i:04d} ein Absatz mit etwas Text darin." for i in range(120)
        )
        with_fence = "```\n" + body  # one unterminated fence at the very top

        chunks = split_text(with_fence, budget_tokens=200)

        rejoined = "".join(chunks)
        assert [i for i in range(120) if f"MARKER-{i:04d}" not in rejoined] == []
        for chunk in chunks:
            assert len(chunk) <= 200 * 4

    def test_an_overlap_cannot_push_a_chunk_over_the_budget(self):
        """The overlap is seeded before the first segment of a chunk is measured.

        id: ADR-0011
        """
        text = "\n\n".join(f"Absatz {i}. " + "wort " * 30 for i in range(40))

        for budget_tokens in (20, 40, 80):
            chunks = split_text(text, budget_tokens, overlap_tokens=budget_tokens // 2)
            for chunk in chunks:
                assert len(chunk) <= budget_tokens * 4

    def test_packing_does_not_need_enforce_to_keep_seeded_overlap_in_budget(
        self, monkeypatch
    ):
        """A flush used to seed overlap and append the next segment without
        re-checking. `_enforce_budget` split the overflow afterwards. Packing
        itself must not assemble it — disable the backstop so that is the
        thing under test.

        id: ADR-0011
        """
        monkeypatch.setattr(
            chunking_mod, "_enforce_budget", lambda chunks, budget: chunks
        )

        budget_tokens = 30  # 120 chars
        overlap_tokens = 20  # 80 chars
        first = "FIRST-" + ("a" * 94)  # 100
        second = "SECOND-" + ("b" * 93)  # 100
        chunks = split_text(
            first + "\n\n" + second,
            budget_tokens,
            overlap_tokens=overlap_tokens,
        )
        budget_chars = budget_tokens * 4
        assert chunks
        for chunk in chunks:
            assert len(chunk) <= budget_chars
        assert any(chunk.startswith("SECOND-") for chunk in chunks)


class TestReduceAll:
    def test_single_item_short_circuits_without_calling_reduce_fn(self):
        """id: ADR-0011"""
        calls = []
        result = reduce_all(
            ["only"], lambda items: calls.append(items) or "-".join(items)
        )
        assert result == "only"
        assert calls == []

    def test_empty_items_calls_reduce_fn_with_empty_list(self):
        """id: ADR-0011"""
        result = reduce_all([], lambda items: "empty" if not items else "-".join(items))
        assert result == "empty"

    def test_flat_reduce_without_budget(self):
        """id: ADR-0011"""
        result = reduce_all(["a", "b", "c"], lambda items: "".join(items))
        assert result == "abc"

    def test_recursive_reduce_batches_by_size_then_merges_partials(self):
        """id: ADR-0011"""
        items = list(
            range(1, 9)
        )  # sizes 1..8, budget 10 -> multiple batches, then merged again
        calls = []

        def reduce_fn(batch: list[int]) -> int:
            calls.append(list(batch))
            return sum(batch)

        result = reduce_all(items, reduce_fn, budget=10, size_fn=lambda x: x)

        assert result == sum(items)
        assert len(calls) > 1  # actually recursed through multiple batches

    def test_pluggable_merge_for_list_valued_records(self):
        """Simulates the later-wave use case: typed records merged as lists, not strings.

        id: ADR-0011
        """
        record_batches = [["fact1"], ["fact2", "fact3"], ["fact4"]]

        def merge(batches: list[list[str]]) -> list[str]:
            merged: list[str] = []
            for batch in batches:
                merged.extend(batch)
            return merged

        result = reduce_all(record_batches, merge)
        assert result == ["fact1", "fact2", "fact3", "fact4"]

    def test_no_progress_guard_avoids_infinite_recursion(self):
        # Every item's size alone exceeds budget, so batching can't group anything -
        # reduce_all must still terminate instead of looping forever.
        """id: ADR-0011"""
        items = [100, 200, 300]
        result = reduce_all(
            items, lambda batch: sum(batch), budget=10, size_fn=lambda x: x
        )
        assert result == sum(items)


class TestMapReduce:
    def test_maps_then_reduces(self):
        """id: ADR-0011"""
        chunks = ["a", "bb", "ccc"]
        result = map_reduce(chunks, map_fn=len, reduce_fn=sum)
        assert result == 1 + 2 + 3

    def test_map_reduce_with_budget_recurses(self):
        """id: ADR-0011"""
        chunks = [str(i) for i in range(10)]

        def map_fn(chunk: str) -> list[str]:
            return [f"record-{chunk}"]

        def reduce_fn(batches: list[list[str]]) -> list[str]:
            merged: list[str] = []
            for batch in batches:
                merged.extend(batch)
            return merged

        result = map_reduce(
            chunks, map_fn=map_fn, reduce_fn=reduce_fn, budget=2, size_fn=len
        )

        assert sorted(result) == sorted(f"record-{c}" for c in chunks)
