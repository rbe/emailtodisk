"""Option wiring for every `corpus` command: shared flag groups and one `_wire_<command>` function each."""

import argparse
from collections.abc import Callable

from email_to_disk.analysis.schema import VerificationGrade
from email_to_disk.analysis.correct import add_arguments as add_correct_arguments
from email_to_disk.analysis.explain import MAX_EXPLAIN
from email_to_disk.archive.annotations import OUTCOMES as ANNOTATION_OUTCOMES
from email_to_disk.archive.storage import BODY_FILENAME
from email_to_disk.archive.units import REGISTERS, UnitKind
from email_to_disk.convert.edit_options import add_edit_options
from email_to_disk.index import form_hits
from email_to_disk.llm.factory import PROVIDER_REGISTRY
from email_to_disk.serve.bind import DEFAULT_PORT, IMAGE_PORT
from email_to_disk.settings import DEFAULT_CONFIG_FILE


# Option groups, and which commands actually use each one.
#
# Every command used to advertise every flag, because one shared parent parser
# was attached to all of them. That made `threads -h` list --model, --num-ctx,
# --temperature, --seed, --ocr-lang, --strategy, --min-confidence, --inplace
# and --retry-failed - nine options with no effect on it - and buried the three
# that do. Help output that lies about what a command accepts is worse than
# terse help: it is the CLI's own documentation, and a reader has no way to
# tell the working flags from the decorative ones.
#
# All flags still default to None so an unset one never clobbers config.json
# (see settings.build_overrides), and build_overrides skips attributes that are
# absent entirely - which is what makes per-command option sets safe.


def _add_output_dir(parser: argparse.ArgumentParser) -> None:
    # ``--dir`` is the former spelling and keeps working; the dest stays `dir`
    # so CLI_ARG_MAPPING and every caller reading args.dir are untouched.
    parser.add_argument(
        "--archive-dir",
        "--dir",
        dest="dir",
        type=str,
        default=None,
        help="The archive this pipeline owns: where units are written and analysed",
    )


def _add_verbose(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        default=None,
        help="Show detailed output, including every failed attachment by its path inside the archive",
    )


def _add_force(parser: argparse.ArgumentParser, what: str) -> None:
    parser.add_argument(
        "--force",
        action="store_true",
        default=None,
        help=f"Force overwrite existing {what}",
    )


def _add_llm_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--model", type=str, default=None, help="LLM model (default: gemma4:12b)"
    )
    parser.add_argument(
        "--host",
        type=str,
        default=None,
        help=(
            "LLM server URL (default: http://localhost:11434). "
            "With --remote openai and this unset, https://api.openai.com/v1"
        ),
    )
    parser.add_argument(
        "--remote",
        type=str,
        default=None,
        metavar="PROVIDER",
        choices=sorted(PROVIDER_REGISTRY),
        help=(
            "Use this provider off-machine for THIS run only. Never a default, never "
            "stored. Correspondence will leave the machine; every analysis.json records "
            "that. Not a fallback if the local model fails. Scope it: --archive-dir for "
            "one folder, --only-kind for units holding a given kind, --only-repair for "
            "the quality tail. Combine with --model "
            "(and --host for an OpenAI-compatible endpoint that is not api.openai.com)"
        ),
    )
    parser.add_argument(
        "--num-ctx",
        type=str,
        default=None,
        help="Model context window; accepts 32768 or the shorthand '32k'",
    )
    parser.add_argument(
        "--temperature",
        type=float,
        default=None,
        help=(
            "Sampling temperature; 0.0 is deterministic and is the default so "
            "re-runs reproduce the same analysis.json"
        ),
    )
    parser.add_argument(
        "--num-predict",
        type=str,
        default=None,
        help=(
            "Cap on generated tokens per call; accepts 4096 or the shorthand '4k'. "
            "Both the truncation error and --explain's incomplete-trace warning point "
            "here, so it needs to be reachable without editing config.json"
        ),
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=None,
        metavar="SECONDS",
        help=(
            "How long to wait for one generation (default: 600). Raise this whenever "
            "you raise --num-predict: a bigger token budget the clock cannot cover just "
            "moves the failure from truncation to timeout"
        ),
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=None,
        help="Sampling seed for reproducible runs (default: 0)",
    )


def _add_prompt_dir(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--prompt-dir",
        type=str,
        default=None,
        metavar="DIR",
        help=(
            "Directory of prompt files that override the packaged ones of the same "
            "name (see src/email_to_disk/prompts/). Lets a prompt variant be tried "
            "without editing the repo; a prompt with no file there stays the "
            "packaged one"
        ),
    )


def _add_analysis_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--strategy",
        type=str,
        choices=["structured", "prose"],
        default=None,
        help="Analysis strategy: typed records (default) or the original free prose",
    )
    parser.add_argument(
        "--debug-payloads",
        action="store_true",
        default=None,
        help=(
            "Print one line per model request: the calling method (and which tier of "
            "the structured fallback ladder) plus every non-content field. Message "
            "bodies are reduced to character counts and never printed"
        ),
    )
    _add_prompt_dir(parser)
    parser.add_argument(
        "--min-confidence",
        type=float,
        default=None,
        help=(
            "Flag EVENTS the model scored below this confidence (default: 0.0, off). "
            "Events only - action items carry no confidence. Nothing is dropped: "
            "flagged records are stored and filtered at render time"
        ),
    )


def _add_translation_selection(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--files",
        nargs="+",
        default=None,
        help="Explicit list of concrete Markdown file paths to translate",
    )
    parser.add_argument(
        "--patterns",
        nargs="+",
        default=None,
        help="Inclusion glob patterns (e.g. 'summary.md' 'invoice*.md')",
    )
    parser.add_argument(
        "--exclude-patterns",
        nargs="+",
        default=None,
        help="Exclusion glob patterns (e.g. 'MASTER_TIMELINE.md' '*_German.md')",
    )
    parser.add_argument(
        "--from-lang", type=str, default=None, help="Source language (default: English)"
    )
    parser.add_argument(
        "--to-lang", type=str, default=None, help="Target language (default: German)"
    )
    parser.add_argument(
        "--inplace",
        action="store_true",
        default=None,
        help="Deprecated and ignored: translations are always written to a new file",
    )


def _add_process_option(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--process",
        action="store_true",
        default=False,
        help=(
            "After this import, convert and summarize only the units this run "
            "wrote. The rest of the archive is not walked. Combine with "
            "--knowledge so summarize does not call the model. Refused with "
            "--dry-run (nothing was written)"
        ),
    )


def _add_unit_restriction(
    parser: argparse.ArgumentParser, *, explain: bool = False
) -> None:
    traced = (
        ". With --explain N it names the units traced instead: exactly these, "
        "in the order given, at most N"
        if explain
        else ""
    )
    parser.add_argument(
        "--unit",
        dest="only_units",
        action="append",
        default=None,
        metavar="PATH",
        help=(
            "Only this unit (folder name or archive-relative path). Repeatable. "
            "A restriction like --only-kind: it narrows which folders may be "
            "touched, and does not change what counts as stale. Combine with "
            "--force to re-run convert or summarize on just those folders. "
            "A missing folder is a refusal; the rest of the archive is not walked"
            f"{traced}"
        ),
    )


def _add_show_output(
    parser: argparse.ArgumentParser,
    *,
    explain: bool = False,
    on_import: bool = False,
    knowledge: bool = False,
) -> None:
    if on_import:
        refused = (
            "without --process, and with --knowledge"
            if knowledge
            else "without --process"
        )
        scope = (
            "With --process: print what the model returned after each call, as "
            f"summarize --show-output does. Refused {refused}, because then this "
            "import calls no model. "
        )
    else:
        scope = (
            "Print what the model returned after each call: its reasoning first when "
            "the backend sent that separately, then the response text it parsed, "
            "unclipped. "
        )
        if explain:
            scope += (
                "With --explain, the reasoning and answer each trace captures, as "
                "EXPLAIN.json records them. "
            )
    parser.add_argument(
        "--show-output",
        dest="show_output",
        action="store_true",
        default=None,
        help=(
            f"{scope}That text is derived from your correspondence: it goes to this "
            "terminal and into any log kept of the run, and this flag writes none of "
            "it to a file. This run only - config.json and the environment cannot "
            "turn it on"
        ),
    )


def _add_extraction_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--ocr-lang",
        type=str,
        default=None,
        help="Tesseract OCR language codes (default: deu+eng)",
    )
    parser.add_argument(
        "--asr-engine",
        type=str,
        default=None,
        metavar="NAME",
        help=(
            "Speech engine that transcribes audio attachments, on this machine "
            "(default: whisper.cpp). With --force --only opus,ogg,m4a it redoes "
            "existing transcripts"
        ),
    )
    parser.add_argument(
        "--asr-model",
        type=str,
        default=None,
        metavar="PATH|hf:ORG/NAME/FILE",
        help=(
            "Speech model file, or hf:ORG/NAME/FILE from the local Hugging Face "
            "cache, for this run (default: extraction.asr_model in "
            "config.json; with neither, audio is not transcribed)"
        ),
    )
    parser.add_argument(
        "--asr-lang",
        type=str,
        default=None,
        metavar="CODE",
        help="Language of the audio, e.g. de, or 'auto' to detect it (default: auto)",
    )
    parser.add_argument(
        "--retry-failed",
        action="store_true",
        default=None,
        help="Retry only failed or unconverted attachments",
    )
    parser.add_argument(
        "--workers",
        type=str,
        default=None,
        metavar="N",
        help=(
            "Convert this many attachments concurrently, or 'auto' (default: 1). "
            "Worth raising for a scan-heavy archive - measured 1.8x faster over "
            "OCR work at 4 workers, but ~25%% SLOWER over text-layer attachments"
        ),
    )
    parser.add_argument(
        "--only",
        nargs="+",
        default=None,
        metavar="SUFFIX",
        help=(
            "Only process these file suffixes, e.g. --only pdf, or --only png jpg "
            "(default: every registered format). Accepts 'pdf' or '.pdf'"
        ),
    )


def _add_json(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--json",
        action="store_true",
        default=False,
        help="Emit as machine-readable JSON instead of plain text",
    )


def _wire_all(parser: argparse.ArgumentParser) -> None:
    # all: runs import-imap -> convert -> summarize, so it takes their options.
    _add_llm_options(parser)
    _add_analysis_options(parser)
    _add_extraction_options(parser)
    _add_unit_restriction(parser)
    _add_force(parser, "conversions and analyses")
    _add_show_output(parser)


def _wire_import_imap(parser: argparse.ArgumentParser) -> None:
    _add_force(parser, "acquisitions (re-download messages already on disk)")
    _add_llm_options(parser)
    _add_process_option(parser)
    _add_show_output(parser, on_import=True)


def _wire_convert(parser: argparse.ArgumentParser) -> None:
    _add_extraction_options(parser)
    _add_unit_restriction(parser)
    _add_force(
        parser,
        "sidecars (re-extract attachments already converted; a hand-edited "
        "sidecar is kept unless --discard-edits)",
    )
    add_edit_options(parser)


def _wire_summarize(parser: argparse.ArgumentParser) -> None:
    _add_llm_options(parser)
    _add_analysis_options(parser)
    _add_force(parser, "analyses (re-run the model over every message)")
    parser.add_argument(
        "--redo-before",
        type=str,
        default=None,
        metavar="ISO8601",
        help=(
            "Re-analyse messages whose stored analysis was generated before this "
            "instant (e.g. 2026-08-11T17:00), reusing the rest. Resumes an "
            "interrupted --force run without redoing what it already did"
        ),
    )
    parser.add_argument(
        "--redo-changed-sources",
        action="store_true",
        default=False,
        help=(
            "Re-analyse messages whose extracted text has changed since their "
            "analysis was made, and reuse the rest. Use after a `convert` that "
            "improved extraction, so only the affected messages cost inference"
        ),
    )
    parser.add_argument(
        "--redo-changed-prompt",
        action="store_true",
        default=False,
        help=(
            "Re-analyse messages whose stored prompt_hash is not the hash of the "
            "question now in force - the prompt text and the extraction JSON "
            "schema, since both change what is asked. An analysis written before "
            "schema 5 records no prompt at all and counts as stale"
        ),
    )
    parser.add_argument(
        "--redo-changed-model",
        action="store_true",
        default=False,
        help=(
            "Re-analyse messages whose stored model name is not the model now "
            "configured, and reuse the rest. Compares the name, so a re-pull under "
            "the same tag is not noticed"
        ),
    )
    parser.add_argument(
        "--only-kind",
        dest="only_kinds",
        nargs="+",
        default=None,
        metavar="KIND",
        help=(
            "Re-analyse only units whose STORED analysis already holds a record "
            "of one of these kinds, and reuse every other analysis untouched. "
            "Narrows what --force applies to, so a prompt change aimed at one "
            "kind costs those units instead of the whole archive. Note the blind "
            "spot: selecting on prior kinds can show a kind turning into "
            "something else and can never show something else turning into it"
        ),
    )
    parser.add_argument(
        "--only-repair",
        action="store_true",
        default=False,
        help=(
            "Re-analyse only units with no analysis, repeated records (bug 51), "
            "or a 100%% verification drop, and reuse every other analysis. A "
            "restriction like --only-kind, not a fifth staleness axis. Missing "
            "analyses run without --force; duplicates and total-drop units need "
            "--force. Does not re-run units that simply extracted zero events"
        ),
    )
    _add_unit_restriction(parser, explain=True)
    parser.add_argument(
        "--explain",
        type=int,
        default=None,
        metavar="N",
        help=(
            f"DIAGNOSTIC: trace the model's own reasoning over the first N units in "
            f"archive order (max {MAX_EXPLAIN}) - or, with --unit, over exactly the units "
            f"named, in the order given, at most N - and write EXPLAIN.json plus "
            f"EXPLAIN.md beside each unit, with a run report at the archive root, to see "
            f"whether a system-prompt rule is being read and weighed. Runs with the "
            f"schema grammar OFF, because the model does not deliberate under it, so this "
            f"explains the PROMPT and not a run. Writes no analysis.json, summary or "
            f"timeline. SLOW: measured at ~7 minutes for one short message, so start with 1"
        ),
    )
    _add_show_output(parser, explain=True)


def _wire_query(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--person",
        action="append",
        metavar="NAME|ADDRESS",
        help=(
            "Units where this person is mentioned, as sender, recipient or as an "
            "actor the model named. Resolves through people.json and the alias "
            "table; repeat to require several people in the same unit. "
            "--said-by, --said-to and --about select records instead"
        ),
    )
    parser.add_argument(
        "--from",
        dest="sender",
        action="append",
        metavar="NAME|ADDRESS",
        help="Units sent by this person (header ground truth). Repeatable",
    )
    parser.add_argument(
        "--to",
        dest="recipient",
        action="append",
        metavar="NAME|ADDRESS",
        help="Units sent to this person (header ground truth). Repeatable",
    )
    parser.add_argument(
        "--said-by",
        dest="said_by",
        action="append",
        metavar="NAME|ADDRESS",
        help=(
            "Records this person said or signed, not units they took part in: "
            "the author of the text each record's quote lies in, so a reply's "
            "quoted history is its own author's. Resolves like --person; repeat "
            "to require several on the same record. Says how many records in "
            "scope name no speaker it could match"
        ),
    )
    parser.add_argument(
        "--said-to",
        dest="said_to",
        action="append",
        metavar="NAME|ADDRESS",
        help=(
            "Records addressed to this person: the recipients of the text the "
            "quote lies in, a chat's reply target or its members, a letter's "
            "addressee. Repeatable"
        ),
    )
    parser.add_argument(
        "--about",
        dest="about",
        action="append",
        metavar="NAME|ADDRESS",
        help=(
            "Records about this person: named exactly in the record's own quote, "
            "or named as mentioned in the document it cites. Repeatable"
        ),
    )
    parser.add_argument(
        "--group",
        dest="group",
        default=None,
        metavar="NAME",
        help=(
            "Records in which any member of this group of people.json holds a role "
            "(--group-role picks the roles; all three by default). Members resolve as "
            "on the Overview. An unknown group says so and matches nothing"
        ),
    )
    parser.add_argument(
        "--group-role",
        dest="group_roles",
        action="append",
        choices=("said_by", "said_to", "about"),
        type=lambda value: value.strip().replace("-", "_"),
        metavar="said_by|said_to|about",
        help="A role that --group reads: said_by, said_to or about. Repeatable; all three by default",
    )
    parser.add_argument(
        "--text",
        type=str,
        default=None,
        metavar="WORDS",
        help=(
            "Units holding these words in one row: a passage of any source file "
            "(body, attachment, transcript, imported file, page), a record's "
            "description or quote, or the unit's subject or gist. Bare words are "
            "ANDed, each as a prefix (Zahlung finds Zahlungen; a word under three "
            "letters is matched whole); a passage holding a word of three or more "
            "characters only inside a longer one (Zahlung in Mietzahlung) is found "
            'by a second pass and listed as "inside a longer word" (common function '
            'words such as der, und, the get no second pass); "quoted words" are an exact phrase; a '
            "token with digits or punctuation (1.840,00) is a phrase of its parts. "
            "AND, OR, NOT and NEAR are words. With --said-by, --said-to, "
            "--said-since or --said-until the row itself must satisfy them: that "
            "person said the text. Lexical, not semantic: a hit can be shown and checked"
        ),
    )
    parser.add_argument(
        "--passages",
        type=int,
        default=None,
        metavar="N",
        help=(
            "With --text, show up to N matching passages in total under each unit, in "
            "file order, those inside a longer word after the others while room "
            "remains (default 3; 0 shows none). Not saved with --save"
        ),
    )
    parser.add_argument(
        "--by-relevance",
        dest="by_relevance",
        action="store_true",
        default=False,
        help=(
            "With --text, order units by their best-matching passage (bm25) instead "
            "of newest first; units found only through a record or only inside a "
            "longer word follow, newest first. Not saved with --save"
        ),
    )
    parser.add_argument(
        "--letters-only",
        dest="letters_only",
        action="store_true",
        default=False,
        help=(
            "With --text and a word list (search.word_list), also list the passages "
            "that hold the word inside a longer one by letters only (übersendet for "
            "ende); by default they are counted and the words named. Listed after the "
            "compound parts, within --passages. Not saved with --save"
        ),
    )
    parser.add_argument(
        "--synonyms",
        dest="synonyms",
        action="store_true",
        default=False,
        help=(
            "With --text and a word list (search.word_list) in the OpenThesaurus format "
            "(one synonym set per line), also search each typed word's synonyms from "
            "that file, as whole words or their prefixes, and list those passages apart "
            "with the synonym named (Abrechnung for Rechnung). No sense is chosen: the "
            "synonyms of every set holding the word are used, at most 25 per word, "
            "and a note says what was cut. Nothing leaves this machine. Not saved with --save"
        ),
    )
    parser.add_argument(
        "--forms",
        dest="forms",
        action="store_true",
        default=False,
        help=(
            "With --text and a word forms file (search.word_forms: one lemma<TAB>form pair "
            "per line, the UniMorph shape), also search the other forms of each typed word "
            "(zahlen: zahlte, gezahlt) and its lemma, as whole words, and list those "
            "passages apart with the form and its lemma named. A form with several lemmas "
            "expands to all of them. A form the index cannot tell from another word "
            "(zählte beside zahlte) is left out and named; "
            f"at most {form_hits.MAXIMUM_FORMS} per word, and a note "
            "says what was cut. Nothing leaves this machine. Not saved with --save"
        ),
    )
    parser.add_argument(
        "--kind",
        dest="kinds",
        nargs="+",
        default=None,
        metavar="KIND",
        help="Only records of these kinds (deadline, request, payment, ...)",
    )
    parser.add_argument(
        "--since",
        type=str,
        default=None,
        metavar="ISO",
        help="Records dated on or after this: the date a record is about (see --said-since)",
    )
    parser.add_argument(
        "--until",
        type=str,
        default=None,
        metavar="ISO",
        help=(
            "Records dated on or before this; a partial date includes the "
            "period it names (--until 2024-12 keeps December)"
        ),
    )
    parser.add_argument(
        "--said-since",
        dest="said_since",
        type=str,
        default=None,
        metavar="ISO",
        help=(
            "Records said on or after this: when the text holding the quote was "
            "written or sent, by its day, or its time to the second where the "
            "source states one (2024-03-12T14:41:30), in the declared time zone. "
            "A record nothing dates cannot match, and is counted"
        ),
    )
    parser.add_argument(
        "--said-until",
        dest="said_until",
        type=str,
        default=None,
        metavar="ISO",
        help=(
            "Records said on or before this; a partial date includes the period "
            "it names (--said-until 2024-12 keeps December)"
        ),
    )
    parser.add_argument(
        "--source-kind",
        dest="source_kinds",
        nargs="+",
        default=None,
        choices=[kind.value for kind in UnitKind],
        help="Only units acquired this way",
    )
    parser.add_argument(
        "--register",
        dest="registers",
        nargs="+",
        default=None,
        choices=["correspondence", "knowledge"],
        help="Only units filed this way (default: both)",
    )
    parser.add_argument(
        "--date-check",
        dest="date_checks",
        nargs="+",
        default=None,
        choices=["confirmed", "contradicted", "absent", "unchecked"],
        help=(
            "Only records whose quote confirms, contradicts or holds no date for "
            "the record's date, or that were never checked. A contradicted date "
            "files the record as undated"
        ),
    )
    parser.add_argument(
        "--verified-only",
        action="store_true",
        default=False,
        help=(
            "Exclude records whose quote did not verify. Off by default: a "
            "search reports what is present, and hiding records makes the "
            "corpus look emptier than it is"
        ),
    )
    parser.add_argument(
        "--with-quoted-copies",
        dest="with_quoted_copies",
        action="store_true",
        default=False,
        help=(
            "Also list records read from a reply's quoted history whose original "
            "message is in the archive, records read from an attachment that an "
            "earlier message carried with the same bytes, and, with --text, passages of quoted history "
            "whose original is. Both are hidden by default and counted apart, "
            "records and passages: the original is listed where it was said"
        ),
    )
    parser.add_argument(
        "--include-hidden",
        dest="include_hidden",
        action="store_true",
        default=False,
        help=(
            "Also list records a correction hid (corpus correct --hide), marked. "
            "Left out by default, and counted"
        ),
    )
    parser.add_argument(
        "--corrections",
        action="store_true",
        default=False,
        help=(
            "List every correction in the archive and what became of it at the last "
            "index: applied, agrees, changed, ambiguous, dangling or withdrawn"
        ),
    )

    parser.add_argument(
        "--unanswered",
        action="store_true",
        default=False,
        help=(
            "Obligations with nothing after them: a request, commitment, deadline "
            "or payment that no later record answers. Defaults to verified records "
            "only - an unconfirmed quote must not invent a silence. Reports what "
            "it is computed against - units with no analysis, incomplete threads, "
            "and how much of the person model the candidate tier cannot reach"
        ),
    )
    parser.add_argument(
        "--says-attached",
        dest="says_attached",
        action="store_true",
        default=False,
        help=(
            "Units whose body or subject claims an attachment while acquisition "
            "recorded none. A lexical comparison of two recorded facts, not a model "
            "call. Units that recorded no attachments list at all cannot answer the "
            "question and are excluded, and counted"
        ),
    )
    parser.add_argument(
        "--unresolved-people",
        dest="unresolved_people",
        action="store_true",
        default=False,
        help=(
            "List the mention strings the person model could not reach - unknown or "
            "ambiguous - with a count and a reason, so an unreachable number can be "
            "read as merge-shaped or not. A string naming an organisation or a role "
            "(`shared`) is counted and excluded. Writes nothing: draft with `people --draft`"
        ),
    )
    parser.add_argument(
        "--grade",
        choices=[g.value for g in VerificationGrade],
        default=None,
        help=(
            "Weakest verification grade an unanswered finding may rest on "
            "(default: verified). Only applies with --unanswered. "
            "Lowering it trades precision for recall"
        ),
    )
    parser.add_argument(
        "--as-of",
        type=str,
        default=None,
        metavar="YYYY[-MM[-DD]]",
        help=(
            "With --unanswered, also mark obligations already past this date. "
            "Like --since and --until, any other form is refused"
        ),
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=25,
        metavar="N",
        help="Show at most N units (default 25)",
    )
    parser.add_argument(
        "--offset",
        type=int,
        default=0,
        metavar="N",
        help="Skip the first N matched units (default 0); with --limit, pages the result",
    )
    parser.add_argument(
        "--save",
        dest="save_as",
        default=None,
        metavar="NAME",
        help=(
            "Write this question to queries.json under NAME (lowercase letters, "
            "digits, hyphens) and still run it"
        ),
    )
    parser.add_argument(
        "--load",
        dest="load_name",
        default=None,
        metavar="NAME",
        help="Run a question previously stored with --save. Other filters are refused",
    )
    parser.add_argument(
        "--list",
        dest="list_saved",
        action="store_true",
        default=False,
        help="List saved query names from queries.json and stop",
    )
    _add_json(parser)


def _wire_relate(parser: argparse.ArgumentParser) -> None:
    _add_llm_options(parser)
    _add_prompt_dir(parser)
    parser.add_argument(
        "--limit",
        type=int,
        default=50,
        metavar="N",
        help=(
            "Ask about at most N undecided candidates (0 for all). Decided pairs "
            "are stored in relations.json and never re-asked, so a run that stops "
            "early costs nothing next time"
        ),
    )


def _wire_people(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--draft",
        action="store_true",
        default=False,
        help=(
            "Write people.json from unresolved mention strings. Unknown names "
            "become stubs you revise; ambiguous names go to review and are not "
            "merged. Shared organisation/role names are omitted"
        ),
    )
    parser.add_argument(
        "--add",
        action="store_true",
        default=False,
        help="Append new unknown stubs to an existing people.json (keep your edits)",
    )
    parser.add_argument(
        "--force",
        dest="replace",
        action="store_true",
        default=False,
        help="Replace the people list from a fresh draft; keep the ignore list",
    )
    parser.add_argument(
        "--min-mentions",
        dest="min_mentions",
        type=int,
        default=2,
        metavar="N",
        help="Skip unknown strings seen fewer than N times (default 2)",
    )
    parser.add_argument(
        "--counts",
        action="store_true",
        default=False,
        help=(
            "Print how the current people.json stubs sit against mention counts, "
            "so --ignore-below has a number. Writes nothing"
        ),
    )
    parser.add_argument(
        "--ignore-below",
        dest="ignore_below",
        type=int,
        default=None,
        metavar="N",
        help=(
            "Move unedited stubs (and review rows) with fewer than N mentions into "
            "ignore. Counts include names this index already resolved. Rows with "
            "extra aliases or an address stay"
        ),
    )


def _wire_serve(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--bind",
        dest="bind_host",
        default=None,
        metavar="HOST",
        help=(
            "Listen address (default 127.0.0.1; 0.0.0.0 in the container image). "
            "Any other non-loopback address is refused"
        ),
    )
    parser.add_argument(
        "--port",
        dest="bind_port",
        type=int,
        default=None,
        metavar="N",
        help=(
            f"Listen port (default {DEFAULT_PORT}; in the container image PORT, "
            f"else {IMAGE_PORT})"
        ),
    )
    parser.add_argument(
        "--tls-dir",
        dest="tls_dir",
        default=None,
        metavar="DIR",
        help=(
            "Folder of cert.pem and key.pem; serve speaks HTTPS only and writes a "
            "self-signed pair when both are missing (default CORPUS_SERVE_TLS_DIR, "
            "else $XDG_STATE_HOME/emailtodisk/tls or ~/.local/state/emailtodisk/tls)"
        ),
    )


def _wire_refile(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "unit",
        nargs="?",
        default="",
        help="Unit folder name, or an archive-relative path when the name is not unique",
    )
    parser.add_argument(
        "--register",
        choices=REGISTERS,
        default=None,
        help="knowledge (handbook; summarize without a model) or correspondence (letter; queued on Redo)",
    )


def _wire_correct(parser: argparse.ArgumentParser) -> None:
    add_correct_arguments(parser)


def _wire_annotate(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "unit",
        nargs="?",
        default="",
        help="Unit folder name, or an archive-relative path when the name is not unique",
    )
    parser.add_argument(
        "--file",
        dest="source_file",
        default=BODY_FILENAME,
        metavar="NAME",
        help=f"Source filename inside the unit (default: {BODY_FILENAME})",
    )
    parser.add_argument(
        "--quote",
        dest="quote",
        default=None,
        help="Verbatim span the note attaches to",
    )
    parser.add_argument(
        "--note",
        dest="note",
        default=None,
        help="What was resolved off-channel",
    )
    parser.add_argument(
        "--on",
        dest="on",
        default=None,
        metavar="ISO",
        help="Date of the off-channel resolution: YYYY, YYYY-MM or YYYY-MM-DD. "
        "With --outcome and no --note, picks which note to set",
    )
    parser.add_argument(
        "--outcome",
        dest="outcome",
        choices=ANNOTATION_OUTCOMES,
        default=None,
        help="How it ended. A note closes its obligation only when it says. "
        "Without --note, sets it on the note already against --quote",
    )
    parser.add_argument(
        "--medium",
        dest="medium",
        default="phone",
        help="How it was resolved (phone, meeting, letter, in-person; stored as given)",
    )
    parser.add_argument(
        "--with",
        dest="with_people",
        action="append",
        metavar="NAME",
        help="Someone who took part. Repeatable",
    )


def _wire_render(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--kinds",
        nargs="+",
        default=None,
        help="Only include these event kinds in the timeline (e.g. payment deadline)",
    )
    parser.add_argument(
        "--include-unverified",
        action="store_false",
        dest="drop_unverified",
        default=None,
        help="Show records whose quote could not be found in the cited source",
    )


def _wire_import_files(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--from",
        dest="source",
        metavar="DIR",
        help="Directory to import. One subdirectory is one unit; a loose file is its own unit",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        default=False,
        help="Print the units that would be created and write nothing",
    )
    parser.add_argument(
        "--max-files",
        type=int,
        default=None,
        metavar="N",
        help=(
            "Accept a subdirectory holding up to N files as one unit "
            "(default 200; above it the directory is refused, never re-split)"
        ),
    )
    parser.add_argument(
        "--knowledge",
        action="store_true",
        default=False,
        help=(
            "File these units as knowledge: convert still runs, summarize skips "
            "obligation extraction and does not call the model"
        ),
    )
    _add_llm_options(parser)
    _add_process_option(parser)
    _add_show_output(parser, on_import=True, knowledge=True)


def _wire_import_chat(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--from",
        dest="source",
        metavar="PATH",
        help="A WhatsApp _chat.txt, or a Telegram export directory of messages*.html",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        default=False,
        help=(
            "Print the segments that would be created (with --reparse, what the "
            "re-parse would do to each burst) and write nothing"
        ),
    )
    parser.add_argument(
        "--overlap",
        type=int,
        default=None,
        metavar="N",
        help=(
            "Messages of the previous segment to carry in as context, so a "
            "reference backwards stays readable (default 3; 0 disables)"
        ),
    )
    parser.add_argument(
        "--refresh",
        action="store_true",
        default=False,
        help=(
            "Rewrite, in place, the bursts already imported from this conversation "
            "whose messages now read differently (a plain import leaves them as "
            "they are and counts them). Refused when the export cannot be shown to "
            "be the same conversation. Analyses are kept, and 'summarize "
            "--redo-changed-sources' re-runs the ones whose body actually moved"
        ),
    )
    parser.add_argument(
        "--reparse",
        action="store_true",
        default=False,
        help=(
            "With --refresh: replace what was imported from this conversation with "
            "this parse, after a parser change or a --zone correction. Prints both "
            "fingerprints and what happens to each burst, rewrites matching bursts "
            "in place, moves bursts this parse no longer has aside (analysis "
            "included, nothing deleted) and records the new fingerprint. Add "
            "--dry-run to see the plan only"
        ),
    )
    parser.add_argument(
        "--zone",
        default=None,
        metavar="ZONE",
        help=(
            "The time zone the exporting phone's clock showed, for an export made "
            "outside the archive's time_zone (an IANA name such as "
            "America/New_York). Times are read in it and still written and filed "
            "in time_zone. Not remembered: give it for each import of that export"
        ),
    )
    parser.add_argument(
        "--date-order",
        choices=["dmy", "mdy"],
        default=None,
        help=(
            "Day/month order of a WhatsApp export whose slash dates never show "
            "it (no day above 12): dmy reads 1/3/24 as 1 March, mdy as "
            "January 3. Without it such a file is refused. A file that shows "
            "its own order is read that way, and refused if this contradicts "
            "it; dotted, dashed and ISO dates are not affected"
        ),
    )
    parser.add_argument(
        "--backfill-fingerprints",
        action="store_true",
        default=False,
        help=(
            "Stamp conversation_fingerprint from stored chat bodies so a later "
            "--refresh can prove sameness. Writes metadata only. No export, no "
            "body rewrite, no model"
        ),
    )
    parser.add_argument(
        "--backfill-media-lines",
        action="store_true",
        default=False,
        help=(
            "Record which line carried each file of chat units imported before "
            "media_lines existed, from the stored bodies (WhatsApp; a Telegram "
            "unit needs --refresh with its export). Writes metadata only. No "
            "export, no body rewrite, no model"
        ),
    )
    _add_llm_options(parser)
    _add_process_option(parser)
    _add_show_output(parser, on_import=True)


def _wire_import_url(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "url",
        nargs="?",
        default="",
        help=(
            "https:// page to copy in as one unit: one WARC file holding the page, its "
            "images, its document links and its same-origin linked pages"
        ),
    )
    parser.add_argument(
        "--knowledge",
        action="store_true",
        default=False,
        help=(
            "File this unit as knowledge: convert still runs, summarize skips "
            "obligation extraction and does not call the model"
        ),
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        default=False,
        help="Fetch and print what would be copied, write nothing",
    )
    parser.add_argument(
        "--max-files",
        type=int,
        default=None,
        metavar="N",
        help="Fetch at most N files, the page included (default 200)",
    )
    parser.add_argument(
        "--max-bytes",
        type=int,
        default=None,
        metavar="N",
        help="Fetch at most N bytes in all, as a plain integer (default 524288000, 500 MiB)",
    )
    parser.add_argument(
        "--no-browser",
        action="store_true",
        default=False,
        help=(
            "Store the page as the server sent it, even when Chromium through "
            "Playwright is installed"
        ),
    )
    # Login, decided 13 and 17 November (the old decision list -> Next, module 7). No
    # option takes a secret: argv is visible to every process on the machine.
    parser.add_argument(
        "--cookies",
        default=None,
        metavar="FILE",
        help=(
            "Log in with a browser's cookie export (Netscape cookies.txt). Only the "
            "cookies for the typed URL's origin are sent, and only to that origin. "
            "The file is read, never written"
        ),
    )
    parser.add_argument(
        "--user",
        default=None,
        metavar="NAME",
        help=(
            "Log in with HTTP Basic authorization as NAME. The password comes from "
            "IMPORT_URL_PASSWORD if set, otherwise from a prompt that does not echo; "
            "never from the command line, the URL or config.json"
        ),
    )
    parser.add_argument(
        "--header",
        default=None,
        metavar="NAME",
        help=(
            "Send one request header, e.g. Authorization. Its value comes from "
            "IMPORT_URL_HEADER_VALUE if set, otherwise from a prompt that does not "
            "echo. The three login options combine. Whatever they send goes to the "
            "typed origin (scheme, host, port) only: a link or redirect to another "
            "origin gets none of it, and it is never stored or printed"
        ),
    )
    _add_llm_options(parser)
    _add_process_option(parser)
    _add_show_output(parser, on_import=True, knowledge=True)


def _wire_report(parser: argparse.ArgumentParser) -> None:
    _add_json(parser)


def _wire_threads(parser: argparse.ArgumentParser) -> None:
    _add_json(parser)


def _wire_control(parser: argparse.ArgumentParser) -> None:
    # The LLM options are the whole point here: a planner exists to be asked
    # "what if num_predict were 8k", and answering that must not require
    # editing config.json first.
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--pause", action="store_true", help="Pause after the current message"
    )
    group.add_argument("--resume", action="store_true", help="Resume a paused run")
    group.add_argument(
        "--stop",
        action="store_true",
        help="Stop cleanly after the current message, writing the timeline",
    )
    group.add_argument(
        "--clear",
        action="store_true",
        help="Delete the control file (a run with no control file simply runs)",
    )
    parser.add_argument(
        "--unload",
        action="store_true",
        help=(
            "Ask the server to release the model's memory. Pausing frees the GPU but "
            "not the 5-10 GB the weights hold; this is the other half. Combines with "
            "--pause, which should land first"
        ),
    )
    parser.add_argument(
        "--note",
        type=str,
        default=None,
        help="Why, shown to whoever finds the run paused",
    )


def _wire_budget(parser: argparse.ArgumentParser) -> None:
    _add_llm_options(parser)
    _add_analysis_options(parser)
    parser.add_argument(
        "--no-measure",
        action="store_true",
        default=False,
        help=(
            "Skip the throughput probe. Without a measured tokens/second the "
            "timeout check and the wall-clock estimate cannot be made"
        ),
    )


def _wire_diag(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--log",
        metavar="PATH",
        default=None,
        help=(
            "Digest this model-server log instead of searching the usual "
            "locations. The log is summarised as distributions, never copied"
        ),
    )
    parser.add_argument(
        "--echo",
        action="store_true",
        default=False,
        help="Print the whole bundle as well as writing it",
    )


def _wire_dedupe(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--apply",
        action="store_true",
        default=False,
        help=(
            "Actually move the redundant folders into a hidden .superseded- directory. "
            "Without this the command only reports. Nothing is ever deleted, and a pair "
            "sharing a Message-ID but not a body is always left alone"
        ),
    )


def _wire_reorganize(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--dry-run",
        action="store_true",
        default=False,
        help=(
            "Print the folder moves this would make and write nothing at all - "
            "no moves, no acquisition state, no index, no render"
        ),
    )
    parser.add_argument(
        "--keep-layout",
        action="store_true",
        default=False,
        help=(
            "Leave every folder where it is and only rebuild the acquisition "
            "state from the tree. For an archive whose database was lost: no "
            "path changed, so relations, the index and the timeline are untouched"
        ),
    )


def _wire_upgrade(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--dry-run",
        action="store_true",
        default=False,
        help="Print which units would be upgraded, and write nothing",
    )


def _wire_nest(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--dry-run",
        action="store_true",
        default=False,
        help=(
            "Print which mail units would move into their <account>/<folder>/ "
            "directory, which chat, file and web units would move into which tree, "
            "what chat/ would hold and why, which units would get their platform "
            "recorded, and what nest names without moving, and write nothing"
        ),
    )
    parser.add_argument(
        "--exports",
        default=None,
        metavar="DIR",
        help=(
            "A directory holding original WhatsApp and Telegram exports (unzipped), "
            "side by side, at most 4 directories below DIR; deeper folders are not "
            "entered, and the report counts them. Telegram is read from its HTML export "
            "(messages.html); a JSON export (result.json) is counted, not read. "
            "Each export settles the platform of the conversation whose fingerprint "
            "it has - never one that only shares its name. Read only: no symlink is "
            "followed, nothing under DIR is written, a ZIP is not opened"
        ),
    )
    parser.add_argument(
        "--date-order",
        choices=["dmy", "mdy"],
        default=None,
        help=(
            "Day/month order of a WhatsApp export under --exports whose slash dates "
            "never show it, as import-chat takes it. Without it such an export is "
            "skipped, and named; with it, an export whose dates show the other order "
            "is skipped, and named. Run without it, then with dmy, then with mdy"
        ),
    )
    parser.add_argument(
        "--platform",
        action="append",
        default=None,
        metavar="NAME=PLATFORM",
        help=(
            "Settle the unsettled conversation called NAME (at the archive root or "
            "under chat/) as whatsapp or telegram, over whatever its evidence says. "
            "Repeatable. When two conversations share NAME, nest lists each with an "
            "id and NAME#<id>=PLATFORM picks one"
        ),
    )


def _wire_translate(parser: argparse.ArgumentParser) -> None:
    _add_translation_selection(parser)
    _add_llm_options(parser)
    _add_prompt_dir(parser)
    _add_force(parser, "translations")


def _wire_config(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--out",
        type=str,
        default=None,
        metavar="PATH",
        help=f"Where to write the config (default: {DEFAULT_CONFIG_FILE})",
    )
    _add_force(parser, "config file (your current settings would be lost)")


def _wire_secrets(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--set",
        action="store_true",
        help="Set/replace the stored IMAP password (you'll only be prompted for the password value)",
    )
    parser.add_argument(
        "--clear",
        action="store_true",
        help="Remove the stored IMAP password from the Keychain",
    )


# Wired in the order the commands appear in COMMANDS; the key is the real name, not an alias.
_COMMAND_OPTIONS: dict[str, Callable[[argparse.ArgumentParser], None]] = {
    "all": _wire_all,
    "import-imap": _wire_import_imap,
    "convert": _wire_convert,
    "summarize": _wire_summarize,
    "query": _wire_query,
    "relate": _wire_relate,
    "people": _wire_people,
    "serve": _wire_serve,
    "refile": _wire_refile,
    "correct": _wire_correct,
    "annotate": _wire_annotate,
    "render": _wire_render,
    "import-files": _wire_import_files,
    "import-chat": _wire_import_chat,
    "import-url": _wire_import_url,
    "report": _wire_report,
    "threads": _wire_threads,
    "control": _wire_control,
    "budget": _wire_budget,
    "diag": _wire_diag,
    "dedupe": _wire_dedupe,
    "reorganize": _wire_reorganize,
    "nest": _wire_nest,
    "upgrade": _wire_upgrade,
    "translate": _wire_translate,
    "config": _wire_config,
    "secrets": _wire_secrets,
}
