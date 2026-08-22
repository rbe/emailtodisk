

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
