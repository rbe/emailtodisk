import pytest


def test_every_mailbox_command_accepts_dir_and_verbose():
    """The allow-list this replaces was hand-maintained, so a new command
    shipped without --dir until someone tried it - which is how `dedupe` was
    born broken, and how `convert --only` shipped unwired before it.

    id: ADR-0010
    """
    from email_to_disk.cli import COMMANDS, _NO_MAILBOX_COMMANDS, build_parser

    parser = build_parser()
    for command in COMMANDS:
        if command.name in _NO_MAILBOX_COMMANDS:
            continue
        args = parser.parse_args([command.name, "--dir", "somewhere", "-v"])
        assert args.dir == "somewhere", f"{command.name} ignored --dir"
        assert args.verbose is True, f"{command.name} ignored -v"


def test_there_is_exactly_one_command_registry():
    """cli.py carried two COMMANDS tuples, the second shadowing the first, so
    a command added to the wrong one simply did not exist. CLAUDE.md requires
    one registry; this is that requirement as a test.

    id: ADR-0010
    """
    from pathlib import Path

    import email_to_disk.cli as cli_module

    source = Path(cli_module.__file__).read_text(encoding="utf-8")
    assert source.count("\nCOMMANDS: tuple[Command, ...] = (") == 1
    assert source.count("\nCOMMANDS_BY_NAME: dict[str, Command] = ") == 1


def test_no_subcommand_is_an_error_not_a_missing_menu():
    """C1: no subcommand called interactive_menu, which did not exist.

    id: ADR-0010
    """

    from email_to_disk.cli import build_parser

    parser = build_parser()
    with pytest.raises(SystemExit) as exc:
        parser.parse_args([])
    assert exc.value.code == 2


def test_cli_does_not_name_interactive_menu():
    """id: ADR-0010"""
    from pathlib import Path

    import email_to_disk.cli as cli_module

    source = Path(cli_module.__file__).read_text(encoding="utf-8")
    assert "interactive_menu" not in source


def _subparser(parser, name):
    import argparse

    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            return action.choices[name]
    raise AssertionError(f"no subparser named {name}")


def _parser_dests(command_name: str) -> set[str]:
    from email_to_disk.cli import build_parser

    sub = _subparser(build_parser(), command_name)
    return {
        action.dest for action in sub._actions if action.dest and action.dest != "help"
    }


def _call_name(node) -> str | None:
    import ast

    if isinstance(node.func, ast.Name):
        return node.func.id
    if isinstance(node.func, ast.Attribute):
        return node.func.attr
    return None


def _passes_args(call) -> bool:
    import ast

    for arg in call.args:
        if isinstance(arg, ast.Name) and arg.id == "args":
            return True
    for keyword in call.keywords:
        if isinstance(keyword.value, ast.Name) and keyword.value.id == "args":
            return True
    return False


def _dests_read_by(fn, seen: set | None = None) -> set[str]:
    """Every argparse dest ``fn`` (or a helper it hands ``args`` to) reads."""
    import ast
    import inspect
    import textwrap

    seen = seen if seen is not None else set()
    if fn in seen or not callable(fn):
        return set()
    seen.add(fn)

    try:
        source = inspect.getsource(fn)
    except (OSError, TypeError):
        return set()
    tree = ast.parse(textwrap.dedent(source))
    dests: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and _call_name(node) == "getattr":
            if (
                len(node.args) >= 2
                and isinstance(node.args[0], ast.Name)
                and node.args[0].id == "args"
                and isinstance(node.args[1], ast.Constant)
                and isinstance(node.args[1].value, str)
            ):
                dests.add(node.args[1].value)
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
            if node.value.id == "args":
                dests.add(node.attr)
        if isinstance(node, ast.Call) and _call_name(node) == "many":
            if node.args and isinstance(node.args[0], ast.Constant):
                dests.add(str(node.args[0].value))
        if isinstance(node, ast.Call) and _passes_args(node):
            name = _call_name(node)
            if name == "spec_from_args":
                # It reads each saved QuerySpec field by name, from the field list.
                from email_to_disk.index.query_spec import SAVED_FIELDS

                dests |= {f.name for f in SAVED_FIELDS}
            if name and (name.startswith("run_") or name == "spec_from_args"):
                module = inspect.getmodule(fn)
                callee = getattr(module, name, None) if module else None
                dests |= _dests_read_by(callee, seen)
    return dests


def test_every_command_dest_is_read():
    """C3: ``all --only pdf`` parsed and was ignored. A dest that argparse
    accepts must be read by the command that advertised it, or by settings.

    id: ADR-0010
    """
    from email_to_disk.cli import COMMANDS
    from email_to_disk.settings import CLI_ARG_MAPPING

    mapped = set(CLI_ARG_MAPPING)
    for command in COMMANDS:
        advertised = _parser_dests(command.name)
        read = _dests_read_by(command.run) | mapped
        leftover = advertised - read
        assert leftover == set(), (
            f"{command.name} parses {sorted(leftover)} and never reads them"
        )


def test_all_forwards_only_to_convert(monkeypatch, tmp_path, settings_for):
    """The concrete C3 shape: the flag must reach convert, not merely parse.

    id: ADR-0010
    """
    from email_to_disk.cli import build_parser, run_all

    seen: dict[str, object] = {}

    monkeypatch.setattr("email_to_disk.cli.export_emails", lambda settings: None)
    monkeypatch.setattr(
        "email_to_disk.cli.run_extraction",
        lambda settings, only=None, **kwargs: seen.setdefault("only", only),
    )
    monkeypatch.setattr(
        "email_to_disk.cli.process_mailbox_timeline",
        lambda settings, **kwargs: None,
    )

    args = build_parser().parse_args(["all", "--only", "pdf"])
    run_all(settings_for(tmp_path), args)
    assert list(seen["only"] or []) == ["pdf"]


def test_absence_flags_live_on_query_not_threads():
    """old decision 8: one absence surface. A dest on threads would be a second
    command answering the same question at the weaker message-level join.

    id: ADR-0010
    """
    query = _parser_dests("query")
    threads = _parser_dests("threads")
    assert {"unanswered", "grade", "as_of"} <= query
    assert "absence" not in threads
    assert "grade" not in threads
    assert "as_of" not in threads


def test_the_two_listing_questions_live_on_query_only():
    """`--says-attached` reads the index and `--unresolved-people` lists names.

    A dest on `index` would mean a build decided a finding, and one on `render`
    would mean a document did - both are questions an operator asks.
    `people --draft` is the writer; query writes nothing unless `--save`.

    id: ADR-0010
    """
    query = _parser_dests("query")
    assert {
        "says_attached",
        "unresolved_people",
        "save_as",
        "load_name",
        "list_saved",
    } <= query
    people = _parser_dests("people")
    assert {
        "draft",
        "add",
        "replace",
        "min_mentions",
        "counts",
        "ignore_below",
    } <= people
    assert "draft" not in query
    for name in ("index", "render"):
        dests = _parser_dests(name)
        assert "says_attached" not in dests, name
        assert "unresolved_people" not in dests, name


def test_main_turns_a_bad_config_value_into_an_error_exit(tmp_path, monkeypatch):
    """C5: a well-shaped config.json with one bad value used to dump a traceback.

    id: ADR-0010
    """
    import json

    from email_to_disk.cli import main

    (tmp_path / "config.json").write_text(
        json.dumps({"llm": {"timeout": "forever"}}), encoding="utf-8"
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("sys.argv", ["corpus", "diag"])
    with pytest.raises(SystemExit) as exc:
        main()
    assert exc.value.code != 0
    assert "llm.timeout" in str(exc.value)


# ---------------------------------------------------------------------------
# Naming (feature 29)
# ---------------------------------------------------------------------------
#
# Four commands acquire and they were named as if they were unrelated
# things. `export` was the mail *server's* word for it; from this pipeline's
# side all four copy from a source it does not own into a tree it does. The
# old spellings keep working for one release, which is what these pin: an
# alias that parses and dispatches somewhere else would be worse than a rename.


def test_the_acquisition_family_is_named_for_what_it_does():
    """id: ADR-0010"""
    from email_to_disk.cli import COMMANDS

    names = [command.name for command in COMMANDS]
    assert "import-imap" in names
    assert "import-files" in names
    assert "import-chat" in names
    assert "import-url" in names
    # Not first-class entries: COMMANDS is what `corpus --help` lists.
    assert "export" not in names
    assert "import" not in names


def test_the_old_acquisition_spellings_are_aliases_that_still_dispatch():
    """argparse reports the spelling that was *typed*, so args.command is
    "export" and the registry has to answer to that name too.

    id: ADR-0010
    """
    from email_to_disk.cli import COMMANDS_BY_NAME, build_parser

    parser = build_parser()

    old = parser.parse_args(["export", "--dir", "somewhere"])
    assert old.command == "export"
    assert COMMANDS_BY_NAME["export"].name == "import-imap"
    assert COMMANDS_BY_NAME["export"].run is COMMANDS_BY_NAME["import-imap"].run

    old = parser.parse_args(["import", "--from", "/docs"])
    assert old.command == "import"
    assert COMMANDS_BY_NAME["import"].name == "import-files"
    assert COMMANDS_BY_NAME["import"].run is COMMANDS_BY_NAME["import-files"].run
    assert old.source == "/docs"


def test_import_url_parses_the_page_and_the_knowledge_flag():
    """id: ADR-0010"""
    from email_to_disk.cli import build_parser

    parsed = build_parser().parse_args(
        ["import-url", "https://example.com/a", "--knowledge", "--dir", "somewhere"]
    )
    assert parsed.url == "https://example.com/a"
    assert parsed.knowledge is True
    assert parsed.dir == "somewhere"


def test_refile_parses_the_unit_and_the_register():
    """id: ADR-0010"""
    from email_to_disk.cli import build_parser

    parsed = build_parser().parse_args(
        [
            "refile",
            "2024-02-01_handbook_k1",
            "--register",
            "knowledge",
            "--dir",
            "somewhere",
        ]
    )
    assert parsed.unit == "2024-02-01_handbook_k1"
    assert parsed.register == "knowledge"
    assert parsed.dir == "somewhere"


def test_an_alias_carries_the_same_flags_as_the_command_it_stands_for():
    """The alias shares one parser object, so this cannot drift - which is the
    reason to spend an alias rather than a second registry entry on it.

    id: ADR-0010
    """
    from email_to_disk.cli import build_parser

    parser = build_parser()
    assert parser.parse_args(["export", "--force"]).force is True
    assert parser.parse_args(["import", "--dry-run", "--max-files", "5"]).max_files == 5


def test_archive_dir_is_the_flag_and_dir_is_the_alias():
    """--dir named *our* storage and said "mailbox" to someone importing a
    chat. The dest stays `dir` so CLI_ARG_MAPPING is untouched.

    id: ADR-0010
    """
    from email_to_disk.cli import build_parser

    parser = build_parser()
    assert (
        parser.parse_args(["summarize", "--archive-dir", "somewhere"]).dir
        == "somewhere"
    )
    assert parser.parse_args(["summarize", "--dir", "somewhere"]).dir == "somewhere"


def test_every_mailbox_command_accepts_archive_dir():
    """id: ADR-0010"""
    from email_to_disk.cli import COMMANDS, _NO_MAILBOX_COMMANDS, build_parser

    parser = build_parser()
    for command in COMMANDS:
        if command.name in _NO_MAILBOX_COMMANDS:
            continue
        args = parser.parse_args([command.name, "--archive-dir", "somewhere"])
        assert args.dir == "somewhere", f"{command.name} ignored --archive-dir"


def test_no_user_facing_help_still_calls_this_a_mail_pipeline():
    """id: ADR-0010"""
    from email_to_disk.cli import build_parser

    help_text = build_parser().format_help()
    assert "corpus" in help_text
    assert "email-pipeline" not in help_text


def test_corpus_is_the_console_script_and_its_old_name_is_gone():
    """`corpus` is the name; `email-pipeline` was kept for one release after
    wave 49 and went in module 7 (`test_m7c_console_scripts.py`).

    id: ADR-0010
    """
    from pathlib import Path

    import email_to_disk

    root = Path(email_to_disk.__file__).resolve().parents[2]
    scripts = (root / "pyproject.toml").read_text(encoding="utf-8")
    assert 'corpus = "email_to_disk.cli:main"' in scripts
    assert "email-pipeline =" not in scripts


def test_remote_is_on_the_commands_that_call_the_model():
    """Feature 35: --remote is the only opener, and only on commands that
    would send correspondence. A dest on query would be a flag that parses
    and does nothing, which is how --only shipped broken.

    id: ADR-0010
    """
    llm_commands = {"all", "summarize", "translate", "relate", "budget"}
    for name in llm_commands:
        dests = _parser_dests(name)
        assert "remote" in dests, name
    for name in ("query", "index", "render", "report", "annotate"):
        dests = _parser_dests(name)
        assert "remote" not in dests, name


def test_remote_is_a_flag_without_a_value(capsys):
    """The AI service names the cloud AI, so an older ``--remote PROVIDER`` is refused.

    id: ADR-0010
    """
    from email_to_disk.cli import build_parser

    parser = build_parser()
    assert parser.parse_args(["summarize", "--remote"]).remote is True
    assert parser.parse_args(["summarize"]).remote is None
    with pytest.raises(SystemExit):
        parser.parse_args(["summarize", "--remote", "openai"])


@pytest.mark.parametrize("option", ["--model", "--host"])
def test_no_command_names_a_model(option, capsys):
    """id: ADR-0001"""
    from email_to_disk.cli import build_parser

    with pytest.raises(SystemExit):
        build_parser().parse_args(["summarize", option, "x"])


def test_nest_is_the_command_and_nest_mail_its_alias(tmp_path, capsys):
    """nest-mail grew into nest (every import kind's tree, not mail alone). The
    old spelling stays an alias of the same registry entry, so it runs the
    whole migration rather than half of it.

    id: ADR-0010
    """
    import json

    from email_to_disk.cli import COMMANDS, COMMANDS_BY_NAME, build_parser
    from email_to_disk.settings import PipelineSettings

    names = [command.name for command in COMMANDS]
    assert "nest" in names
    assert "nest-mail" not in names
    assert COMMANDS_BY_NAME["nest-mail"] is COMMANDS_BY_NAME["nest"]

    parser = build_parser()
    args = parser.parse_args(["nest-mail", "--dry-run", "--archive-dir", "somewhere"])
    assert (args.command, args.dry_run, args.dir) == ("nest-mail", True, "somewhere")
    assert parser.parse_args(["nest"]).dry_run is False

    letter = tmp_path / "2024-01-15" / "2024-01-15_1200_Letter_d1"
    letter.mkdir(parents=True)
    (letter / "unit_metadata.json").write_text(
        json.dumps({"kind": "document", "source_path": "/home/someone/Scans/Letter"}),
        encoding="utf-8",
    )
    COMMANDS_BY_NAME["nest-mail"].run(PipelineSettings(output_dir=tmp_path), args)

    out = capsys.readouterr().out
    assert "files/Scans/2024-01-15/2024-01-15_1200_Letter_d1" in out
    assert letter.is_dir(), "a dry run moves nothing"


def test_nest_takes_exports_a_date_order_and_repeated_platforms(tmp_path, capsys):
    """Each flag reaches the run: --platform settles a chat, and the run says so.

    id: ADR-0010
    """
    import json

    from email_to_disk.cli import COMMANDS_BY_NAME, build_parser
    from email_to_disk.settings import PipelineSettings

    exports = tmp_path / "exports"
    exports.mkdir()
    chat = tmp_path / "archive" / "2024-03-01" / "2024-03-01_1400_Bob-1-1_c1"
    chat.mkdir(parents=True)
    (chat / "unit_metadata.json").write_text(
        json.dumps(
            {"kind": "chat", "conversation": "Bob", "conversation_fingerprint": "cafe"}
        ),
        encoding="utf-8",
    )
    args = build_parser().parse_args(
        [
            "nest",
            "--dry-run",
            "--exports",
            str(exports),
            "--date-order",
            "dmy",
            "--platform",
            "Bob=telegram",
            "--platform",
            "Zed=whatsapp",
        ]
    )
    assert (args.exports, args.date_order, args.platform) == (
        str(exports),
        "dmy",
        ["Bob=telegram", "Zed=whatsapp"],
    )

    with pytest.raises(SystemExit) as refused:
        COMMANDS_BY_NAME["nest"].run(
            PipelineSettings(output_dir=tmp_path / "archive"), args
        )
    assert refused.value.code == 1
    assert "records conversation 'Zed'" in capsys.readouterr().out

    args = build_parser().parse_args(
        ["nest", "--dry-run", "--platform", "Bob=telegram"]
    )
    COMMANDS_BY_NAME["nest"].run(
        PipelineSettings(output_dir=tmp_path / "archive"), args
    )
    out = capsys.readouterr().out
    assert 'telegram/Bob/  1 unit(s)\n    Telegram, by --platform "Bob=telegram"' in out
    assert chat.is_dir(), "a dry run moves nothing"


def test_nest_refuses_a_flag_that_would_do_nothing(tmp_path, capsys, monkeypatch):
    """A flag that parses and does nothing is how --only shipped broken.

    id: ADR-0010
    """

    from email_to_disk.cli import COMMANDS_BY_NAME, build_parser
    from email_to_disk.settings import PipelineSettings

    monkeypatch.chdir(tmp_path)
    for argv, said in (
        (
            ["nest", "--date-order", "dmy"],
            "--date-order reads the WhatsApp exports under --exports",
        ),
        (
            ["nest", "--exports", "no-such-dir"],
            "--exports no-such-dir is not a directory",
        ),
    ):
        args = build_parser().parse_args(argv)

        with pytest.raises(SystemExit) as refused:
            COMMANDS_BY_NAME["nest"].run(
                PipelineSettings(output_dir=tmp_path / "archive"), args
            )

        assert refused.value.code == 1, argv
        assert said in capsys.readouterr().out, argv
        assert not (tmp_path / "archive").exists(), argv
