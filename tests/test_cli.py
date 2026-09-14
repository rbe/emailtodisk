

def test_every_mailbox_command_accepts_dir_and_verbose():
    """The allow-list this replaces was hand-maintained, so a new command
    shipped without --dir until someone tried it - which is how `dedupe` was
    born broken, and how `convert --only` shipped unwired before it."""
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
    one registry; this is that requirement as a test."""
    from pathlib import Path

    import email_to_disk.cli as cli_module

    source = Path(cli_module.__file__).read_text(encoding="utf-8")
    assert source.count("\nCOMMANDS: tuple[Command, ...] = (") == 1
    assert source.count("\nCOMMANDS_BY_NAME: dict[str, Command] = ") == 1


def test_no_subcommand_is_an_error_not_a_missing_menu():
    """C1: no subcommand called interactive_menu, which did not exist."""
    import pytest

    from email_to_disk.cli import build_parser

    parser = build_parser()
    with pytest.raises(SystemExit) as exc:
        parser.parse_args([])
    assert exc.value.code == 2


def test_cli_does_not_name_interactive_menu():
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
    return {action.dest for action in sub._actions if action.dest and action.dest != "help"}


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
            if name and (name.startswith("run_") or name == "spec_from_args"):
                module = inspect.getmodule(fn)
                callee = getattr(module, name, None) if module else None
                dests |= _dests_read_by(callee, seen)
    return dests


def test_every_command_dest_is_read():
    """C3: ``all --only pdf`` parsed and was ignored. A dest that argparse
    accepts must be read by the command that advertised it, or by settings."""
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
    """The concrete C3 shape: the flag must reach convert, not merely parse."""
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
    """DECISIONS #8: one absence surface. A dest on threads would be a second
    command answering the same question at the weaker message-level join."""
    query = _parser_dests("query")
    threads = _parser_dests("threads")
    assert {"unanswered", "grade", "as_of"} <= query
    assert "absence" not in threads
    assert "grade" not in threads
    assert "as_of" not in threads


def test_main_turns_a_bad_config_value_into_an_error_exit(tmp_path, monkeypatch):
    """C5: a well-shaped config.json with one bad value used to dump a traceback."""
    import json

    import pytest

    from email_to_disk.cli import main

    (tmp_path / "config.json").write_text(
        json.dumps({"llm": {"timeout": "forever"}}), encoding="utf-8"
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("sys.argv", ["email-pipeline", "diag"])
    with pytest.raises(SystemExit) as exc:
        main()
    assert exc.value.code != 0
    assert "llm.timeout" in str(exc.value)
